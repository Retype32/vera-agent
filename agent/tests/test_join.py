"""Figures worked out in separate steps are joined, and nothing else is."""

from __future__ import annotations

from vera.agent import Agent
from vera.join import join_steps
from vera.planner.base import Proposal
from vera.planner.scripted import ScriptedPlanner


def figure(name, store):
    return {"id": name, "filter": [{"col": "store", "op": "eq", "value": store}],
            "measures": [{"fn": "sum", "col": "sales", "as": name}]}


LAST = {"id": "gap", "from": "north", "compute": [{"as": "diff", "op": "sub", "left": "north", "right": "south"}],
        "order_by": [{"by": "diff", "dir": "desc"}], "limit": 1}


def report(session, tmp_path):
    path = tmp_path / "two.csv"
    path.write_text("Store,Sales\nNorth,30\nSouth,20\nNorth,5\nEast,11\n", encoding="utf-8")
    return session.load(path)


def ask(session, table, question, plan):
    return Agent(session.store, ScriptedPlanner([Proposal("plan", plan=plan)]), managerial=False).ask(table, question)


def test_two_figures_in_two_steps_can_be_subtracted(session, tmp_path):
    answer = ask(session, report(session, tmp_path), "What is the difference in sales between North and South?",
                 {"steps": [figure("north", "North"), figure("south", "South"), LAST]})
    assert answer.status == "answered"
    assert [float(v) for v in answer.rows[0]] == [35, 20, 15]
    assert len(answer.attempts) == 1


def test_which_is_higher_is_still_finished_beside_the_difference(session, tmp_path):
    answer = ask(session, report(session, tmp_path), "Compare the sales of North and South. Which is higher?",
                 {"steps": [figure("north", "North"), figure("south", "South"), LAST]})
    assert answer.compared and "North" in answer.compared[0]


def test_other_plans_are_left_alone():
    grouped = {**figure("north", "North"), "group_by": ["store"]}
    assert join_steps({"steps": [grouped, figure("south", "South"), LAST]}) is None
    assert join_steps({"steps": [figure("north", "North"), figure("north", "South"), LAST]}) is None
    assert join_steps({"steps": [figure("north", "North"), figure("south", "South")]}) is None
    narrowed = {**LAST, "filter": [{"col": "north", "op": "gt", "value": 1}]}
    assert join_steps({"steps": [figure("north", "North"), narrowed]}) is None


def test_a_joined_plan_is_still_checked(session, tmp_path):
    bad = figure("south", "South")
    bad["measures"][0]["col"] = "profit"
    answer = ask(session, report(session, tmp_path), "What is the difference in sales between North and South?",
                 {"steps": [figure("north", "North"), bad, LAST]})
    assert answer.status != "answered"
