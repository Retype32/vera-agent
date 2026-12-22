"""Rows or things: the question is put back when the plan may have counted the wrong one."""

from __future__ import annotations

import pytest

from vera.agent import Agent
from vera.planner.base import Proposal
from vera.planner.baseline import BaselinePlanner
from vera.planner.scripted import ScriptedPlanner
from vera.report import ingest
from vera.store import Store

REPORT = "region,product,units,unit price\nNorth,Gadget,5,2.50\nSouth,Gadget,7,2.50\nNorth,Lamp,2,9.00\n" \
         "South,Lamp,4,9.00\nNorth,Rug,1,30.00\nSouth,Gadget,3,2.50\n"


@pytest.fixture
def loaded(tmp_path):
    path = tmp_path / "sold.csv"
    path.write_text(REPORT, encoding="utf-8")
    store = Store()
    return store, ingest(store, path, use_library=False)


def _count(*filters):
    return Proposal("plan", plan={"steps": [{"id": "a", "filter": list(filters),
                                             "measures": [{"fn": "count", "as": "n"}]}]}, message="")


GADGET = {"col": "product", "op": "eq", "value": "Gadget"}


@pytest.mark.parametrize("question", ["How many Gadgets did we ship?", "Number of gadgets sold",
                                      "How many units of Gadget?", "How many Gadget items did we sell in all?"])
def test_a_count_of_rows_is_not_given_for_a_count_of_things(loaded, question):
    store, report = loaded
    answer = Agent(store, ScriptedPlanner([_count(GADGET)])).ask(report, question)
    assert answer.status == "clarify" and "total units" in answer.text
    assert not answer.rows


def _over(units):
    return {"col": "units", "op": "gt", "value": units}


@pytest.mark.parametrize(("question", "conditions"), [
    ("How many rows are for Gadget?", [GADGET]),
    ("How many sales were over 5 units?", [_over(5)]),
    ("How many rows for Gadget have units over 4?", [GADGET, _over(4)]),
])
def test_a_question_about_rows_is_answered(loaded, question, conditions):
    store, report = loaded
    report.profile.row_label = "sale" if "sales" in question else "row"
    assert Agent(store, ScriptedPlanner([_count(*conditions)])).ask(report, question).status == "answered"


def test_without_a_column_of_how_many_there_is_nothing_to_ask(tmp_path):
    path = tmp_path / "visits.csv"
    path.write_text("site,kind,unit price\nA1,Inspection,2\nB2,Repair,3\nC3,Repair,4\nD4,Repair,4\n", encoding="utf-8")
    store = Store()
    report = ingest(store, path, use_library=False)
    assert Agent(store, BaselinePlanner()).ask(report, "How many Repairs?").rows == [[3]]


def test_what_the_reply_suggests_asking_works(loaded):
    store, report = loaded
    agent = Agent(store, BaselinePlanner())
    asked = agent.ask(report, "How many Gadgets?")
    assert asked.status == "clarify"
    first, second = [part for i, part in enumerate(asked.text.split('"')) if i % 2]
    assert agent.ask(report, first).rows == [[3]]
    assert agent.ask(report, second).rows == [[15]]


def test_how_many_units_adds_the_units_up(loaded):
    store, report = loaded
    agent = Agent(store, BaselinePlanner())
    assert agent.ask(report, "How many units for Gadget?").rows == [[15]]
    by_region = agent.ask(report, "How many units by region?")
    assert sorted(by_region.rows) == [["North", 8], ["South", 14]]
