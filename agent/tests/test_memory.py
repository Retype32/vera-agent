"""The memory: kept on disk, found again by words, read back whole or in part."""

from __future__ import annotations

import concurrent.futures
import csv
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from tests.conftest import SHOP, write_csv
from vera import core, synth
from vera.evals import grade_reading
from vera.memory import Memory, terms
from vera.planner.baseline import BaselinePlanner
from vera.server import create_app
from vera.session import Session


@pytest.fixture
def memory(tmp_path):
    kept = Memory(tmp_path / "memory.duckdb")
    yield kept
    kept.close()


def test_a_file_is_remembered_once_and_survives_a_restart(tmp_path):
    path = write_csv(tmp_path, SHOP, "shop.csv")
    first = Memory(tmp_path / "m.duckdb")
    (done,) = first.remember(path)
    assert done.status == "new" and done.rows == 6
    (again,) = first.remember(path)
    assert again.status == "known" and again.id == done.id
    first.close()

    later = Memory(tmp_path / "m.duckdb")
    assert [r["id"] for r in later.reports()] == [done.id]
    report = later.report(done.id)
    assert report.profile.column("sales").total == "910.75"
    assert "910.75" in later.brief(done.id).text()
    answer = later.ask("total sales by store", BaselinePlanner(), done.id)
    assert answer.status == "answered"
    assert dict((r[0], Decimal(r[1])) for r in answer.rows)["North"] == Decimal("430.5")
    later.close()


def test_every_sheet_of_a_workbook_is_read_and_empty_ones_passed_over(tmp_path, memory):
    truths = [synth.make(family, 5) for family in ("sales", "stock", "timesheets", "expenses")]
    path, written = synth.write_workbook(truths, tmp_path, "pack")
    assert [s["name"] for s in core.sheets(path)] == [*written, "Notes", "Empty"]
    done = memory.remember(path)
    assert [d.status for d in done] == ["new"] * 4 + ["skipped"] * 2
    for item in done[:4]:
        report = memory.report(item.id)
        assert all(grade_reading(memory.store, report, written[item.sheet]).values()), item.sheet
    assert {d.category for d in done[:4]} == {"sales", "inventory", "workforce", "expenses"}


def test_one_sheet_can_be_chosen(tmp_path, memory):
    path, written = synth.write_workbook([synth.make("sales", 1), synth.make("stock", 1)], tmp_path, "two")
    (done,) = memory.remember(path, ["stock position"])
    assert done.sheet == "Stock Position"
    with pytest.raises(ValueError, match="no sheet named payroll in two.xlsx"):
        memory.remember(path, ["Payroll"])


def test_rows_come_back_by_slice_by_value_and_by_text(tmp_path, memory):
    (done,) = memory.remember(write_csv(tmp_path, SHOP, "shop.csv"))
    page = memory.rows(done.id, offset=2, limit=2)
    assert page["matching"] == 6
    assert [r[0] for r in page["rows"]] == [4, 5]
    north = memory.rows(done.id, where={"store": "North"}, columns=["cashier", "sales"])
    assert north["columns"] == ["_row", "cashier", "sales"]
    assert north["matching"] == 3
    assert [r[1] for r in memory.rows(done.id, contains="ca")["rows"]] == ["South", "South"]
    with pytest.raises(ValueError, match="no column called 'shop'"):
        memory.rows(done.id, where={"shop": "North"})


def test_a_report_comes_back_whole(tmp_path, memory):
    (done,) = memory.remember(write_csv(tmp_path, SHOP, "shop.csv"))
    out = tmp_path / "out.csv"
    assert memory.export(done.id, out) == 6
    with out.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 6 and Decimal(rows[1]["sales"]) == Decimal("250.5")


def test_search_finds_values_columns_and_near_spellings(tmp_path, memory):
    sales = synth.write(synth.make("sales", 1), "plain", tmp_path, "sales")
    stock = synth.write(synth.make("stock", 1), "plain", tmp_path, "stock")
    (s,) = memory.remember(sales.path)
    (k,) = memory.remember(stock.path)
    assert memory.search("warehouse")[0].report_id == k.id
    product = sales.rows[0]["Product"]
    hit = memory.search(product)[0]
    assert (hit.report_id, hit.kind, hit.ref) == (s.id, "value", "product")
    # One letter wrong is still found.
    typo = "warehose"
    assert memory.search(typo)[0].report_id == k.id
    assert memory.search("the of and") == []


