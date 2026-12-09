"""Local conversation log: every interactive turn saved as JSONL for later tuning and training.

Every question answered through a `Session` (web UI, `vera ask`, `vera chat`) or `Memory`
(`vera memory ask`, `/api/memory/ask`) appends one JSON object to
`work/logs/conversations.jsonl` (gitignored). `vera eval` calls `Agent.ask` directly, so
synthetic benchmarks never pollute the conversation log.

Each entry keeps what is needed to analyse errors, mine few-shot examples and train a
better local model: the report's schema metadata (never raw table rows), the user's
question, the final answer, the checked plan and parameterised SQL, every planner attempt
(including raw model output, checker errors fed back during repair and Ollama token/timing
stats) and total turn time. Set `VERA_CONVERSATION_LOG=off` to disable logging, or set it
to a file path to write elsewhere.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import threading
from dataclasses import asdict
from pathlib import Path
from typing import Any

from vera.agent import Answer
from vera.paths import work_dir
from vera.report import Report

#: Values of `VERA_CONVERSATION_LOG` that turn logging off.
_DISABLED = frozenset({"0", "false", "off", "none", "no"})
#: Serialises appends when the web server handles concurrent requests.
_LOCK = threading.Lock()


def log_path() -> Path | None:
    """Where conversation turns are appended, or `None` when disabled by `VERA_CONVERSATION_LOG`."""
    override = os.environ.get("VERA_CONVERSATION_LOG", "").strip()
    if override.lower() in _DISABLED:
        return None
    if override:
        return Path(override)
    return work_dir() / "logs" / "conversations.jsonl"


def _token_sum(attempts: list[dict[str, Any]], key: str) -> int | None:
    values = [a["stats"][key] for a in attempts if isinstance(a.get("stats"), dict) and key in a["stats"]]
    return sum(values) if values else None


def build_record(
    report: Report,
    answer: Answer,
    *,
    session_id: str,
    turn: int,
    seconds: float,
    source: str = "session",
    history_turns: int = 0,
) -> dict[str, Any]:
    """One JSON-serialisable conversation turn: schema and trace, never raw report rows."""
    attempts = [asdict(attempt) for attempt in answer.attempts]
    shape = answer.trace[-1].get("shape") if answer.trace else None
    if shape == "rows" and answer.rows:
        text = f"[{len(answer.rows)} matching row{'s' if len(answer.rows) != 1 else ''}; raw rows omitted from log]"
    else:
        text = answer.text
    return {
        "timestamp": dt.datetime.now(dt.UTC).isoformat().replace("+00:00", "Z"),
        "session_id": session_id,
        "turn": turn,
        "history_turns": history_turns,
        "source": source,
        "report_id": report.id,
        "fingerprint": report.profile.fingerprint,
        "report_title": report.profile.title,
        "file_name": report.file_name,
        "report_rows": report.rows,
        "columns": [
            {"name": c.name, "type": c.type, "role": c.role, "label": c.label}
            for c in report.profile.columns
        ],
        "question": answer.question,
        "planner": answer.planner,
        "status": answer.status,
        "shape": shape,
        "text": text,
        "plan": answer.plan,
        "sql": [step["sql"] for step in answer.trace if step.get("sql")],
        "row_count": len(answer.rows),
        "truncated": answer.truncated,
        "notes": list(answer.notes),
        "repaired": answer.status == "answered" and len(attempts) > 1,
        "attempts": attempts,
        "seconds": round(seconds, 4),
        "prompt_tokens": _token_sum(attempts, "prompt_tokens"),
        "output_tokens": _token_sum(attempts, "output_tokens"),
    }


def record_turn(
    report: Report,
    answer: Answer,
    *,
    session_id: str,
    turn: int,
    seconds: float,
    source: str = "session",
    history_turns: int = 0,
) -> Path | None:
    """Append one conversation turn to the JSONL log. Never fails a user's answer on I/O error."""
    path = log_path()
    if path is None:
        return None
    record = build_record(
        report,
        answer,
        session_id=session_id,
        turn=turn,
        seconds=seconds,
        source=source,
        history_turns=history_turns,
    )
    line = json.dumps(record, ensure_ascii=False) + "\n"
    try:
        with _LOCK:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as out:
                out.write(line)
    except OSError:
        return None
    return path
