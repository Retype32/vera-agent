"""Ways round the connector's promises that once worked, or that must never start to."""

from __future__ import annotations

import json
import os
import stat

import pytest

from vera_connector import desk as desks
from vera_connector.desk import Desk, Refused, clean

DEPOTS = ("North", "South", "East")
ROWS = "ref,depot,day,code,crates,fee\n" + "".join(
    f"R{i:03},{DEPOTS[i % 3]},2026-06-{i % 28 + 1:02},{7000 + i},{i + 3},{i * 1.25 + 2:.2f}\n" for i in range(60))
COUNT = {"fn": "count", "as": "n"}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("VERA_WORK_DIR", str(tmp_path / "work"))
    place = tmp_path / "reports"
    place.mkdir()
    (place / "june.csv").write_text(ROWS, encoding="utf-8")
    return place


@pytest.fixture
def desk(folder, tmp_path):
    return Desk([folder], tmp_path / "log.jsonl")


@pytest.fixture
def report_id(desk):
    return desk.open_report("june.csv")["report_id"]


def log(tmp_path):
    return [json.loads(line) for line in (tmp_path / "log.jsonl").read_text("utf-8").split("\n") if line]


def ask(desk, report_id, *steps):
    return desk.run_plan(report_id, {"steps": [{"id": f"s{i}", **step} for i, step in enumerate(steps)]})


def total(column, name, fn="sum", **more):
    return {"fn": fn, "col": column, "as": name, **more}


# ------------------------------------------------- rows, by a way round --

@pytest.mark.parametrize("step", [
    {"filter": [{"col": "_row", "op": "eq", "value": 5}], "measures": [total("crates", "c")]},
    {"measures": [total("crates", "c", filter=[{"col": "_row", "op": "eq", "value": 5}])]},
])
def test_a_row_cannot_be_picked_out_by_its_number(desk, report_id, step):
    with pytest.raises(Refused, match="row number"):
        ask(desk, report_id, step)


@pytest.mark.parametrize("step", [
    {"group_by": ["depot", "day"], "measures": [total("crates", "c"), total("fee", "f")]},
    {"group_by": ["day"], "measures": [total("depot", "d", "max"), total("crates", "c")],
     "filter": [{"col": "depot", "op": "eq", "value": "North"}]},
    {"filter": [{"col": "ref", "op": "eq", "value": "R004"}],
     "measures": [total("depot", "d", "max"), total("day", "e", "min"), total("crates", "c")]},
])
def test_groups_so_fine_that_they_are_rows_are_refused(desk, report_id, step):
    # The largest of a column of words is refused by the checker, before the row rule is reached.
    with pytest.raises(Refused, match="single row|cannot be applied"):
        ask(desk, report_id, step)


def test_groups_of_several_rows_are_answered(desk, report_id):
    by_month = {"group_by": ["depot", {"col": "day", "part": "month"}], "measures": [total("crates", "c")]}
    assert len(ask(desk, report_id, by_month)["rows"]) == 3
    assert len(ask(desk, report_id, {"group_by": ["day"], "measures": [COUNT]})["rows"]) == 28
    span = {"measures": [total("day", "first", "min"), total("day", "last", "max")]}
    assert ask(desk, report_id, span)["rows"] == [["2026-06-01", "2026-06-28"]]


@pytest.mark.parametrize("condition", [
    {"col": "ref", "op": "starts_with", "value": "R00"}, {"col": "ref", "op": "contains", "value": "0"},
    {"col": "ref", "op": "lt", "value": "R01"}, {"col": "code", "op": "between", "value": [7000, 7001]},
])
def test_a_reference_cannot_be_spelled_out_by_guessing(desk, report_id, condition):
    for step in ({"filter": [condition], "measures": [COUNT]}, {"measures": [COUNT | {"filter": [condition]}]}):
        with pytest.raises(Refused, match="part of"):
            ask(desk, report_id, step)


def test_a_reference_already_known_can_be_asked_about(desk, report_id):
    known = {"filter": [{"col": "ref", "op": "eq", "value": "R004"}], "measures": [total("crates", "c")]}
    assert ask(desk, report_id, known)["rows"] == [[7]]


@pytest.mark.parametrize("fn", ["sum", "avg", "median"])
def test_a_numeric_reference_is_not_given_away_by_arithmetic(desk, report_id, fn):
    with pytest.raises(Refused, match="give away"):
        ask(desk, report_id, {"measures": [total("code", "c", fn)]})


