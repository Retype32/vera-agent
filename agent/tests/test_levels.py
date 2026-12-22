"""Totals on several levels: the same people counted whole, by sex and by age, never added together."""

from __future__ import annotations

import pytest

from vera import synth
from vera.agent import Agent
from vera.levels import cross_totals
from vera.planner.base import Proposal
from vera.planner.scripted import ScriptedPlanner
from vera.report import ingest
from vera.store import Store
from vera.totals import inner_totals

#: Age bands inside age bands, for everyone and then again for each sex. Rounded, so some sums miss by one.
AGES = """Age and group,Lessons,Races,Relays
"Total, every swimmer",3104,1210,42
4 to 17 years,502,611,19
4 to 9 years,101,340,12
10 to 17 years,401,271,7
18 to 44 years,2105,391,14
45 years or older,497,208,9
"Boys and men from 4 years",1720,489,17
4 to 17 years,262,287,8
4 to 9 years,55,161,5
10 to 17 years,206,127,4
18 to 44 years,1171,112,5
45 years or older,287,90,4
"Girls and women from 4 years",1384,721,25
4 to 17 years,240,324,11
4 to 9 years,46,179,7
10 to 17 years,195,144,3
18 to 44 years,934,279,9
45 years or older,210,118,5
"""


@pytest.fixture
def read(tmp_path):
    def run(text):
        path = tmp_path / "t.csv"
        path.write_text(text, encoding="utf-8")
        store = Store()
        return store, ingest(store, path, use_library=False)
    return run


@pytest.fixture
def ask(read):
    def run(text, question, **step):
        store, report = read(text)
        plan = {"steps": [{"id": "a", **step}]}
        return Agent(store, ScriptedPlanner([Proposal("plan", plan=plan, message="")]), max_repairs=0).ask(
            report, question)
    return run


def _of(fn, column, name="n"):
    return [{"fn": fn, "col": column, "as": name}]


def test_a_small_figure_off_by_rounding_does_not_hide_a_total(read):
    found = {t.row: t.parts for t in inner_totals(*read(AGES))}
    assert found == {3: [4, 5], 8: [9, 12, 13], 9: [10, 11], 14: [15, 18, 19], 15: [16, 17]}


def test_a_part_that_is_nothing_in_one_column_does_not_hide_a_total(read):
    text = "Age,Lessons,Races,Relays\nUnder 18,502,611,12\n4 to 9,101,340,12\n10 to 17,401,271,0\n"
    assert [(t.row, t.parts) for t in inner_totals(*read(text))] == [(2, [3, 4])]


def test_a_group_repeated_for_each_sex_is_read_once(ask):
    band = [{"col": "age_and_group", "op": "eq", "value": "18 to 44 years"}]
    answer = ask(AGES, "Total swimmers taking lessons aged 18 to 44 years?", filter=band,
                 measures=_of("sum", "lessons"))
    assert answer.rows == [[2105]]
    assert any("Read from: Total, every swimmer (row 2)" in note for note in answer.notes)


def test_all_age_bands_together_count_nobody_twice(ask):
    answer = ask(AGES, "Total swimmers in races across all age bands?", measures=_of("sum", "races"))
    assert answer.rows == [[340 + 271 + 391 + 208]]


def test_a_ranking_of_age_bands_gives_the_figure_of_the_whole(ask):
    answer = ask(AGES, "Which age band has most swimmers taking lessons?", group_by=["age_and_group"],
                 measures=_of("sum", "lessons"), order_by=[{"by": "n", "dir": "desc"}], limit=1)
    assert answer.rows == [["18 to 44 years", 2105]]


def test_one_sex_alone_is_left_as_it_is(ask):
    rows = [{"col": "_row", "op": "ge", "value": 14}, {"col": "age_and_group", "op": "eq", "value": "18 to 44 years"}]
    assert ask(AGES, "Total women aged 18 to 44 years?", filter=rows, measures=_of("sum", "lessons")).rows == [[934]]


def test_the_same_names_in_unrelated_blocks_are_not_taken_for_a_whole(ask):
    text = ("Shift,Item,Boxes,Hours\nEarly,Pears,410,33\nEarly,Plums,265,47\nEarly,Figs,184,29\n"
            "Late,Pears,230,21\nLate,Plums,340,52\nLate,Figs,121,38\nNight,Pears,150,64\nNight,Plums,95,22\n"
            "Night,Figs,77,31\n")
    pears = [{"col": "item", "op": "eq", "value": "Pears"}]
    assert ask(text, "Total boxes of Pears?", filter=pears, measures=_of("sum", "boxes")).rows == [[790]]


def test_no_level_is_seen_in_ordinary_reports(tmp_path):
    store = Store()
    for family in synth.FAMILIES:
        for seed in range(3):
            path = synth.write(synth.make(family, seed), "plain", tmp_path, f"{family}{seed}").path
            assert cross_totals(store, ingest(store, path, use_library=False)) == {}
