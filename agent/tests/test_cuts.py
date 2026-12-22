"""One total divided in several ways in one table: by sex, by trade, by shift."""

from __future__ import annotations

import pytest

from vera import synth
from vera.agent import Agent
from vera.cuts import cuts
from vera.planner.base import Proposal
from vera.planner.scripted import ScriptedPlanner
from vera.report import ingest
from vera.store import Store
from vera.totals import inner_totals

STAFF = """Crew,Persons,Hours paid,New hires
"Total crew",9400,3512,871
Men,5100,1893,402
Women,4300,1619,469
Growing trades,1250,433,96
Driving trades,2310,1004,215
Office trades,3140,1166,318
Kitchen trades,2700,909,242
Day shift,7205,2957,530
Night shift,2195,555,341
"""
#: The same with the whole as one more row, under a name that does not say so.
UNNAMED = STAFF.replace('"Total crew"', "All staff")
#: With rows at the end that are no division of the total.
MORE = STAFF + "Living abroad,310,77,45\nOwn a car,6120,2204,388\n"


@pytest.fixture
def ask(tmp_path):
    def run(text, question, **step):
        path = tmp_path / "t.csv"
        path.write_text(text, encoding="utf-8")
        store = Store()
        report = ingest(store, path, use_library=False)
        plan = {"steps": [{"id": "a", **step}]}
        return Agent(store, ScriptedPlanner([Proposal("plan", plan=plan, message="")]), max_repairs=0).ask(
            report, question)
    return run


SUM = {"measures": [{"fn": "sum", "col": "persons", "as": "n"}]}
FIRST = {"group_by": ["crew"], **SUM, "order_by": [{"by": "n", "dir": "desc"}], "limit": 1}


@pytest.mark.parametrize("text", [STAFF, UNNAMED, MORE])
def test_a_sum_over_everything_is_the_total_once(ask, text):
    answer = ask(text, "Total persons in the crew?", **SUM)
    assert answer.rows == [[9400]]
    assert answer.notes


def test_a_ranking_stays_within_the_division_the_question_names(ask):
    answer = ask(STAFF, "Which trade has most persons?", **FIRST)
    assert answer.rows == [["Office trades", 3140]]
    assert any("other ways" in note for note in answer.notes)


def test_a_ranking_over_several_divisions_is_asked_about(ask):
    answer = ask(STAFF, "Which group has most persons?", **FIRST)
    assert answer.status == "clarify" and "Men, Women" in answer.text and "Day shift, Night shift" in answer.text


def test_a_choice_of_rows_within_one_division_is_left_alone(ask):
    chosen = [{"col": "crew", "op": "in", "value": ["Office trades", "Kitchen trades"]}]
    assert ask(STAFF, "Persons in Office and Kitchen trades in total?", filter=chosen, **SUM).rows == [[5840]]
    assert ask(STAFF, "Which of the two has most, Office or Kitchen trades?", filter=chosen, **FIRST).rows == \
        [["Office trades", 3140]]


def test_ordinary_reports_have_no_divisions(tmp_path):
    store = Store()
    for family in synth.FAMILIES:
        for seed in range(3):
            path = synth.write(synth.make(family, seed), "plain", tmp_path, f"{family}{seed}").path
            report = ingest(store, path, use_library=False)
            assert len(cuts(store, report, inner_totals(store, report))) < 2


def test_a_total_that_every_division_comes_to_is_no_contradiction(ask, tmp_path):
    assert not any("do not add up" in note for note in ask(STAFF, "Total persons in the crew?", **SUM).notes)
    path = tmp_path / "wrong.csv"
    path.write_text("Shop,Boxes,Crates\nEast,120,31\nNorth,75,44\nWest,60,12\nTotal,300,87\n", encoding="utf-8")
    assert [c.ok for c in ingest(Store(), path, use_library=False).profile.checks] == [False]


def test_a_question_about_ages_is_not_about_the_groups_that_share_one_age(ask):
    from tests.test_levels import AGES

    answer = ask(AGES, "Which age band has fewest relay swimmers?", select=["age_and_group", "relays"],
                 order_by=[{"by": "relays", "dir": "asc"}], limit=1)
    assert [row[-2:] for row in answer.rows] == [["10 to 17 years", 7]]


def test_a_confirmed_total_names_no_rows(tmp_path):
    # What a check says goes to an assistant even when it may not read rows.
    path = tmp_path / "staff.csv"
    path.write_text(STAFF, encoding="utf-8")
    check = next(c for c in ingest(Store(), path, use_library=False).profile.checks if c.kind != "relation")
    assert check.ok and check.detail == "3 groups of rows below come to it"
