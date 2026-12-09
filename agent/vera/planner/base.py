"""What every planner gives back, whatever is inside it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from vera.report import Report


@dataclass
class Proposal:
    #: "plan", "chat" (conversation with no computed figures), "cannot_answer", or "clarify".
    action: str
    plan: dict[str, Any] | None = None
    #: For "chat", "cannot_answer" and "clarify": what to say or ask the person.
    message: str = ""
    #: What the model wrote, for the trace.
    raw: str | None = None
    #: Token counts and durations from the model call that produced this proposal, if any.
    stats: dict[str, Any] | None = None


@dataclass
class Turn:
    """One earlier exchange in the conversation: the message, and the plan or reply."""

    question: str
    plan: dict[str, Any] | None = None
    reply: str | None = None


class Planner(Protocol):
    name: str

    def propose(self, question: str, report: Report, history: list[Turn] | None = None,
                feedback: list[dict[str, str]] | None = None) -> Proposal:
        """Propose a plan for `question`. `feedback` holds the checker's errors on the last try."""
        ...
