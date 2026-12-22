"""One printed value is read from a column of text, and nothing is added up there."""

from __future__ import annotations

import pytest

from vera.agent import Agent
from vera.planner.base import Proposal
from vera.planner.scripted import ScriptedPlanner
from vera.printed import heading_as_value
from vera.report import ingest
from vera.store import Store

#: "n/a", "low" and "c" make the column one of text, and most of its cells are still figures.
MARKED = "Kiln,Fired,Cracked\nAsh,412,17\nBriar,388,n/a\nClay,275,low\nDune,391,c\nEmber,407,x\nFlint,399,none\n"


@pytest.fixture
def ask(tmp_path):
    def run(text, question, **step):
        path = tmp_path / "t.csv"
        path.write_text(text, encoding="utf-8")
        store = Store()
        report = ingest(store, path, use_library=False)
        plan = {"steps": [{"id": "a", **step}]}
        return Agent(store, ScriptedPlanner([Proposal("plan", plan=plan)] * 3), managerial=False).ask(report, question)
    return run


def _is(column, value):
    return {"col": column, "op": "eq", "value": value}


def _sum(column):
    return [{"fn": "sum", "col": column, "as": "n"}]


def test_a_figure_in_a_column_of_text_is_read_as_printed(ask):
    answer = ask(MARKED, "How many were cracked in kiln Ash?", filter=[_is("kiln", "Ash")], measures=_sum("cracked"))
    assert answer.status == "answered"
    assert [row[-1] for row in answer.rows] == ["17"]
    assert answer.source_rows == [2]


def test_a_column_of_text_is_never_added_up(ask):
    answer = ask(MARKED, "How many were cracked in total?", measures=_sum("cracked"))
    assert answer.status == "cannot_answer"


def test_a_mark_in_place_of_a_figure_is_not_given_as_one(ask):
    answer = ask(MARKED, "How many were cracked in kiln Clay?", filter=[_is("kiln", "Clay")], measures=_sum("cracked"))
    assert answer.status == "cannot_answer"


STOCK = "Part,Bin,Short by\nHinge,A4,3\nLatch,B1,0\nBolt,C7,3\nCatch,A9,1\n"


@pytest.mark.parametrize(("question", "parts"), [
    ("What is the part that is short by 3?", ["Hinge", "Bolt"]),
    ("Give me one part that is short by 3.", ["Hinge"]),
    ("What is the first part that is short by 3?", ["Hinge"]),
])
def test_a_limit_nobody_asked_for_does_not_hide_a_second_match(ask, question, parts):
    answer = ask(STOCK, question, filter=[_is("short_by", 3)], select=["part"], limit=1)
    assert [row[-1] for row in answer.rows] == parts


def test_the_top_of_an_ordered_list_keeps_its_limit(ask):
    answer = ask(STOCK, "Which part is short by the most?", select=["part", "short_by"], limit=1,
                 order_by=[{"by": "short_by", "dir": "desc"}])
    assert len(answer.rows) == 1


#: The heading comes again further down, as it does where a report starts a new page.
PAGED = "Route,Calls per week,Note\nHarbour,14,a\nMill,9,b\nRoute,Calls per week,Note\nStation,21,a\nPark,6,b\n"


def test_a_plan_that_looks_for_a_heading_among_the_values_is_sent_back(tmp_path):
    path = tmp_path / "t.csv"
    path.write_text(PAGED, encoding="utf-8")
    report = ingest(Store(), path, use_library=False)
    column = report.profile.columns[1]
    plan = {"steps": [{"id": "a", "filter": [_is(column.name, "Calls per Week")],
                       "measures": [{"fn": "count", "as": "n"}]}]}
    found = heading_as_value(plan, report)
    assert found and "heading" in found["message"]
    plan["steps"][0]["filter"] = [_is("route", "Route")]
    assert heading_as_value(plan, report) is None  # One word can be a heading and a value too.
    plan["steps"][0]["filter"] = [_is("route", "Harbour")]
    assert heading_as_value(plan, report) is None
