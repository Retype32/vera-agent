"""One table printed in blocks under each other: every block read, and each row known by its block."""

from __future__ import annotations

import pytest

from vera import synth
from vera.evals import grade_answer, grade_reading
from vera.planner.base import Proposal
from vera.planner.baseline import BaselinePlanner
from vera.planner.scripted import ScriptedPlanner
from vera.report import ingest
from vera.session import Session
from vera.store import Store


@pytest.mark.parametrize("family", list(synth.FAMILIES))
@pytest.mark.parametrize("variant", ["panels", "reprinted"])
def test_blocks_are_read_as_one_table(tmp_path, family, variant):
    written = synth.write(synth.make(family, 3, n=45), variant, tmp_path, "r")
    store = Store()
    grades = grade_reading(store, ingest(store, written.path, use_library=False), written)
    assert all(grades.values()), grades


@pytest.mark.parametrize("variant", ["panels", "reprinted"])
def test_questions_reach_every_block(tmp_path, variant):
    written = synth.write(synth.make("sales", 5, n=45), variant, tmp_path, "r")
    session = Session(BaselinePlanner())
    report = session.load(written.path, use_library=False)
    grades = [grade_answer(q, session.ask(report.id, q.text)) for q in written.truth.questions]
    assert grades == ["right"] * len(grades)


def test_a_block_total_printed_first_is_not_added_to_its_parts(tmp_path):
    path = tmp_path / "crafts.csv"
    path.write_text('Craft,Looms,Kilns\nHarbour side,,\n"Total, all crafts",440,350\nWeavers,410,70\nPotters,30,280\n'
                    ',,\nHill side,,\n"Total, all crafts",210,110\nWeavers,160,20\nPotters,50,90\n', encoding="utf-8")
    session = Session(BaselinePlanner())
    report = session.load(path, use_library=False)
    assert report.rows == 6
    assert session.ask(report.id, "total looms by section").rows == [["Harbour side", 440], ["Hill side", 210]]


WHOLE_FIRST = ("Craft,Looms,Kilns\nTOTAL,,\nWeavers,570,90\nPotters,80,370\n,,\nHarbour side,,\nWeavers,410,70\n"
               "Potters,30,280\n,,\nHill side,,\nWeavers,160,20\nPotters,50,90\n")


@pytest.fixture
def whole_first(tmp_path):
    path = tmp_path / "whole.csv"
    path.write_text(WHOLE_FIRST, encoding="utf-8")
    session = Session(BaselinePlanner())
    report = session.load(path, use_library=False)
    return lambda question: session.ask(report.id, question)


def test_a_question_that_names_no_block_is_read_from_the_whole(whole_first):
    answer = whole_first("sum of looms")
    assert answer.rows == [[650]] and "TOTAL" in " ".join(answer.notes)
    answer = whole_first("which craft has the highest looms")
    assert answer.rows[0][:2] == ["Weavers", 570] and 'called "TOTAL"' in " ".join(answer.notes)


def test_a_question_that_names_a_block_keeps_to_it(whole_first):
    assert whole_first("total looms for Hill side").rows == [[210]]
    assert len(whole_first("total looms by section").rows) == 3
    # Ranked against its own parts, the whole would always win.
    assert whole_first("which section has the highest looms").rows[0][:2] == ["Harbour side", 440]


def test_the_whole_and_one_of_its_blocks_are_not_added(tmp_path):
    path = tmp_path / "whole.csv"
    path.write_text(WHOLE_FIRST, encoding="utf-8")
    both = {"steps": [{"id": "answer", "filter": [{"col": "section", "op": "in", "value": ["TOTAL", "Hill side"]}],
                       "measures": [{"fn": "sum", "col": "looms", "as": "looms"}]}]}
    session = Session(ScriptedPlanner([Proposal("plan", plan=both)] * 4))
    report = session.load(path, use_library=False)
    assert session.ask(report.id, "looms in total and on Hill side").rows != [[860]]
