"""Totals on several levels: the same people counted whole, by sex and by age, never added together."""

from __future__ import annotations

import pytest

from vera import synth
from vera.agent import Agent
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
