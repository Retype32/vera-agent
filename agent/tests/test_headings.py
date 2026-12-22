"""Reports whose heading was once read wrongly: names, rows and answers all have to be right."""

from __future__ import annotations

import pytest

from vera import synth
from vera.evals import grade_answer, grade_reading
from vera.planner.baseline import BaselinePlanner
from vera.report import ingest
from vera.session import Session
from vera.store import Store
from vera.synth import headings

from .conftest import write_csv


@pytest.mark.parametrize("family", list(synth.FAMILIES))
@pytest.mark.parametrize("variant", headings.VARIANTS)
def test_every_kind_of_report_is_read_and_answered_right(tmp_path, family, variant):
    written = synth.write(synth.make(family, 3, n=45), variant, tmp_path, "r")
    store = Store()
    grades = grade_reading(store, ingest(store, written.path, use_library=False), written)
    assert all(grades.values()), grades
    session = Session(BaselinePlanner())
    report = session.load(written.path, use_library=False)
    for question in written.truth.questions:
        answer = session.ask(report.id, question.text)
        # The rule planner may decline; what it must not do is answer from the wrong column.
        assert (answer.status != "answered" if question.tier == "ambiguous"
                else grade_answer(question, answer) != "wrong"), (question.text, answer.text)


def test_a_first_row_that_is_data_counts_in_the_total(tmp_path):
    path = write_csv(tmp_path, "Ropes sold,46\nNets sold,39\nSails sold,52\nOars sold,63\n")
    session = Session(BaselinePlanner())
    report = session.load(path, use_library=False)
    assert report.rows == 4
    assert any("no heading" in w for w in report.profile.warnings)
    assert session.ask(report.id, "total column b").rows == [[200]]