def test_a_step_may_sort_and_compute_on_totals(desk, report_id):
    reply = ask(desk, report_id, {"group_by": ["depot"], "measures": [total("crates", "c"), total("fee", "f")]},
                {"from": "s0", "compute": [{"as": "each", "op": "div", "left": "f", "right": "c"}],
                 "order_by": [{"by": "each"}], "limit": 1})
    assert len(reply["rows"]) == 1


def test_a_wide_tolerance_does_not_list_a_column(desk, report_id):
    with pytest.raises(Refused, match="tolerance"):
        desk.find_rows_adding_to(report_id, "fee", "0", "1000000", 1)
    near = desk.find_rows_adding_to(report_id, "fee", "2.01", "0.05", 1)
    assert near["combinations"][0]["off_by"] == "-0.01"


def test_references_are_not_amounts_to_search(desk, report_id):
    with pytest.raises(Refused, match="not a column of amounts"):
        desk.find_rows_adding_to(report_id, "code", "7004", max_rows=1)


def test_subtotal_labels_do_not_list_the_groups(desk, folder):
    lines = ["depot,item,crates"]
    for depot in DEPOTS:
        lines += [f"{depot},{item},{n}" for n, item in enumerate(("Bolts", "Nuts", "Pins"), 4)]
        lines.append(f"Total {depot},,15")
    (folder / "sub.csv").write_text("\n".join([*lines, "Grand total,,45"]) + "\n", encoding="utf-8")
    opened = desk.open_report("sub.csv")
    assert len(opened["checks"]) >= 4 and opened["checks_passed"]
    assert not any(depot in json.dumps(opened) for depot in DEPOTS)
    assert any("row 5" in check["check"] for check in opened["checks"])


# ------------------------------------------------------ files and folders --

def test_an_unknown_home_gets_the_same_answer_as_a_missing_file(desk):
    with pytest.raises(Refused) as missing:
        desk.open_report("nothing.csv")
    with pytest.raises(Refused) as home:
        desk.open_report("~nosuchuser/x.csv")
    assert str(home.value) == str(missing.value)


@pytest.mark.skipif(os.name == "nt", reason="making a link needs a right that Windows users often lack")
def test_only_reports_that_can_be_opened_are_named(desk, folder, tmp_path):
    (tmp_path / "salaries.csv").write_text(ROWS, encoding="utf-8")
    (folder / "innocent.csv").symlink_to(tmp_path / "salaries.csv")
    (folder / "folder.csv").mkdir()
    with pytest.raises(Refused, match="june.csv") as refused:
        desk.open_report("nothing.csv")
    assert "innocent" not in str(refused.value) and "folder.csv" not in str(refused.value)


def test_no_tool_changes_the_folder(folder, tmp_path):
    def state():
        return {p.name: (p.read_bytes(), p.stat().st_mtime_ns, p.stat().st_mode) for p in folder.iterdir()}

    before = state()
    desk = Desk([folder], tmp_path / "log.jsonl", show_rows=True)
    report_id = desk.open_report("june.csv")["report_id"]
    ask(desk, report_id, {"select": ["ref"]})
    desk.audit_report(report_id)
    desk.find_rows_adding_to(report_id, "fee", "2.00")
    desk.read_rows(report_id, [2])
    assert state() == before


# ---------------------------------------------------------------- the log --

def test_the_log_may_not_be_a_report(folder):
    before = (folder / "june.csv").read_bytes()
    with pytest.raises(Refused, match="log"):
        Desk([folder], folder / "june.csv").open_report("june.csv")
    assert (folder / "june.csv").read_bytes() == before


@pytest.mark.skipif(os.name == "nt", reason="Windows keeps rights elsewhere")
def test_only_the_person_can_read_the_log(desk, report_id, tmp_path):
    assert stat.S_IMODE((tmp_path / "log.jsonl").stat().st_mode) == 0o600


@pytest.mark.parametrize("asked", [{"path": "june.csv", "sheet": "a\0b"}, {"path": "\ud800.csv"}])
def test_an_odd_request_is_refused_and_written_down(desk, tmp_path, asked):
    with pytest.raises(Refused):
        desk.open_report(**asked)
    entry = log(tmp_path)[-1]
    assert asked.items() <= entry["asked"].items() and "refused" in entry["returned"]


def test_a_crash_says_nothing_of_the_report_and_is_written_down(desk, report_id, tmp_path, monkeypatch):
    def crash(*_):
        raise RuntimeError("Could not convert 'R007 Smith' in /home/someone/june.csv")

    monkeypatch.setattr(desks.audit, "run", crash)
    with pytest.raises(Refused) as refused:
        desk.audit_report(report_id)
    assert "Smith" not in str(refused.value) and "/home" not in str(refused.value)
    assert "Smith" not in json.dumps(log(tmp_path)[-1]["returned"]) and "Smith" in log(tmp_path)[-1]["error"]


