"""The names in a question are looked up in the report before a model plans."""

from __future__ import annotations

import json

import pytest

from vera import links
from vera.agent import Agent
from vera.planner.llm import LLMPlanner, card

BRANCHES = [f"Branch {n:02}" for n in range(60)] + ["Quay Street Annex"]


@pytest.fixture
def many(session, tmp_path):
    path = tmp_path / "many.csv"
    lines = [f'{b},{"Staff canteen" if i % 2 else "Yard, gate and fence"},{i + 1}' for i, b in enumerate(BRANCHES)]
    lines = [line.replace("Yard, gate and fence", '"Yard, gate and fence"') for line in lines]
    heading = "Number of visitors counted at the front door during the autumn half term"
    path.write_text(f"Branch,Place,{heading}\n" + "\n".join(lines) + "\n", encoding="utf-8")
    return session.load(path)


@pytest.mark.parametrize(("question", "column", "value"), [
    ("How many visitors at Quay Street Annex?", "branch", "Quay Street Annex"),
    ("how many visitors at quay street annex?", "branch", "Quay Street Annex"),
    ("What is the total for “Quay Street”?", "branch", "Quay Street Annex"),
    ("Total for yard, gate and fence?", "place", "Yard, gate and fence"),
])
def test_a_name_is_found_wherever_it_stands(session, many, question, column, value):
    found = links.find(question, many, session.store)
    assert (found[0].column, found[0].value) == (column, value)


def test_a_name_that_is_not_there_is_not_found(session, many):
    found = links.find("How many visitors at Harbour House?", many, session.store)
    assert found == [] and links.missing("How many visitors at Harbour House?", found)


def test_a_heading_cut_short_is_shown_whole(many):
    assert "during the autumn half term" in card(many)


class Replies:
    def __init__(self, *replies):
        self.replies, self.seen = [json.dumps(r) for r in replies], []

    def chat(self, messages, schema=None):
        self.seen.append(messages)
        return self.replies.pop(0)


def test_the_model_is_told_and_asked_once_more_before_it_gives_up(session, many):
    figure = many.profile.columns[-1].name
    plan = {"steps": [{"id": "a", "filter": [{"col": "branch", "op": "eq", "value": "Quay Street Annex"}],
                       "measures": [{"fn": "sum", "col": figure, "as": "n"}]}]}
    chat = Replies({"action": "cannot_answer", "message": "No such branch."}, {"action": "plan", "plan": plan})
    answer = Agent(session.store, LLMPlanner(chat)).ask(many, "What was the figure for Quay Street Annex?")
    assert answer.rows == [["61"]] or answer.rows == [[61]]
    assert '"Quay Street Annex" is a value of column branch' in chat.seen[0][-1]["content"]
    assert "No such branch." in chat.seen[1][-2]["content"], "it sees what it said before"


def test_a_name_the_report_lacks_is_not_pressed(session, many):
    chat = Replies({"action": "cannot_answer", "message": "No such branch."})
    answer = Agent(session.store, LLMPlanner(chat)).ask(many, "Figure for Quay Street Annex and Harbour House?")
    assert answer.status == "cannot_answer" and len(chat.seen) == 1
