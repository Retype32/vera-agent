"""One list printed in halves next to each other: read, checked and asked as one list."""

from __future__ import annotations

import pytest

from vera import synth
from vera.evals import grade_reading
from vera.planner.baseline import BaselinePlanner
from vera.report import ingest
from vera.session import Session
from vera.store import Store

BOLTS = "Bolt,Price,,Bolt,Price\nKarn,4,,Ulm,7\nLode,5,,Vint,8\nMast,6,,Wold,9\nTotal,15,,Total,{}\n"


@pytest.mark.parametrize("family", list(synth.FAMILIES))
def test_a_list_in_halves_is_read_as_one(tmp_path, family):
    written = synth.write(synth.make(family, 3, n=45), "in_parts", tmp_path, "r")
    store = Store()
    grades = grade_reading(store, ingest(store, written.path, use_library=False), written)
    assert all(grades.values()), grades


def load(tmp_path, second_total):
    path = tmp_path / "bolts.csv"
    path.write_text(BOLTS.format(second_total), encoding="utf-8")
    session = Session(BaselinePlanner())
    return session, session.load(path, use_library=False)


def test_questions_are_answered_over_both_halves(tmp_path):
    session, report = load(tmp_path, 24)
    assert session.ask(report.id, "total price").rows == [[39]]
    assert session.ask(report.id, "Which bolt has the highest price?").rows[0][0] == "Wold"


def test_each_half_is_checked_against_its_own_total(tmp_path):
    _, report = load(tmp_path, 25)
    totals = [c for c in report.profile.checks if c.kind == "grand_total"]
    assert [c.ok for c in totals] == [True, False]