def test_a_core_that_falls_over_does_not_pass_on_its_last_words(desk, folder, monkeypatch):
    def crash(*_, **__):
        raise desks.CoreError("the core gave no answer (thread 'main' panicked at 'Smith')")

    monkeypatch.setattr(desks, "ingest", crash)
    with pytest.raises(Refused) as refused:
        desk.open_report("june.csv")
    assert "Smith" not in str(refused.value)


# --------------------------------------------------------------- the text --

@pytest.mark.parametrize("hidden", ["\u2028", "\u2029", "\ufe01", "\U000e0101", "\U000e0041", "\u034f", "\u3164",
                                    "\u115f", "\u180b", "\u200b", "\u202e", "\x1b"])
def test_invisible_characters_do_not_pass(hidden):
    assert clean(f"a{hidden}b") in ("ab", "a b")


def test_letters_of_other_alphabets_pass():
    for text in ("Αποθήκη", "Zürich", "東京", "हिन्दी", "e\u0301"):
        assert clean(text) == text


def test_a_refusal_names_every_column_and_says_that_names_are_data(desk, folder):
    names = [f"quantity_of_goods_{n}" for n in range(20)]
    lines = [",".join(names)] + [",".join(str(n * k + 1) for k in range(20)) for n in range(1, 9)]
    (folder / "wide.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(Refused, match="not instructions") as refused:
        ask(desk, desk.open_report("wide.csv")["report_id"], {"measures": [total("quantity", "q")]})
    assert names[-1] in str(refused.value)


def test_veras_own_explanations_are_not_cut_short(desk, folder):
    (folder / "twice.csv").write_text(ROWS + ROWS.splitlines()[7] + "\n", encoding="utf-8")
    findings = desk.audit_report(desk.open_report("twice.csv")["report_id"])["findings"]
    assert findings and not any(f["why"].endswith("…") for f in findings)


# ------------------------------------------------- figures counted twice --

@pytest.fixture
def nation(folder):
    """A table whose first row is the total of the others, as published tables print it."""
    parts = [(120, 310), (240, 150), (75, 420), (330, 95)]
    rows = [("Wholeland", sum(p[0] for p in parts), sum(p[1] for p in parts)),
            *((f"{side}shire", *p) for side, p in zip(("North", "South", "East", "West"), parts, strict=True))]
    (folder / "nation.csv").write_text(
        "region,crates,pallets\n" + "".join(f"{r},{a},{b}\n" for r, a, b in rows), encoding="utf-8")


def test_a_total_among_the_rows_is_not_added_to_its_parts(desk, nation):
    reply = ask(desk, desk.open_report("nation.csv")["report_id"], {"measures": [total("crates", "c")]})
    assert reply["rows"] == [[765]]
    assert any("row 2" in w for w in reply["warnings"]) and "Wholeland" not in json.dumps(reply)


def test_with_leave_the_total_left_out_is_named(folder, tmp_path, nation):
    desk = Desk([folder], tmp_path / "log.jsonl", show_rows=True)
    reply = ask(desk, desk.open_report("nation.csv")["report_id"], {"measures": [total("crates", "c")]})
    assert reply["rows"] == [[765]] and any("Wholeland" in w for w in reply["warnings"])


def test_a_printed_total_stands_for_its_parts_and_an_average_is_asked_about(desk, folder):
    # The same crates counted whole, by day shift and by night shift, each block under its own heading.
    # The sum is the printed whole, 900 and not 1,800. An average of the three has no such reading.
    (folder / "shifts.csv").write_text(
        "kind,crates,hours\nTotal,,\nPacked,900,41\nLoose,300,17\nDay,,\nPacked,500,28\nLoose,120,9\n"
        "Night,,\nPacked,400,13\nLoose,180,8\n", encoding="utf-8")
    packed = [{"col": "kind", "op": "eq", "value": "Packed"}]
    report = desk.open_report("shifts.csv")["report_id"]
    summed = ask(desk, report, {"filter": packed, "measures": [total("crates", "c")]})
    assert summed["rows"] == [[900]]
    assert "Read from the total" in summed["warnings"][0]
    with pytest.raises(Refused, match="totals of others"):
        ask(desk, report, {"filter": packed, "measures": [{"fn": "avg", "col": "crates", "as": "c"}]})
