"""A planner that asks a local language model for the plan.

The model is told what the report's columns are and what a plan may contain, and its
reply is held to the plan's JSON Schema by the decoder, with this report's column
names as the only names allowed. It never sees the rows and never writes a figure.
What it writes is then checked by the core like any other plan; if the check fails,
the errors are handed back and it tries again.
"""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import asdict, is_dataclass
from typing import Any, Protocol

from vera import core
from vera.planner.base import Proposal, Turn
from vera.report import LIMITS, Report

SYSTEM = """You are Vera, a local assistant for tabular reports. You turn data questions into query \
plans and hold brief, helpful conversation. You never compute or invent a figure yourself: code runs \
your plan and reports the figures.

Reply with one JSON object:
  {"action": "plan", "plan": {...}}                       when the report can answer a data question
  {"action": "chat", "message": "warm, natural reply"}    for greetings, thanks, or discussion (no invented figures)
  {"action": "cannot_answer", "message": "why, briefly"}  when a data question is not in the report
  {"action": "clarify", "message": "one short question"}  when a question could mean different things

A plan is {"steps": [step, ...]}. The last step is the answer. Each step has:
  "id": a short name
  "from": the id of an earlier step to read its result; leave out to read the report
  "filter": conditions that must all hold: {"col", "op", "value"}
            op is one of eq ne lt le gt ge in between contains starts_with is_null not_null
  "group_by": columns to group by; a date can be grouped by a part of it:
              {"col": "<date column>", "part": "day|week|month|year|weekday"}
  "measures": {"fn": "sum|avg|min|max|count|count_distinct|median", "col", "as"}; optional "abs": true
              to measure sizes ignoring sign; optional "filter" to count or add only some rows
  "select": columns to list (only in a step without group_by and measures)
  "compute": {"as", "op": "add|sub|mul|div", "left", "right"}: arithmetic on the step's own result columns
  "order_by": {"by", "dir": "asc|desc"}
  "limit": the most rows to return

Rules:
- Use only the column names listed. Use values exactly as listed. Dates are "YYYY-MM-DD".
- To list rows, use a step with "filter" and no "measures". To rank groups, group, measure, order, limit.
- A share or rate is two measures and a "compute" with "div".
- Use "chat" only for conversation without figures. For a data question outside the report, reply "cannot_answer".

Example. Columns: store (text), day (date), declared (decimal), counted (decimal), diff (decimal).
Question: which three stores had the most deposits with a difference, and how much was off?
{"action": "plan", "plan": {"steps": [{"id": "by_store", "filter": [{"col": "diff", "op": "ne", "value": 0}], \
"group_by": ["store"], "measures": [{"fn": "count", "as": "deposits_off"}, \
{"fn": "sum", "col": "diff", "abs": true, "as": "amount_off"}], \
"order_by": [{"by": "deposits_off", "dir": "desc"}], "limit": 3}]}}"""


class Chat(Protocol):
    def chat(self, messages: list[dict[str, str]], schema: dict[str, Any] | None = None) -> str: ...


def card(report: Report, today: dt.date | None = None) -> str:
    """The report as the model sees it: columns, roles, values and relations. No rows."""
    profile = report.profile
    lines = [f"Report: {profile.title or report.file_name}. {report.rows} rows; each row is one "
             f"{profile.row_label}."]
    if profile.notes:
        lines.append(f"Notes: {profile.notes}")
    lines.append("Columns:")
    for c in profile.columns:
        bits = [c.type, {"measure": "an amount to add up", "id": "identifies a row or a thing",
                         "dimension": "a group", "date": "a date", "flag": "yes/no",
                         "text": "free text"}[c.role]]
        if c.values is not None and c.role != "measure":
            shown = ", ".join(json.dumps(v, ensure_ascii=False) for v in c.values[:40])
            bits.append(f"values: {shown}" + (" …" if len(c.values) > 40 else ""))
        elif c.role != "measure" and c.samples:
            bits.append(f"{c.distinct} different values, e.g. "
                        + ", ".join(json.dumps(v, ensure_ascii=False) for v in c.samples[:3]))
        if c.min is not None and c.role in ("measure", "date"):
            bits.append(f"from {c.min} to {c.max}")
        words = [w for w in [c.label if c.label.lower() != c.name.replace("_", " ") else "", *c.synonyms] if w]
        if words:
            bits.append("also called: " + ", ".join(words))
        if c.note:
            bits.append(c.note)
        lines.append(f"- {c.name} ({'; '.join(bits)})")
    lines.append(f"Today is {(today or dt.date.today()).isoformat()}.")
    return "\n".join(lines)


def reply_schema(report: Report) -> dict[str, Any]:
    """The JSON Schema the model's reply is decoded against."""
    return {
        "type": "object",
        "properties": {
            "action": {"enum": ["plan", "chat", "cannot_answer", "clarify"]},
            "plan": core.plan_schema(report.schema(), LIMITS),
            "message": {"type": "string"},
        },
        "required": ["action"],
    }


class LLMPlanner:
    def __init__(self, chat: Chat, name: str = "llm", today: dt.date | None = None) -> None:
        self.chat = chat
        self.name = name
        self.today = today

    def propose(self, question: str, report: Report, history: list[Turn] | None = None,
                feedback: list[dict[str, str]] | None = None) -> Proposal:
        messages = [{"role": "system", "content": SYSTEM},
                    {"role": "user", "content": card(report, self.today)}]
        for turn in (history or [])[-5:]:
            messages.append({"role": "user", "content": f"Question: {turn.question}"})
            if turn.plan:
                messages.append({"role": "assistant",
                                 "content": json.dumps({"action": "plan", "plan": turn.plan})})
            elif turn.reply:
                messages.append({"role": "assistant",
                                 "content": json.dumps({"action": "chat", "message": turn.reply})})
        messages.append({"role": "user", "content": f"Question: {question}"})
        if feedback:
            problems = "\n".join(f"- {f['at']}: {f['message']}" for f in feedback)
            messages.append({"role": "user", "content":
                             "Your last plan was not valid:\n" + problems + "\nReply with a corrected JSON object."})
        raw = self.chat.chat(messages, reply_schema(report))
        last = getattr(self.chat, "last_stats", None)
        if is_dataclass(last) and not isinstance(last, type):
            stats: dict[str, Any] | None = asdict(last)
        elif isinstance(last, dict):
            stats = dict(last)
        else:
            stats = None
        try:
            reply = json.loads(raw)
        except json.JSONDecodeError:
            return Proposal("invalid", message="The language model did not reply in the expected form.",
                            raw=raw, stats=stats)
        action = reply.get("action") if isinstance(reply, dict) else None
        if action == "plan" and isinstance(reply.get("plan"), dict):
            return Proposal("plan", plan=reply["plan"], raw=raw, stats=stats)
        if action in ("chat", "cannot_answer", "clarify"):
            default = ("How can I help with this report?" if action == "chat"
                       else "The report does not seem to hold the answer.")
            return Proposal(action, message=str(reply.get("message") or "").strip() or default,
                            raw=raw, stats=stats)
        return Proposal("invalid", message="The language model did not reply in the expected form.",
                        raw=raw, stats=stats)
