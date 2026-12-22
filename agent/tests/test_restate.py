"""The line above an answer that says how the question was read."""

from __future__ import annotations

import pytest

from vera.agent import Agent
from vera.cli import show_answer
from vera.planner.base import Proposal
from vera.planner.scripted import ScriptedPlanner
from vera.restate import restate

NORTH = {"col": "store", "op": "eq", "value": "North"}


@pytest.mark.parametrize(("steps", "words"), [
    ([{"id": "a", "measures": [{"fn": "sum", "col": "sales", "as": "x"}]}], "total Sales"),
    ([{"id": "a", "filter": [NORTH], "measures": [{"fn": "count", "as": "x"}]}],
     "number of sales lines, where Store is North"),
    ([{"id": "a", "group_by": ["store"], "measures": [{"fn": "sum", "col": "net", "as": "n"}],
       "order_by": [{"by": "n", "dir": "desc"}], "limit": 3}],
     "total Net, for each Store, keeping the 3 with the highest total Net"),
    ([{"id": "a", "group_by": [{"col": "day", "part": "month"}],
       "measures": [{"fn": "avg", "col": "sales", "as": "x"}, {"fn": "max", "col": "net", "as": "y"}]}],
     "average Sales and largest Net, for each month of Day"),
    ([{"id": "a", "measures": [{"fn": "count", "filter": [NORTH], "as": "n"}, {"fn": "count", "as": "all_n"}],
       "compute": [{"as": "share", "op": "div", "left": "n", "right": "all_n"}]}],
     "(number of sales lines where Store is North) ÷ (number of sales lines)"),
    ([{"id": "a", "filter": [{"col": "refunds", "op": "gt", "value": 5},
                             {"col": "day", "op": "between", "value": ["2026-03-01", "2026-03-31"]}],
       "select": ["store", "refunds"]}],
     "the sales lines, where Refunds is over 5 and Day is from 2026-03-01 to 2026-03-31, showing Store and Refunds"),
    ([{"id": "a", "order_by": [{"by": "sales", "dir": "desc"}], "limit": 1}],
     "the sales lines, keeping only the one with the highest Sales"),
    ([{"id": "a", "group_by": ["store"], "measures": [{"fn": "sum", "col": "sales", "as": "s"}]},
      {"id": "b", "from": "a", "measures": [{"fn": "avg", "col": "s", "as": "x"}]}],
     "total Sales, for each Store; then average of that total Sales"),
])
def test_a_plan_is_put_into_words(session, shop, steps, words):
    shop.profile.row_label = "sales line"
    assert restate({"steps": steps}, shop.profile) == words


def test_an_answer_says_how_the_question_was_read(session, shop):
    plan = {"steps": [{"id": "a", "filter": [NORTH], "measures": [{"fn": "count", "as": "x"}]}]}
    agent = Agent(session.store, ScriptedPlanner([Proposal("plan", plan=plan)]))
    answer = agent.ask(shop, "how many rows are for North?")
    assert answer.read_as == "number of rows, where Store is North"
    assert show_answer(answer).splitlines()[0] == "Read as: number of rows, where Store is North"


def test_a_declined_question_has_no_reading(session, shop):
    answer = session.ask(shop.id, "what is the weather?")
    assert answer.read_as == "" and "Read as" not in show_answer(answer)
