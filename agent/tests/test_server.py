"""The web service, through its own interface."""

from __future__ import annotations

import socket

import pytest
from fastapi.testclient import TestClient

from vera import cli
from vera.planner.baseline import BaselinePlanner
from vera.server import create_app
from vera.session import Session

from .conftest import SHOP


@pytest.fixture
def client():
    return TestClient(create_app(Session(BaselinePlanner())), base_url="http://localhost")


@pytest.fixture
def report_id(client):
    reply = client.post("/api/reports", files={"file": ("shop.csv", SHOP.encode(), "text/csv")})
    assert reply.status_code == 200, reply.text
    return reply.json()["id"]


def test_upload_describes_the_report(client):
    body = client.post("/api/reports", files={"file": ("shop.csv", SHOP.encode(), "text/csv")}).json()
    assert body["rows"] == 6 and body["layout"]["header_row"] == 1
    assert [c["name"] for c in body["profile"]["columns"]] == ["store", "cashier", "day", "sales", "refunds", "net"]
    assert body["profile"]["relations"][0]["text"] == "net = sales − refunds"
    assert body["profile"]["checks_passed"] is True
    assert client.get("/api/reports").json()[0]["file_name"] == "shop.csv"
    assert client.get("/api/health").json() == {"ok": True, "planner": "baseline", "reports": 1}


def test_ask_audit_rows_and_solve(client, report_id):
    answer = client.post(f"/api/reports/{report_id}/ask", json={"question": "total sales by store"}).json()
    assert answer["status"] == "answered"
    assert answer["rows"] == [["East", "60.25"], ["North", "430.5"], ["South", "420"]]
    assert answer["trace"][0]["sql"].startswith("WITH")
    assert client.get(f"/api/reports/{report_id}/audit").status_code == 200
    rows = client.get(f"/api/reports/{report_id}/rows", params={"rows": "3,5"}).json()
    assert [r[0] for r in rows["rows"]] == [3, 5] and rows["columns"][0] == "_row"
    solved = client.post(f"/api/reports/{report_id}/solve", json={"column": "sales", "target": "180.00",
                                                                  "max_items": 2}).json()
    assert [s["ids"] for s in solved["solutions"]] == [[2, 4]]
    assert solved["solutions"][0]["sum"] == "180.00"


def test_corrections_are_saved(client, report_id):
    edits = {"columns": {"sales": {"label": "Takings", "synonyms": ["takings"]}}, "row_label": "shift"}
    body = client.post(f"/api/reports/{report_id}/profile", json=edits).json()
    assert body["profile"]["status"] == "confirmed" and body["profile"]["row_label"] == "shift"
    answer = client.post(f"/api/reports/{report_id}/ask", json={"question": "total takings"}).json()
    assert answer["text"] == "total sales: 910.75."
    bad = client.post(f"/api/reports/{report_id}/profile", json={"columns": {"store": {"role": "measure"}}})
    assert bad.status_code == 422


def test_what_is_refused(client, report_id):
    assert client.post("/api/reports", files={"file": ("x.exe", b"MZ", "application/octet-stream")}).status_code == 415
    assert client.post("/api/reports", files={"file": ("x.csv", b"nothing\nhere\n", "text/csv")}).status_code == 422
    assert client.get("/api/reports/nope").status_code == 404
    assert client.get(f"/api/reports/{report_id}/rows", params={"rows": "1;drop"}).status_code == 422
    assert client.post(f"/api/reports/{report_id}/solve", json={"column": "store", "target": "1"}).status_code == 422


