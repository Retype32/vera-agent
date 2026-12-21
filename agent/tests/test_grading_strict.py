"""Adversarial grading cases: a gold value found somewhere is not necessarily an answer."""

from __future__ import annotations

import json
from decimal import Decimal

import pytest

from vera import cli, synth
from vera.agent import Answer, Attempt
from vera.evals import grade_answer, run_eval
from vera.evals.grading import GRADER_VERSION, grade_cells
from vera.evals.public import PublicQuestion, grade_public, run_public_eval
from vera.planner.baseline import BaselinePlanner


@pytest.mark.parametrize(("kind", "gold", "rows"), [
    ("scalar", 10, [[10, 999]]),
    ("scalar", [10, 10], [[10, 999]]),
    ("scalar", [10, 20], [[20, 10]]),
    ("scalar", 10, [["NaN"]]),
    ("scalar", 10, [[True]]),
    ("key", "North", [["North", 10], ["South", 99]]),
    ("key", "North", [["South", "North", 99]]),
    ("table", {"A": 10, "B": 20}, [["A", "B", 10, 20], ["C", 99]]),
    ("table", {"A": 10, "B": 20}, [["A", 20], ["B", 10]]),
    ("ranking", [["A", 10], ["B", 20]], [["A", 10, 99], ["B", 20]]),
    ("wtq", ["A", "B"], [["A"], ["B"], ["C"]]),
    ("wtq", ["A", "A"], [["A"], ["B"]]),
    ("wtq", ["A"], [["A"], []]),
])
def test_false_positives_are_rejected(kind, gold, rows):
    answer = Answer("answered", "", "q", "test", rows=rows)
    assert grade_cells(kind, gold, answer) == "wrong"
    assert grade_public(PublicQuestion("x", "q", "direct", kind, gold), answer) == "wrong"
    if kind != "wtq":
        assert grade_answer(synth.Question("q", "direct", kind, gold), answer) == "wrong"


def test_provenance_and_exact_normalized_cells():
    answer = Answer("answered", "", "q", "test", rows=[[2, "10.00"]],
                    columns=[{"name": "_row"}, {"name": "total"}])
    assert grade_cells("scalar", Decimal("10"), answer) == "right"
    answer.truncated = True
    assert grade_cells("scalar", 10, answer) == "wrong"
    answer.truncated = False
    answer.columns[0]["name"] = "other"
    assert grade_cells("scalar", 10, answer) == "wrong"
    answer = Answer("answered", "", "q", "test", rows=[["1,000.00"], [" NORTH "]])
    assert grade_cells("wtq", ["north", "1000"], answer) == "right"


def test_invalid_or_clarification_is_not_a_correct_abstention():
    invalid = Answer("cannot_answer", "no", "q", "test", attempts=[Attempt("invalid", None, "no")])
    assert grade_cells("none", None, invalid) == "declined"
    assert grade_cells("none", None, Answer("clarify", "?", "q", "test")) == "declined"
    assert grade_cells("none", None, Answer("cannot_answer", "", "q", "test")) == "right"


def test_public_read_failure_counts_every_scheduled_question(monkeypatch, tmp_path):
    def fail(*args, **kwargs):
        raise ValueError("unreadable synthetic fixture")

    monkeypatch.setattr("vera.evals.public.ingest", fail)
    path = tmp_path / "public.jsonl"
    report = run_public_eval(BaselinePlanner(), limit=7, log=path)
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    assert len(rows) == 7
    assert all(r["detail"] == "read_error" and r["grade"] == "declined" and r["grader"] == GRADER_VERSION
               for r in rows)
    assert "| **all** | 7 | 0.0% | 0.0% | 100.0% |" in report
    assert "| read_error | 7 | 100.0% |" in report


def test_synthetic_read_failure_counts_every_question(monkeypatch, tmp_path):
    def fail(*args, **kwargs):
        raise ValueError("unreadable synthetic fixture")

    monkeypatch.setattr("vera.evals.ingest", fail)
    path = tmp_path / "synthetic.jsonl"
    report = run_eval(BaselinePlanner(), per_family=1, families=["deposits"], log=path)
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    assert len(rows) == len(synth.make("deposits", 7).questions)
    assert all(r["detail"] == "read_error" and r["grade"] == "declined" for r in rows)
    assert f"| read_error | {len(rows)} | 100.0% |" in report


@pytest.mark.parametrize("command", ["eval", "eval-public"])
def test_auto_eval_never_silently_benchmarks_baseline(monkeypatch, capsys, command):
    monkeypatch.setattr("vera.cli.choose_planner", lambda *args, **kwargs: BaselinePlanner())
    assert cli.main([command, "--planner", "auto"]) == 2
    assert "exact local Ollama model is not available" in capsys.readouterr().err


def test_extreme_checks_the_requested_metric_not_an_unrelated_column():
    gold = {"column": "Sales", "value": Decimal("300")}
    cols = [{"name": "_row"}, {"name": "sales"}, {"name": "refunds"}]
    assert grade_cells("extreme", gold, Answer("answered", "", "q", "test",
                       columns=cols, rows=[[5, 300, 25]])) == "right"
    assert grade_cells("extreme", gold, Answer("answered", "", "q", "test",
                       columns=cols, rows=[[5, 25, 300]])) == "wrong"
    assert grade_cells("extreme", gold, Answer("answered", "", "q", "test", rows=[[300]])) == "right"


def test_compare_warns_for_mismatched_corpora_and_grader_versions(tmp_path):
    from vera.evals.compare import compare_logs, summarize_log

    base = {"question": "one?", "planner": "baseline", "arm": "plan", "grade": "right", "seconds": 0.1}
    a = tmp_path / "legacy.jsonl"
    b = tmp_path / "current.jsonl"
    a.write_text(json.dumps(base), encoding="utf-8")
    b.write_text(json.dumps(base | {"question": "two?", "grader": GRADER_VERSION,
                                    "detail": "read_error", "grade": "declined", "seconds": None}),
                 encoding="utf-8")
    assert summarize_log(b)["read_errors"] == 1
    assert summarize_log(a)["p95_s"] == 0.1
    comparison = compare_logs([a, b])
    assert "different scorer versions" in comparison
    assert "different question sets" in comparison
