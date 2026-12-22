"""A true figure beside the wrong name is a wrong answer: the check on written text must catch it."""

from __future__ import annotations

import pytest

from vera import insights, synth
from vera.answer import misplaced_figures
from vera.engine import StepResult
from vera.report import ingest
from vera.store import Store

ROWS = StepResult("a", "summary", [{"name": "depot", "type": "text"}, {"name": "crates", "type": "int"},
                                   {"name": "share", "type": "decimal"}],
                  [["North", 1200, "60"], ["South", 500, "25"], ["A. Varn", 300, "15"]], False, "", [])
TOTAL = StepResult("t", "summary", [{"name": "rows", "type": "int"}, {"name": "first", "type": "date"},
                                    {"name": "crates", "type": "int"}], [[9, "2026-01-02", 2000]], False, "", [])


@pytest.mark.parametrize("text", [
    "North shipped 1,200 crates and South 500.",
    "North leads with 1,200 (60% of 2,000), ahead of South with 500.",
    "Of the 2,000 crates, 1,200 came from North and 500 from South.",
    "- **North**: 1.2k\n- **South**: 500",
    "A. Varn sent 300. South sent 500.",
    "North shipped 1,200 of 2,000 crates since 2026-01-02.",
    "In all 2,000 crates were shipped.",
    "North shipped 1,200 crates over 7 days.",      # not a figure of any row: the other check's business
])
def test_figures_beside_their_own_name_pass(text):
    assert misplaced_figures(text, [ROWS, TOTAL]) == []


@pytest.mark.parametrize("text", [
    "North shipped 500 crates and South 1,200.",
    "500 came from North.",
    "South leads with 60%.",
    "A. Varn sent 500.",
    "- **North**: 500\n- **South**: 1.2k",
])
def test_figures_beside_another_name_do_not(text):
    assert misplaced_figures(text, [ROWS, TOTAL])


def test_two_hundred_swapped_sentences_are_all_caught(tmp_path):
    """Every shape of sentence, over the breakdowns of every kind of made-up report, right and then swapped."""
    shapes = ["{a} comes first with {x}, then {b} with {y}.", "{x} came from {a} and {y} from {b}.",
              "- {a}: {x}\n- {b}: {y}", "At {x}, {a} is ahead of {b}, which has {y}."]
    store, right, caught, tried = Store(), 0, 0, 0
    for family in synth.FAMILIES:
        for seed in range(4):
            written = synth.write(synth.make(family, seed), "plain", tmp_path, f"{family}{seed}")
            report = ingest(store, written.path, use_library=False)
            for fact in insights.build(store, report).facts:
                if fact.kind != "breakdown" or len(fact.rows) < 2:
                    continue
                result = StepResult("f", "summary", fact.columns, fact.rows, False, "", [])
                (a, x, *_), (b, y, *_) = fact.rows[0], fact.rows[-1]
                if x == y:
                    continue
                for shape in shapes:
                    tried += 1
                    right += misplaced_figures(shape.format(a=a, b=b, x=x, y=y), [result]) == []
                    caught += misplaced_figures(shape.format(a=a, b=b, x=y, y=x), [result]) != []
    assert tried >= 200
    assert (right, caught) == (tried, tried)


def test_a_model_that_swaps_two_figures_is_sent_back_and_then_overruled(tmp_path):
    from vera.agent import Agent
    from vera.planner.baseline import BaselinePlanner

    path = tmp_path / "sent.csv"
    path.write_text("depot,crates\n" + "North,300\nSouth,125\n" * 4, encoding="utf-8")
    store = Store()
    report = ingest(store, path, use_library=False)

    class Swapping:
        asked: list[str] = []

        def chat(self, messages, schema=None):
            self.asked.append(messages[-1]["content"])
            return "North sent 500 crates and South 1,200."

    answer = Agent(store, BaselinePlanner(), wording_chat=Swapping()).ask(report, "Give me an overview by depot")
    assert "belong to another name" in Swapping.asked[1]
    assert "North sent 500" not in answer.text and "North leads with 1,200" in answer.text