def test_investigate_endpoint(client, report_id):
    res = client.post(
        f"/api/reports/{report_id}/investigate",
        json={"question": "Investigate what drives net", "max_steps": 3},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "completed"
    assert body["budget_max"] == 3 and 2 <= body["budget_used"] <= 3
    assert body["steps"][0]["trace"][0]["sql"].startswith("WITH")


@pytest.mark.parametrize("headers", [
    {"Host": "rebind.example"},
    {"Origin": "https://foreign.example"},
    {"Origin": "null"},
    {"Origin": "http://localhost:9000"},
    {"Sec-Fetch-Site": "cross-site"},
])
def test_local_browser_boundary_rejects_before_mutation(client, headers):
    result = client.post("/api/reports", headers=headers, files={"file": ("sample.csv", SHOP)})
    assert result.status_code == 403
    assert client.get("/api/reports").json() == []


def test_local_browser_boundary_allows_same_origin_and_no_cache(client):
    result = client.post("/api/reports", headers={"Origin": "http://localhost"},
                         files={"file": ("sample.csv", SHOP)})
    assert result.status_code == 200
    assert result.headers["cache-control"] == "no-store"
    assert result.headers["x-frame-options"] == "DENY"
    assert client.get("/api/health", headers={"Host": "[::1]:8756"}).status_code == 200


def test_synthetic_demo_runs_real_reader_checker_and_audit(client):
    sample = client.post("/api/demo")
    assert sample.status_code == 200
    report = sample.json()["report"]
    questions = sample.json()["questions"]
    assert report["rows"] == 12 and report["profile"]["checks_passed"]
    assert report["file_name"] == "vera-synthetic-retail.csv"
    assert client.post("/api/demo").json()["report"]["id"] == report["id"]
    assert len(client.get("/api/reports").json()) == 1
    answers = [client.post(f"/api/reports/{report['id']}/ask", json={"question": q}).json() for q in questions]
    assert [a["status"] for a in answers] == ["answered", "answered", "answered", "cannot_answer"]
    assert answers[0]["rows"] == [["11100"]]
    assert answers[1]["rows"] == [["Alder", "3920"], ["Birch", "4420"], ["Cedar", "2525"]]
    assert answers[2]["rows"] == [["Birch", "4550"]]
    assert all(a["claims"] and a["trace"] for a in answers[:3])
    findings = client.get(f"/api/reports/{report['id']}/audit").json()
    assert any(f["rule"] == "duplicate_rows" and f["rows"] == [8, 9] for f in findings)


def test_two_versions_are_compared_and_a_missing_key_is_asked_for(client, report_id):
    later = SHOP.replace(SHOP.splitlines()[-1], SHOP.splitlines()[-1] + "9")
    other = client.post("/api/reports", files={"file": ("later.csv", later.encode(), "text/csv")}).json()["id"]
    asked = client.post("/api/compare", json={"before": report_id, "after": other, "key": ["nothing"]})
    assert asked.status_code == 422 and "not a column of both" in asked.json()["detail"]
    assert client.post("/api/compare", json={"before": report_id, "after": "nope"}).status_code == 404
    columns = [c["name"] for c in client.get(f"/api/reports/{report_id}").json()["profile"]["columns"]]
    body = client.post("/api/compare", json={"before": report_id, "after": other, "key": columns}).json()
    assert body["before"] == "shop.csv" and body["after"] == "later.csv"
    assert sum(float(p["effect"]) for p in body["parts"].values()) == float(body["change"])


def test_the_demo_has_two_versions_whose_difference_is_explained(client):
    sample = client.post("/api/demo/versions").json()
    assert client.post("/api/demo/versions").json()["after"]["id"] == sample["after"]["id"]
    assert len(client.get("/api/reports").json()) == 2
    body = client.post("/api/compare", json={"before": sample["before"]["id"], "after": sample["after"]["id"],
                                             "measure": sample["measure"], "by": sample["by"]}).json()
    assert body["change"] == "375"


@pytest.mark.parametrize(("name", "content", "said"), [
    ("broken.xlsx", b"not a workbook", "I could not open broken.xlsx as a workbook."),
    ("notes.txt", b"hello there\nthis is not a table\n", "I found no table in notes.txt."),
    ("empty.csv", b"", "empty.csv is empty."),
])
def test_a_refused_file_is_explained_without_library_errors(client, name, content, said):
    reply = client.post("/api/reports", files={"file": (name, content)})
    assert reply.status_code == 422 and reply.json()["detail"].startswith(said)
    assert "Zip" not in reply.json()["detail"]


def test_a_busy_port_is_explained(capfd):
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]
        with pytest.raises(SystemExit) as stopped:
            cli.main(["serve", "--port", str(port), "--planner", "baseline"])
    assert stopped.value.code != 0
    said = capfd.readouterr().err
    assert f"Port {port} is already in use" in said and "Errno" not in said
