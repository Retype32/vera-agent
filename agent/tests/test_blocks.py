"""The same rows under several groups: the question's words say which group is meant."""

from __future__ import annotations

import pytest

from tests.test_levels import AGES
from vera import synth
from vera.agent import Agent
from vera.blocks import blocks
from vera.planner.base import Proposal
from vera.planner.scripted import ScriptedPlanner
from vera.report import ingest
from vera.store import Store

#: Rates do not add up, so only the order of the rows shows what belongs to what.
RATES = """Group,Rate 2021,Rate 2022
"Total, all residents",4.1,3.9
Renting,6.3,5.8
Owning,2.2,2.4
Northern residents,5.5,5.1
Renting,7.9,7.2
Owning,3.1,2.7
Coastal residents,3.4,3.6
Renting,4.8,5.3
Owning,1.9,2.1
"""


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


def _is(column, value):
    return [{"col": column, "op": "eq", "value": value}]


def _of(fn, column):
    return [{"fn": fn, "col": column, "as": "n"}]


BAND = {"filter": _is("age_and_group", "18 to 44 years"), "measures": _of("sum", "lessons")}
RENTING = {"filter": _is("group", "Renting"), "measures": _of("sum", "rate_2022")}


@pytest.mark.parametrize(("question", "figure"), [
    ("How many women aged 18 to 44 years take lessons?", 934),
    ("How many females aged 18 to 44 years take lessons?", 934),
    ("How many Men aged 18 to 44 years take lessons?", 1171),
    ("How many people aged 18 to 44 years take lessons?", 2105),
])
def test_the_group_the_question_names_is_read(ask, question, figure):
    answer = ask(AGES, question, **BAND)
    assert answer.rows == [[figure]]
    assert answer.notes


def test_a_group_is_found_by_its_place_when_nothing_adds_up(ask):
    assert ask(RATES, "What was the 2022 rate for renting in the Coastal group?", **RENTING).rows == [["5.3"]]
    answer = ask(RATES, "What was the 2022 rate for renting?", **RENTING)
    assert answer.rows == [["5.8"]] and any("Total, all residents" in note for note in answer.notes)


def test_two_groups_named_are_not_guessed_between(ask):
    question = "What was the 2022 rate for renting, Coastal against Northern residents?"
    assert ask(RATES, question, **RENTING).status != "answered"


def test_without_a_row_for_everybody_the_group_is_asked_for(ask):
    text = RATES.replace('"Total, all residents",4.1,3.9\n', "Southern residents,4.1,3.9\n")
    assert ask(text, "What was the 2022 rate for renting?", **RENTING).status == "clarify"


def test_a_ranking_stays_in_the_named_group(ask):
    answer = ask(AGES, "Which age band of women has most swimmers in races?", group_by=["age_and_group"],
                 measures=_of("sum", "races"), order_by=[{"by": "n", "dir": "desc"}], limit=1)
    assert answer.rows == [["18 to 44 years", 279]]


def test_rows_in_any_order_are_no_blocks(tmp_path):
    store = Store()
    path = tmp_path / "t.csv"
    path.write_text("Item,Boxes,Weight\nPears,41,33\nQuinces,26,47\nPears,18,29\nPlums,23,21\nPears,34,52\n"
                    "Plums,12,38\nTotal,154,220\n", encoding="utf-8")
    assert blocks(store, ingest(store, path, use_library=False)) == []
    for family in synth.FAMILIES:
        for seed in range(3):
            path = synth.write(synth.make(family, seed), "plain", tmp_path, f"{family}{seed}").path
            assert blocks(store, ingest(store, path, use_library=False)) == []


def test_a_plan_that_adds_the_group_to_the_row_reads_the_row_within_it(ask):
    both = [{"col": "age_and_group", "op": "in", "value": ["Girls and women from 4 years", "45 years or older"]}]
    answer = ask(AGES, "Swimmers in races among women aged 45 years or older?", filter=both,
                 measures=_of("sum", "races"))
    assert answer.rows == [[118]]


def test_a_total_the_group_of_everybody_comes_to_is_no_contradiction(ask):
    text = ("Group,Homes,People\n\"Total, all residents\",810,2140\nRenting,350,890\nOwning,460,1250\n"
            "Northern residents,480,1190\nRenting,215,505\nOwning,290,731\nCoastal residents,205,633\n"
            "Renting,98,241\nOwning,133,417\n")
    answer = ask(text, "Homes for renting?", filter=_is("group", "Renting"), measures=_of("sum", "homes"))
    assert answer.rows == [[350]] and not any("do not add up" in note for note in answer.notes)


def test_months_repeated_below_each_year_are_read_in_the_year_named(ask):
    text = ("Period,Calls,Visits\n2021,910,344\nSpring,400,131\nAutumn,510,213\n2022,1045,402\nSpring,433,160\n"
            "Autumn,612,242\n2023,1190,455\nSpring,507,188\nAutumn,683,267\n")
    text = text.replace("Period", "Period of record").replace("2021,", "Year 2021,").replace("2022,", "Year 2022,") \
        .replace("2023,", "Year 2023,")
    spring = {"filter": _is("period_of_record", "Spring"), "measures": _of("sum", "calls")}
    assert ask(text, "How many calls came in the spring of 2022?", **spring).rows == [[433]]


def test_two_groups_set_against_each_other_are_not_added_or_replaced_by_everybody(ask):
    answer = ask(AGES, "Compare men and women aged 18 to 44 years taking lessons", **BAND)
    assert answer.status == "clarify" and "Boys and men from 4 years" in answer.text
    together = ask(AGES, "Men and women together, aged 18 to 44 years, taking lessons?", **BAND)
    assert together.rows == [[2105]]
