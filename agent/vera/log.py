"""Local turn telemetry. By default only operational counters are saved.

Detailed traces can contain sensitive questions, schema names, answers, and raw model
output. Enable them explicitly for debugging synthetic data with VERA_CONVERSATION_LOG=full
or a custom file path. VERA_CONVERSATION_LOG=off disables all turn logging.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import os
import statistics
import threading
from collections import Counter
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
    if override.lower() == "full":
        return work_dir() / "logs" / "conversations.jsonl"
    if override and override.lower() != "metrics":
        return Path(override)
    return work_dir() / "logs" / "metrics.jsonl"


def _token_sum(attempts: list[dict[str, Any]], key: str) -> int | None:
    values = [a["stats"][key] for a in attempts if isinstance(a.get("stats"), dict)
              and isinstance(a["stats"].get(key), int) and not isinstance(a["stats"][key], bool)]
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
    """One JSON-serialisable conversation turn: debugging trace; can contain report-derived values and private text."""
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


def build_metrics(answer: Answer, *, seconds: float, source: str) -> dict[str, Any]:
    """Allowlisted, content-free counters; no report ID, question, SQL, cell or raw model output."""
    attempts = [asdict(attempt) for attempt in answer.attempts]
    return {
        "schema": "turn-metrics-v1",
        "timestamp": dt.datetime.now(dt.UTC).isoformat().replace("+00:00", "Z"),
        "source": source,
        "status": answer.status,
        "seconds": round(seconds, 4),
        "attempts": len(attempts),
        "checker_rejections": sum(bool(a.get("errors")) for a in attempts),
        "repaired": answer.status == "answered" and len(attempts) > 1,
        "truncated": answer.truncated,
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
    mode = os.environ.get("VERA_CONVERSATION_LOG", "").strip().lower()
    if mode in ("", "metrics"):
        record = build_metrics(answer, seconds=seconds, source=source)
    else:
        record = build_record(
            report, answer, session_id=session_id, turn=turn, seconds=seconds,
            source=source, history_turns=history_turns,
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

def summarize_metrics(path: Path | None = None) -> dict[str, Any]:
    """Aggregate only turn-metrics-v1 records; never print any question or raw debug trace."""
    path = path or work_dir() / "logs" / "metrics.jsonl"
    counts: Counter[str] = Counter()
    seconds: list[float] = []
    rejected = repaired = invalid = 0
    if path.exists():
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                try:
                    record = json.loads(line)
                    if record.get("schema") != "turn-metrics-v1":
                        raise ValueError("Not a metrics record.")
                    status = record["status"]
                    elapsed = float(record["seconds"])
                    rejections = int(record["checker_rejections"])
                    if status not in {"answered", "cannot_answer", "clarify", "error", "chat"}:
                        raise ValueError("Unknown status.")
                    if not math.isfinite(elapsed) or elapsed < 0 or rejections < 0:
                        raise ValueError("Invalid metric.")
                    counts[status] += 1
                    seconds.append(elapsed)
                    rejected += rejections
                    repaired += int(record["repaired"] is True)
                except (ValueError, TypeError, KeyError, AttributeError):
                    invalid += 1
    seconds.sort()
    return {
        "turns": len(seconds),
        "status_counts": dict(sorted(counts.items())),
        "checker_rejections": rejected,
        "repaired_turns": repaired,
        "median_ms": round(statistics.median(seconds) * 1000, 2) if seconds else None,
        "p95_ms": round(seconds[math.ceil(0.95 * len(seconds)) - 1] * 1000, 2) if seconds else None,
        "invalid_records": invalid,
    }
