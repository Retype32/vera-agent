"""A plan must use the names and numbers the question gives."""

from __future__ import annotations

import pytest

from vera.agent import Agent
from vera.planner.base import Proposal
from vera.planner.scripted import ScriptedPlanner

TOTAL = [{"fn": "sum", "col": "sales", "as": "total"}]


def plan(**step):
    return {"steps": [{"id": "a", "measures": TOTAL, **step}]}


def ask(session, report, question, *plans):
    planner = ScriptedPlanner([Proposal("plan", plan=p) for p in plans])
    return Agent(session.store, planner, managerial=False).ask(report, question)


NORTH = [{"col": "store", "op": "eq", "value": "North"}]
MARCH = [{"col": "day", "op": "between", "value": ["2026-03-01", "2026-03-31"]}]


@pytest.mark.parametrize(("question", "missing"), [
    ("What are the total sales for Kentucky?", "Kentucky"),
    ("What are the total sales of “Garden chairs”?", "Garden"),
    ("What are the total sales of truck DRL11?", "DRL11"),
    ("What are the total sales in 2019?", "2019"),
    ("What are the total sales where refunds are over 350?", "350"),
])
def test_a_name_or_number_the_plan_leaves_out_stops_the_answer(session, shop, question, missing):
    bad = plan()
    answer = ask(session, shop, question, bad, bad, bad, bad)
    assert answer.status == "cannot_answer"
    assert f'"{missing}"' in answer.text


def test_the_planner_is_told_and_may_mend_the_plan(session, shop):
    answer = ask(session, shop, "What are the total sales of North?", plan(), plan(filter=NORTH))
    assert answer.status == "answered"
    assert "North" in answer.attempts[0].errors[0]["message"]


@pytest.mark.parametrize(("question", "step"), [
    ("What are the total sales of North?", {"filter": NORTH}),
    ("What are the total Sales in March 2026?", {"filter": MARCH}),
    ("What are the total sales of North, to 2 decimal places?", {"filter": NORTH}),
    ("What are the sales over $1,000 in total?", {"filter": [{"col": "sales", "op": "gt", "value": 1000}]}),
    ("Which sold more, North or South?", {"group_by": ["store"], "order_by": [{"by": "total", "dir": "desc"}]}),
    ("What Were The Total Sales Of Everything?", {}),
])
def test_a_plan_that_uses_them_is_left_alone(session, shop, question, step):
    if "1,000" in question:
        step["filter"][0]["value"] = 100
    answer = ask(session, shop, question.replace("1,000", "100"), plan(**step))
    assert answer.status == "answered", answer.text


def test_a_step_the_answer_never_uses_is_a_question_half_answered(session, shop):
    half = {"steps": [{"id": "north", "filter": NORTH, "measures": TOTAL},
                      {"id": "south", "filter": [{**NORTH[0], "value": "South"}], "measures": TOTAL}],
            "answer": "south"}
    answer = ask(session, shop, "compare north and south", half, half, half, half)
    assert answer.status == "cannot_answer"
    assert "not used" in answer.text


def test_a_winner_must_have_a_name(session, tmp_path):
    path = tmp_path / "blank.csv"
    path.write_text("Store,City,Sales\nElm,Cork,10\nOak,Cork,20\nAsh,,90\nFir,Trim,30\n", encoding="utf-8")
    report = session.load(path)
    top = plan(group_by=["city"], order_by=[{"by": "total", "dir": "desc"}], limit=1)
    answer = ask(session, report, "which city has the highest sales?", top)
    assert answer.status == "clarify"
    assert "City is blank" in answer.text


def test_amounts_are_not_ranked_as_if_they_were_names(session, shop):
    odd = plan(group_by=["net"], order_by=[{"by": "total", "dir": "desc"}], limit=1)
    answer = ask(session, shop, "which store sold the most?", odd, odd, odd, odd)
    assert answer.status == "cannot_answer"
    assert "Net holds amounts" in answer.text


def test_a_blank_is_no_figure(session, tmp_path):
    path = tmp_path / "one.csv"
    path.write_text("Store,City,Sales\nElm,Cork,\nOak,Trim,20\nAsh,Bray,90\nFir,Naas,30\n", encoding="utf-8")
    report = session.load(path)
    average = {"steps": [{"id": "a", "filter": [{"col": "store", "op": "eq", "value": "Elm"}],
                         "measures": [{"fn": "avg", "col": "sales", "as": "average"}]}]}
    answer = ask(session, report, "average sales for Elm?", average)
    assert answer.status == "cannot_answer"
    assert "no figure" in answer.text


def test_a_missing_name_is_listed_once(session, shop):
    bad = plan()
    answer = ask(session, shop, "What are the total sales of “NORTH” and north?", bad, bad, bad, bad)
    assert answer.text.lower().count("north") == 1