def test_a_question_finds_its_report(tmp_path, memory):
    (s,) = memory.remember(synth.write(synth.make("sales", 1), "plain", tmp_path, "sales").path)
    (k,) = memory.remember(synth.write(synth.make("stock", 1), "plain", tmp_path, "stock").path)
    planner = BaselinePlanner()
    answer = memory.ask("total stock value by warehouse", planner)
    assert answer.status == "answered"
    assert answer.notes[0].startswith("From stock.csv")
    answer = memory.ask("How is revenue trending?", planner)
    assert answer.planner == "briefing" and answer.notes[0].startswith("From sales.csv")
    assert memory.ask("hello there", planner).status == "clarify"


def test_forgetting_removes_the_rows_and_the_words(tmp_path, memory):
    (done,) = memory.remember(write_csv(tmp_path, SHOP, "shop.csv"))
    table = memory.report(done.id).table
    memory.forget(done.id)
    assert memory.reports() == []
    assert not memory.store.has_table(table)
    assert memory.search("north") == []
    with pytest.raises(KeyError, match="No report"):
        memory.report(done.id)


def test_terms_drop_grammar_and_repeats():
    assert terms("The total of North and north-east sales") == ["north", "east", "sales"]


def test_the_memory_over_http(tmp_path):
    memory = Memory(tmp_path / "http.duckdb")
    client = TestClient(create_app(Session(BaselinePlanner()), memory), base_url="http://localhost")
    path = write_csv(tmp_path, SHOP, "shop.csv")
    with path.open("rb") as handle:
        done = client.post("/api/memory", files={"file": ("shop.csv", handle, "text/csv")}).json()
    report_id = done[0]["id"]
    assert client.get("/api/memory").json()[0]["id"] == report_id
    info = client.get("/api/memory/info").json()
    assert info["reports"] == 1 and info["embedder"].startswith("hash:")
    assert client.get(f"/api/memory/{report_id}").json()["rows"] == 6
    assert client.get(f"/api/memory/{report_id}/brief").json()["measure"] == "sales"
    rows = client.get(f"/api/memory/{report_id}/rows", params={"where": "store:South", "limit": 1}).json()
    assert rows["matching"] == 2 and len(rows["rows"]) == 1
    assert client.get(f"/api/memory/{report_id}/rows", params={"where": "nope"}).status_code == 422
    answer = client.post("/api/memory/ask", json={"question": "What needs attention?"}).json()
    assert answer["status"] == "answered"
    assert client.get("/api/memory/search", params={"q": "cashier"}).json()[0]["ref"] == "cashier"
    assert client.get("/api/memory/search", params={"q": "cashier", "mode": "lexical"}).json()[0]["mode"] == "lexical"
    assert client.get("/api/memory/search", params={"q": "cashier", "mode": "dense"}).json()[0]["mode"] == "dense"
    assert client.get("/api/memory/zzz").status_code == 404
    assert client.delete(f"/api/memory/{report_id}").json() == {"ok": True}
    memory.close()


def test_memory_http_concurrent_requests(tmp_path):
    memory = Memory(tmp_path / "c.duckdb")
    try:
        client = TestClient(create_app(Session(BaselinePlanner()), memory), base_url="http://localhost")
        path = write_csv(tmp_path, SHOP, "shop.csv")
        with path.open("rb") as handle:
            done = client.post("/api/memory", files={"file": ("shop.csv", handle, "text/csv")}).json()
        report_id = done[0]["id"]
        endpoints = [
            "/api/memory/info",
            "/api/memory",
            f"/api/memory/{report_id}/brief",
            f"/api/memory/{report_id}/columns",
        ] * 3
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            responses = list(pool.map(client.get, endpoints))
        assert [r.status_code for r in responses] == [200] * 12
    finally:
        memory.close()
