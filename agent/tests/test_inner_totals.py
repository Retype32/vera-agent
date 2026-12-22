"""Totals that sit among the rows: never ranked against their parts, never counted twice."""

from __future__ import annotations

import pytest

from vera import synth
from vera.agent import Agent
from vera.planner.base import Proposal
from vera.planner.scripted import ScriptedPlanner
from vera.report import ingest
from vera.store import Store
from vera.totals import inner_totals

REGIONS = "Region,Visits,Hours\nEast,120,31\nNorth,75,44\nSouth,230,18\nMidland,425,93\nWest,60,12\nCoast,95,27\n"
#: The same people counted whole, by sex, and by age.
PEOPLE = ("Kind,Persons,Hours\nTotal,,\nWorking,900,41\nRetired,300,17\nMen,,\nWorking,500,28\nRetired,120,9\n"
          "Women,,\nWorking,400,13\nRetired,180,8\n")


@pytest.fixture
def ask(tmp_path):
    def run(text, question, **step):
        path = tmp_path / "t.csv"
        path.write_text(text, encoding="utf-8")
        store = Store()
        report = ingest(store, path, use_library=False)
        plan = {"steps": [{"id": "a", **step}]}
        return Agent(store, ScriptedPlanner([Proposal("plan", plan=plan, message="")])).ask(report, question)
    return run


def _of(fn, column, name="n"):
    return [{"fn": fn, "col": column, "as": name}]


def test_a_total_after_or_before_its_parts_is_found(tmp_path):
    store = Store()
    before = "Region,Visits,Hours\nMidland,425,93\nEast,120,31\nNorth,75,44\nSouth,230,18\nWest,60,12\nCoast,95,27\n"
    for text, row, parts in ((REGIONS, 5, [2, 3, 4]), (before, 2, [3, 4, 5])):
        path = tmp_path / "t.csv"
        path.write_text(text, encoding="utf-8")
        report = ingest(store, path, use_library=False)
        found = inner_totals(store, report)
        assert {t.row: t.parts for t in found} == {row: parts}
        assert found[0].label == "Midland"


def test_a_total_is_not_ranked_against_its_parts(ask):
    rank = {"group_by": ["region"], "measures": _of("sum", "visits"), "order_by": [{"by": "n", "dir": "desc"}]}
    answer = ask(REGIONS, "Which region has most visits?", **rank, limit=1)
    assert answer.rows == [["South", 230]]
    assert any("Midland (row 5)" in note for note in answer.notes)
    assert "_row" not in answer.read_as and "row is not" not in answer.read_as
    # Without a limit nothing is ranked away, and the total may be listed.
    assert len(ask(REGIONS, "Visits by region", **rank).rows) == 6


def test_a_total_is_not_added_to_its_parts(ask):
    answer = ask(REGIONS, "Total visits?", measures=_of("sum", "visits"))
    assert answer.rows == [[120 + 75 + 230 + 60 + 95]]
    assert any("Midland" in note for note in answer.notes)


def test_asking_for_the_total_row_itself_works(ask):
    named = [{"col": "region", "op": "eq", "value": "Midland"}]
    assert ask(REGIONS, "Visits in Midland?", filter=named, measures=_of("sum", "visits")).rows == [[425]]


def test_a_named_total_stands_for_its_groups(ask):
    working = [{"col": "kind", "op": "eq", "value": "Working"}]
    answer = ask(PEOPLE, "How many persons work?", filter=working, measures=_of("sum", "persons"))
    assert answer.rows == [[900]]
    assert any("Total (row 3)" in note for note in answer.notes)
    only = [*working, {"col": "section", "op": "eq", "value": "Total"}]
    assert ask(PEOPLE, "How many persons work in total?", filter=only, measures=_of("sum", "persons")).rows == [[900]]


def test_an_average_over_a_named_total_and_its_groups_is_asked_about(ask):
    working = [{"col": "kind", "op": "eq", "value": "Working"}]
    answer = ask(PEOPLE, "Average of persons that work?", filter=working, measures=_of("avg", "persons"))
    assert answer.status == "clarify" and "Total" in answer.text and not answer.rows


def test_no_total_is_seen_in_ordinary_rows(tmp_path):
    store = Store()
    for family in synth.FAMILIES:
        for seed in range(3):
            path = synth.write(synth.make(family, seed), "plain", tmp_path, f"{family}{seed}").path
            assert inner_totals(store, ingest(store, path, use_library=False)) == []
    path = tmp_path / "names.csv"
    path.write_text("supplier,paid,fee\nTotal Tools Ltd,5,1\nAsh,2,3\nElm,3,9\n", encoding="utf-8")
    assert inner_totals(store, ingest(store, path, use_library=False)) == []


def test_a_group_of_no_rows_is_no_answer(ask):
    none = [{"col": "visits", "op": "gt", "value": 9999}]
    answer = ask(REGIONS, "Which region had over 9999 visits?", filter=none, group_by=["region"],
                 measures=_of("sum", "visits"))
    assert answer.status == "cannot_answer" and "No row" in answer.text


YEARLY = "Year,Quarter,Claims\n2021,,100\n2022,,90\n2021,Q1,40\n2021,Q2,35\n2021,Q3,15\n2021,Q4,10\n2022,Q1,20\n" \
         "2022,Q2,30\n2022,Q3,25\n2022,Q4,15\n"


def test_a_yearly_row_far_from_its_quarters_is_not_added_to_them(ask):
    answer = ask(YEARLY, "Total claims in 2021?", filter=[{"col": "year", "op": "eq", "value": 2021}],
                 measures=_of("sum", "claims"))
    assert answer.rows == [[100]]
    assert any("row 2" in note for note in answer.notes)


def test_rows_that_only_happen_to_be_close_are_all_added(ask):
    text = YEARLY.replace("2021,,100", "2021,,101")
    answer = ask(text, "Total claims in 2021?", filter=[{"col": "year", "op": "eq", "value": 2021}],
                 measures=_of("sum", "claims"))
    assert answer.rows == [[201]]
