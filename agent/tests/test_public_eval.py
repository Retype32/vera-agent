"""Public held-out table QA evaluation and WikiTableQuestions loader tests."""

from __future__ import annotations

import json

from tests.test_llm import Canned
from vera import cli
from vera.agent import Answer
from vera.evals.public import PublicQuestion, grade_public, load_bundled, load_wtq, run_public_eval
from vera.planner.baseline import BaselinePlanner
from vera.planner.llm import LLMPlanner


def test_bundled_public_suite_loads_and_baseline_never_gives_wrong_answers():
    tables = load_bundled()
    assert len(tables) == 10
    assert sum(len(t.questions) for t in tables) == 100

    report = run_public_eval(BaselinePlanner())
    assert "**10 / 10 (100.0%)**" in report
    assert "| wrong_plan | 0 | 0.0% |" in report
    assert "Wrong answers:" not in report


def test_wtq_tsv_loader_and_grading(tmp_path):
    csv_dir = tmp_path / "csv" / "200-csv"
    data_dir = tmp_path / "data"
    csv_dir.mkdir(parents=True)
    data_dir.mkdir(parents=True)
    (csv_dir / "1.csv").write_text(
        "Year,Country,Medals\n2020,Norway,16\n2024,Norway,18\n2024,Sweden,11\n",
        encoding="utf-8",
    )
    (data_dir / "pristine-unseen-tables.tsv").write_text(
        "id\tutterance\tcontext\ttargetValue\n"
        "nu-0\tWhat is the total medals for Norway?\tcsv/200-csv/1.csv\t34\n"
        "nu-1\tWhich countries are listed?\tcsv/200-csv/1.csv\tNorway|Sweden\n",
        encoding="utf-8",
    )
    tables = load_wtq(tmp_path)
    assert len(tables) == 1 and len(tables[0].questions) == 2
    assert tables[0].questions[1].gold == ["Norway", "Sweden"]

    # Pipe-separated multi-target grading & numeric tolerance
    q_multi = tables[0].questions[1]
    assert grade_public(q_multi, Answer("answered", "", "", "test", rows=[["Norway"], ["Sweden"]])) == "right"
    assert grade_public(q_multi, Answer("answered", "", "", "test", rows=[["Norway"]])) == "wrong"
    q_none = PublicQuestion("u", "who?", "unanswerable", "none", None)
    assert grade_public(q_none, Answer("cannot_answer", "", "", "test")) == "right"
    assert grade_public(q_none, Answer("answered", "", "", "test", rows=[["1"]])) == "wrong"

    # End-to-end eval-public with canned LLMPlanner on WTQ fixture
    plan_ok = json.dumps({
        "action": "plan",
        "plan": {
            "steps": [{
                "id": "a",
                "filter": [{"col": "country", "op": "eq", "value": "Norway"}],
                "measures": [{"fn": "sum", "col": "medals", "as": "total_medals"}],
            }]
        },
    })
    out_md = tmp_path / "wtq.md"
    log_jsonl = tmp_path / "wtq.jsonl"
    code = cli.main([
        "eval-public", "--wtq-dir", str(tmp_path), "--planner", "baseline",
        "--log", str(log_jsonl), "--out", str(out_md),
    ])
    assert code == 0 and out_md.exists() and log_jsonl.exists()
    llm_md = run_public_eval(LLMPlanner(Canned(plan_ok)), wtq_dir=tmp_path, limit=1)
    assert "**1 / 1 (100.0%)**" in llm_md
    assert "| **all** | 1 | 100.0% | 0.0% | 0.0% |" in llm_md
