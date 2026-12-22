"""One working session: a store, the reports loaded into it, and the planner in use."""

from __future__ import annotations

import os
import re
import time
import uuid
from pathlib import Path

from vera import log as conversation_log
from vera.agent import Agent, Answer
from vera.links import Link
from vera.llm.ollama import ModelError, Ollama
from vera.planner.base import Planner, Proposal, Turn
from vera.planner.baseline import BaselinePlanner
from vera.planner.llm import LLMPlanner
from vera.report import Report, ingest, ingest_all
from vera.store import Store

#: Questions that refer back to an earlier turn belong to the conversational model, not stateless rules.
_FOLLOWUP = re.compile(
    r"^\s*(?:and|also|now|what about|how about|only|except|instead|why|explain|elaborate|tell me more|"
    r"go on|continue|thanks|thank you)\b|\b(?:it|its|that|those|them|previous|more detail)\b",
    re.IGNORECASE,
)


class FallbackPlanner:
    """Try the deterministic rules first; call the local model for conversation, follow-ups, or when rules decline.

    Keeps answered questions at 0% wrong and ~10 ms while still letting a local model
    handle conversation, follow-up context, and reworded questions outside the rule vocabulary.
    """

    def __init__(self, primary: Planner, fallback: Planner, name: str | None = None) -> None:
        self.primary = primary
        self.fallback = fallback
        self.name = name or f"auto:{fallback.name}"
        self.chat = getattr(fallback, "chat", None)
        self._active: Planner = primary

    #: Only the model is told where names stand; the rules look for themselves.
    takes_links = True

    def propose(self, question: str, report: Report, history: list[Turn] | None = None,
                feedback: list[dict[str, str]] | None = None, links: list[Link] | None = None) -> Proposal:
        def ask(planner: Planner, turns: list[Turn] | None, problems: list[dict[str, str]] | None) -> Proposal:
            if links and getattr(planner, "takes_links", False):
                return planner.propose(question, report, turns, problems, links)
            return planner.propose(question, report, turns, problems)

        if feedback is not None:
            return ask(self._active, history, feedback)
        if history and _FOLLOWUP.search(question):
            self._active = self.fallback
            return ask(self.fallback, history, None)
        proposal = ask(self.primary, history, None)
        if proposal.action != "cannot_answer":
            self._active = self.primary
            return proposal
        self._active = self.fallback
        return ask(self.fallback, history, None)


def choose_planner(kind: str | None = None, model: str | None = None) -> Planner:
    """`llm` (local model only), `baseline` (rules only), or `auto` (rules first, model fallback)."""
    kind = (kind or os.environ.get("VERA_PLANNER", "auto")).lower()
    if kind == "baseline":
        return BaselinePlanner()
    try:
        llm = Ollama(model=model)
    except ModelError:
        if kind == "llm":
            raise
        return BaselinePlanner()
    if kind == "llm":
        return LLMPlanner(llm, name=f"llm:{llm.model}")
    if llm.available():
        return FallbackPlanner(BaselinePlanner(), LLMPlanner(llm, name=f"llm:{llm.model}"), name=f"auto:{llm.model}")
    return BaselinePlanner()


class Session:
    def __init__(self, planner: Planner | None = None, store: Store | None = None) -> None:
        self.store = store or Store()
        self.planner = planner or choose_planner()
        self.agent = Agent(self.store, self.planner, wording_chat=getattr(self.planner, "chat", None))
        self.reports: dict[str, Report] = {}
        self.history: dict[str, list[Turn]] = {}
        self.session_id: str = uuid.uuid4().hex[:10]
        self._turns: dict[str, int] = {}

    def load(self, path: Path, sheet: str | None = None, use_library: bool = True,
             table: int | None = None) -> Report:
        return self._keep(ingest(self.store, path, sheet, use_library, number=table))

    def load_all(self, path: Path, sheet: str | None = None, use_library: bool = True) -> list[Report]:
        """Every table on the sheet, each as a report of its own."""
        return [self._keep(report) for report in ingest_all(self.store, path, sheet, use_library)]

    def _keep(self, report: Report) -> Report:
        self.reports[report.id] = report
        self.history.setdefault(report.id, [])
        return report

    def ask(self, report_id: str, question: str) -> Answer:
        report = self.reports[report_id]
        history = self.history[report_id]
        prior = len(history)
        started = time.perf_counter()
        answer = self.agent.ask(report, question, history)
        elapsed = time.perf_counter() - started
        if answer.status in ("answered", "chat"):
            history.append(Turn(question, answer.plan, answer.text))
            del history[:-8]
        turn = self._turns.get(report_id, 0) + 1
        self._turns[report_id] = turn
        conversation_log.record_turn(
            report,
            answer,
            session_id=self.session_id,
            turn=turn,
            seconds=elapsed,
            source="session",
            history_turns=prior,
        )
        return answer
