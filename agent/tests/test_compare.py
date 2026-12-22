"""Two versions of a report: every row accounted for, and never matched on a guess."""

from __future__ import annotations

from decimal import Decimal

import pytest

from vera.compare import NeedsKey, compare
from vera.evals import compare_pairs
from vera.report import ingest
from vera.store import Store

BEFORE = "ref,depot,crates,fee\nR1,North,5,1.10\nR2,South,7,2.20\nR3,East,9,3.30\nR4,North,2,4.40\nR5,East,1,5.00\n"
AFTER = "ref,depot,crates,fee\nR9,South,4,9.90\nR3,North,9,3.30\nR2,South,8,2.25\nR1,North,5,1.10\nR5,East,1,5.00\n"


@pytest.fixture
def load(tmp_path):
    store = Store()

    def read(name, text):
        path = tmp_path / name
        path.write_text(text, encoding="utf-8")
        return ingest(store, path, use_library=False)
    return store, read


def test_every_row_lands_in_one_place_and_the_parts_add_up(load):
    store, read = load
    found = compare(store, read("a.csv", BEFORE), read("b.csv", AFTER), measure="fee", by="depot")
    assert found.key == ["ref"] and found.unchanged == 2
    assert {(c.kind, c.key[0], c.effect, c.before_row, c.after_row) for c in found.changes} == {
        ("new", "R9", "9.9", None, 2), ("missing", "R4", "-4.4", 5, None),
        ("changed", "R2", "0.05", 3, 4), ("moved", "R3", "0", 4, 3)}
    assert (found.total_before, found.total_after, found.change) == ("16", "21.55", "5.55")
    by_depot = {g[0]: g[1:] for g in found.groups}
    assert by_depot["North"] == ["5.5", "4.4", "-1.1", "0", "-4.4", "0", "3.3"]
    assert sum(Decimal(g[3]) for g in found.groups) == Decimal(found.change)
    assert "went from 16.00 to 21.55: +5.55" in found.text and "R9: new, 9.90 (row 2 after)" in found.text


def test_a_summary_is_matched_by_its_group(load):
    store, read = load
    a = read("a.csv", "Region,Sales\nNorth,10\nSouth,20\nEast,30\n")
    b = read("b.csv", "Region,Sales\nEast,30\nnorth,15\nSouth,20\nWest,1\n")
    found = compare(store, a, b)
    assert found.key == ["region"] and found.change == "6"
    assert [(c.kind, c.key) for c in found.changes] == [("changed", ["north"]), ("new", ["West"])]


def test_without_a_name_for_each_row_it_asks(load):
    store, read = load
    text = "depot,day,crates\nNorth,Mon,1\nNorth,Mon,2\nSouth,Tue,3\nSouth,Mon,4\n"
    a, b = read("a.csv", text), read("b.csv", text.replace("3", "5"))
    with pytest.raises(NeedsKey, match="No column names each row once"):
        compare(store, a, b)
    with pytest.raises(NeedsKey, match='"north / mon" is on rows 2, 3 of a.csv'):
        compare(store, a, b, key=["depot", "day"])
    with pytest.raises(NeedsKey, match="not a column of both"):
        compare(store, a, b, key=["seal"])


def test_two_columns_together_can_name_a_row(load):
    store, read = load
    a = read("a.csv", "depot,day,crates\nNorth,Mon,1\nNorth,Tue,2\nSouth,Mon,3\nSouth,Tue,4\n")
    b = read("b.csv", "depot,day,crates\nNorth,Mon,1\nNorth,Tue,2\nSouth,Mon,3\nSouth,Tue,9\n")
    assert compare(store, a, b).key == ["depot", "day"]


def test_what_would_mislead_is_said(load):
    store, read = load
    a = read("a.csv", "no,name,crates,old\n1,Ash,1,x\n2,Elm,2,y\n3,Oak,3,z\n4,Fir,4,z\n")
    b = read("b.csv", "no,name,crates,late\n1,Yew,1,x\n2,Ash,1,y\n3,Elm,2,z\n4,Oak,3,z\n")
    notes = " ".join(compare(store, a, b, key=["no"]).notes)
    assert "running number" in notes and "Only in a.csv: old." in notes and "Only in b.csv: late." in notes


def test_the_same_report_twice_and_no_amounts_are_refused(load):
    store, read = load
    a = read("a.csv", BEFORE)
    with pytest.raises(NeedsKey, match="same report"):
        compare(store, a, a)
    with pytest.raises(NeedsKey, match="not a column of amounts"):
        compare(store, a, read("b.csv", AFTER), measure="depot")


def test_planted_edits_are_all_found_and_nothing_is_invented(tmp_path):
    counts = compare_pairs(Store(), tmp_path, 20)
    assert counts["exact"] == 20 and counts["found"] == counts["edits"] > 60 and counts["invented"] == 0
