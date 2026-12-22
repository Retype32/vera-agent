"""The scoring of real published tables, on made-up files laid out like the dataset."""

from __future__ import annotations

import json

import pytest
from openpyxl import Workbook

from vera.agent import Answer
from vera.evals import hitbench
from vera.planner.baseline import BaselinePlanner


def answered(*rows, truncated=False):
    return Answer("answered", "text", "q", "rules", rows=[list(r) for r in rows], truncated=truncated)


@pytest.mark.parametrize("gold,rows,grade", [
    ("3.91", [["3.9125"]], "right"),          # rounded as asked
    ("3.91", [["3.92"]], "wrong"),
    ("62,170", [[62170]], "right"),           # a thousands comma is not a separator
    ("1955, 62,170", [[1955, "62170"]], "right"),
    ("0.10%", [["0.001"]], "right"),          # a share given as a fraction
    ("0.10", [["0.001"]], "wrong"),           # no percent sign, no such leniency
    ("Men", [["men"]], "right"),
    ("Men", [["Women"], ["Men"]], "wrong"),   # the answer is in there, among others
    ("Men, Women", [["Women"], ["Men"]], "right"),
    ("Men, Women", [["Women"]], "wrong"),
])
def test_an_answer_is_right_when_it_holds_what_was_asked_and_no_more(gold, rows, grade):
    assert hitbench.grade(gold, answered(*rows)) == grade


def test_a_cut_answer_is_not_right_and_a_refusal_is_not_wrong():
    assert hitbench.grade("5", answered([5], truncated=True)) == "wrong"
    assert hitbench.grade("5", Answer("cannot_answer", "no", "q", "rules")) == "declined"


def test_the_range_narrows_with_more_questions():
    assert hitbench.interval(0, 0) == "—"
    assert hitbench.interval(0, 50) == "0–7%"
    assert hitbench.interval(25, 50) == "37–63%"


def _folder(tmp_path):
    book = Workbook()
    for row in (["depot", "crates"], ["North", 5], ["South", 7], ["East", 9]):
        book.active.append(row)
    (tmp_path / "tables").mkdir()
    book.save(tmp_path / "tables" / "made-up.xlsx")

    def q(i, text, kind, gold, file="made-up"):
        return {"id": i, "FileName": file, "Question": text, "SubQType": kind, "ProcessedAnswer": gold}

    (tmp_path / "QA_final.json").write_text(json.dumps({"queries": [
        q(1, "What is the total crates?", "Calculation", "21"),
        q(2, "What is the average crates?", "Calculation", "8"),
        q(3, "Will crates go up?", "Trend Forecasting", "yes"),
        q(4, "How many depots?", "Counting", "3", file="gone"),
    ]}), encoding="utf-8")
    return tmp_path


def test_every_question_asked_lands_in_one_count(tmp_path):
    folder, log = _folder(tmp_path), tmp_path / "log.jsonl"
    text = hitbench.run_hitbench(BaselinePlanner(), folder, log=log)
    grades = [json.loads(line)["grade"] for line in log.read_text(encoding="utf-8").splitlines()]
    assert grades == ["right", "wrong", "unread"]
    assert "| **all** | 3 | 1 (33.3%) | 1 (33.3%) | 0 (0.0%) | 1 (33.3%) |" in text
    assert "1 questions that ask for charts" in text


def test_the_same_seed_asks_the_same_questions(tmp_path):
    questions = [{"id": i} for i in range(100)]
    assert hitbench.sample(questions, 10, 3) == hitbench.sample(questions, 10, 3)
    assert hitbench.sample(questions, 10, 3) != hitbench.sample(questions, 10, 4)


def test_a_missing_folder_says_how_to_get_the_data(tmp_path):
    with pytest.raises(FileNotFoundError, match="fetch-realhitbench.sh"):
        hitbench.load(tmp_path)
