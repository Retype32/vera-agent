"""A planner that plays back prepared proposals. For tests and for replaying traces."""

from __future__ import annotations

from vera.planner.base import Proposal, Turn
from vera.report import Report


class ScriptedPlanner:
    name = "scripted"

    def __init__(self, proposals: list[Proposal]) -> None:
        self.proposals = list(proposals)
        self.calls: list[dict] = []

    def propose(self, question: str, report: Report, history: list[Turn] | None = None,
                feedback: list[dict[str, str]] | None = None) -> Proposal:
        self.calls.append({"question": question, "feedback": feedback})
        if not self.proposals:
            return Proposal("cannot_answer", message="No more prepared proposals.")
        return self.proposals.pop(0)
