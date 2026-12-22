"""A sum of some rows that is larger than the total of the table counts something twice."""

from __future__ import annotations

import pytest

from vera.agent import Agent
from vera.planner.base import Proposal
from vera.planner.scripted import ScriptedPlanner
from vera.report import ingest
from vera.store import Store

#: No two of its groups add up, so no arithmetic shows what belongs to what.
CLUB = """Members,Paid,Visits
"Total members",940,3120
Under 30,410,1702
Has a locker,655,2204
Comes by bus,518,1391
Has a trainer,206,1187
"""


@pytest.fixture
def ask(tmp_path):
    def run(text, question, *plans):
        path = tmp_path / "t.csv"
        path.write_text(text, encoding="utf-8")
        store = Store()
        report = ingest(store, path, use_library=False)
        proposals = [Proposal("plan", plan={"steps": [{"id": "a", **p}]}, message="") for p in plans]
        return Agent(store, ScriptedPlanner(proposals), max_repairs=len(plans) - 1).ask(report, question)
    return run


def _sum(*names):
    return {"filter": [{"col": "members", "op": "in", "value": list(names)}],
            "measures": [{"fn": "sum", "col": "paid", "as": "n"}]}


def test_a_sum_above_the_printed_total_is_sent_back(ask):
    question = "How many members under 30 with a locker paid?"
    answer = ask(CLUB, question, _sum("Under 30", "Has a locker"))
    assert answer.status == "cannot_answer" and "940" in answer.text
    assert ask(CLUB, question, _sum("Under 30", "Has a locker"), _sum("Under 30")).rows == [[410]]


def test_a_sum_below_the_total_or_a_single_row_is_let_through(ask):
    assert ask(CLUB, "Total paid, under 30 and has a trainer?", _sum("Under 30", "Has a trainer")).rows == [[616]]
    low = CLUB.replace("940,3120", "400,3120")
    assert ask(low, "How many under 30 paid?", _sum("Under 30")).rows == [[410]]


def test_a_total_that_covers_part_of_the_table_sets_no_limit(ask):
    text = ("Shop,Item,Paid\nEast,Pears,120\nEast,Plums,75\nEast Total,,195\nWest,Pears,460\nWest,Plums,312\n"
            "West Total,,772\n")
    plan = {"filter": [{"col": "shop", "op": "eq", "value": "West"}],
            "measures": [{"fn": "sum", "col": "paid", "as": "n"}]}
    assert ask(text, "Total paid in West?", plan).rows == [[772]]


#: A person may take several courses, and the total counts each person once.
COURSES = """Course,Town,Coast,Hills
Welding,310,122,97
Baking,275,140,88
Sewing,198,76,64
All visitors total,560,231,170
"""


def test_rows_that_overlap_in_every_column_are_not_added_up(ask):
    plan = {"measures": [{"fn": "sum", "col": "coast", "as": "n"}]}
    answer = ask(COURSES, "How many visitors on the coast?", plan)
    assert answer.status == "clarify" and "338" in answer.text and "231" in answer.text
    # One column that is off may be a wrong total. That is said beside the answer.
    one = COURSES.replace("560,231,170", "783,231,249")
    assert ask(one, "How many visitors on the coast?", plan).rows == [[338]]
