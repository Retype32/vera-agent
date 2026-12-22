"""Bounded multi-step investigation loop tests."""

from __future__ import annotations

import json

from tests.conftest import write_csv
from tests.test_llm import PLAN, Canned
from vera import cli, synth
from vera.demo import load_demo
from vera.investigate import InvestigationStep, _leader, investigate
from vera.planner.baseline import BaselinePlanner
from vera.planner.llm import LLMPlanner
from vera.report import ingest
from vera.store import Store


def test_deterministic_investigation_builds_auditable_case_file(tmp_path):
    written = synth.write(synth.make("deposits", 7), "grouped", tmp_path, "deposits")
    store = Store()
    report = ingest(store, written.path, use_library=False)

    case = investigate(store, report, "Investigate what drives total diff", BaselinePlanner(), max_steps=4)
    assert case.status == "completed"
    assert case.budget_max == 4
    assert 3 <= case.budget_used <= 4
    assert all(s.status == "answered" for s in case.steps)
    assert all(s.trace and s.trace[0]["sql"].startswith("WITH") for s in case.steps)
    assert case.source_rows, "final evidence step should collect traceable file _row numbers"
    assert "Investigation summary" in case.conclusion
    assert "SQL (" in case.render_text(show_work=True)

    # Budget cap is strictly respected (e.g. max_steps=2).
    short_case = investigate(store, report, "Investigate diff", BaselinePlanner(), max_steps=2)
    assert short_case.budget_used == 2 and short_case.budget_max == 2


def test_llm_driven_investigation_and_figure_drift_fallback(session, shop):
    step1_plan = json.dumps({
        "action": "plan",
        "plan": {"steps": [{"id": "s1", "measures": [{"fn": "sum", "col": "sales", "as": "total_sales"}]}]},
    })
    step2_plan = json.dumps(PLAN)
    # Chat orchestrator: step 1 question -> step 2 question -> conclude with verified figures.
    good_chat = Canned(
        json.dumps({"action": "next_step", "hypothesis": "Measure total sales", "question": "total sales?"}),
        json.dumps({"action": "next_step", "hypothesis": "Rank stores", "question": "best store?"}),
        json.dumps({
            "action": "conclude",
            "conclusion": "Total sales came to 910.75, led by North at 430.50.",
        }),
    )
    planner = LLMPlanner(Canned(step1_plan, step2_plan))
    case = investigate(session.store, shop, "What drives total sales?", planner, max_steps=4, wording_chat=good_chat)
    assert case.status == "completed"
    assert case.budget_used == 2
    assert "910.75" in case.conclusion and "430.50" in case.conclusion

    # Now simulate a drifted figure in the model conclusion -> fallback to code synthesis.
    bad_chat = Canned(
        json.dumps({"action": "next_step", "hypothesis": "Measure total sales", "question": "total sales?"}),
        json.dumps({"action": "conclude", "conclusion": "Total sales were 999.99."}),
    )
    safe = investigate(
        session.store, shop, "What drives total sales?",
        LLMPlanner(Canned(step1_plan)), max_steps=3, wording_chat=bad_chat,
    )
    assert "999.99" not in safe.conclusion
    assert "910.75" in safe.conclusion


def test_cli_investigate_json(tmp_path, capsys):
    path = write_csv(tmp_path, "store,day,sales\nNorth,2026-06-01,100\nSouth,2026-06-02,250\n", "tiny.csv")
    code = cli.main(["investigate", str(path), "What drives sales?", "--max-steps", "3", "--planner", "baseline",
                     "--json"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "completed"
    assert payload["budget_used"] <= 3 and len(payload["steps"]) >= 2


def test_the_summary_gives_the_amount_that_was_asked_about(session):
    """Refunds were once summed up with the figure of the last column, Net, under a row number."""
    case = investigate(session.store, load_demo(session), "Investigate what drives refunds", BaselinePlanner())
    assert "Birch leads with total refunds 130.00." in case.conclusion
    assert "the highest is file row 7, with Refunds 50.00." in case.conclusion
    assert "1400" not in case.conclusion and "1,400" not in case.conclusion
    assert "names no amount" not in case.conclusion


def test_a_question_that_names_no_amount_is_told_what_was_looked_at(session):
    case = investigate(session.store, load_demo(session), "What is the weather?", BaselinePlanner())
    assert case.conclusion.startswith("Your question names no amount in this report, so I looked at Sales.")


def test_a_result_in_no_order_is_not_led_by_its_first_line():
    step = InvestigationStep(1, "h", "q", "answered", "", plan={"steps": [{"id": "a"}]},
                             columns=[{"name": "store", "type": "text", "role": "dimension"},
                                      {"name": "total", "type": "decimal", "role": "measure"}],
                             rows=[["Alder", "3920"], ["Birch", "4420"]])
    assert _leader(step) == "Birch leads with total 4,420.00."
