"""The column for the whole season does not answer a question about any single week."""

from __future__ import annotations

import pytest

from vera.planner.base import Proposal
from vera.planner.scripted import ScriptedPlanner
from vera.session import Session

SHEET = "Player,Points,,Week 1,,Week 2,\n,,,rank,points,rank,points\nKarn,71,,1,40,2,31\nLode,79,,2,35,1,44\n"


def ask(tmp_path, question, column):
    path = tmp_path / "league.csv"
    path.write_text(SHEET, encoding="utf-8")
    plan = {"steps": [{"id": "s", "filter": [{"col": column, "op": "gt", "value": 42}],
                       "measures": [{"fn": "count", "as": "players"}]}], "answer": "s"}
    session = Session(ScriptedPlanner([Proposal("plan", plan=plan)] * 4))
    report = session.load(path, use_library=False)
    return session.ask(report.id, question)


def test_the_overall_column_is_not_taken_for_a_single_week(tmp_path):
    answer = ask(tmp_path, "How many players had over 42 points in any single week?", "points")
    assert answer.status == "clarify"
    assert "Week 1 points" in answer.text and "Week 2 points" in answer.text


@pytest.mark.parametrize("question, column", [
    ("How many players had over 42 points?", "points"),
    ("How many players had over 42 week 2 points?", "week_2_points"),
])
def test_other_questions_are_answered(tmp_path, question, column):
    assert ask(tmp_path, question, column).status == "answered"
