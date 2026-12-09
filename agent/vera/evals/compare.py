"""Compare multiple Vera evaluation JSONL logs side by side."""

from __future__ import annotations

import json
import statistics
from collections.abc import Sequence
from pathlib import Path
from typing import Any


def _pct(part: int, whole: int) -> str:
    return f"{100 * part / whole:.1f}%" if whole else "—"


def summarize_log(path: Path) -> dict[str, Any]:
    """Read an eval JSONL file and aggregate accuracy, safety, repair, and latency metrics."""
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    total = len(records)
    if not total:
        return {
            "run": path.stem,
            "planner": "—",
            "arm": "—",
            "total": 0,
            "right": 0,
            "wrong": 0,
            "declined": 0,
            "invalid": 0,
            "repaired": 0,
            "held_out_right": 0,
            "held_out_total": 0,
            "median_s": None,
            "median_prompt_tokens": None,
        }
    planners = sorted({str(r.get("planner") or "?") for r in records})
    arms = sorted({str(r.get("arm") or "plan") for r in records})
    right = sum(1 for r in records if r.get("grade") == "right")
    wrong = sum(1 for r in records if r.get("grade") == "wrong")
    declined = sum(1 for r in records if r.get("grade") == "declined")
    invalid = sum(1 for r in records if r.get("detail") == "invalid")
    repaired = sum(1 for r in records if r.get("repaired"))
    held_out = [r for r in records if r.get("held_out")]
    held_out_right = sum(1 for r in held_out if r.get("grade") == "right")
    secs = [float(r["seconds"]) for r in records if r.get("seconds") is not None]
    p_toks = [int(r["prompt_tokens"]) for r in records if r.get("prompt_tokens") is not None]
    return {
        "run": path.stem,
        "planner": ", ".join(planners),
        "arm": ", ".join(arms),
        "total": total,
        "right": right,
        "wrong": wrong,
        "declined": declined,
        "invalid": invalid,
        "repaired": repaired,
        "held_out_right": held_out_right,
        "held_out_total": len(held_out),
        "median_s": statistics.median(secs) if secs else None,
        "median_prompt_tokens": int(statistics.median(p_toks)) if p_toks else None,
    }


def compare_logs(paths: Sequence[Path]) -> str:
    """Render a Markdown comparison table across one or more evaluation JSONL log files."""
    if not paths:
        raise ValueError("Provide at least one evaluation JSONL log file.")
    rows = [summarize_log(Path(p)) for p in paths]
    lines = [
        "# Vera evaluation comparison",
        "",
        "| Run | Planner | Arm | Questions | Right | Wrong | Declined | Invalid | Repaired "
        "| Held-out Right | Median s | Median Prompt Tok |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        n = r["total"]
        med_s = f"{r['median_s']:.2f}" if r["median_s"] is not None else "—"
        med_tok = str(r["median_prompt_tokens"]) if r["median_prompt_tokens"] is not None else "—"
        lines.append(
            f"| {r['run']} | `{r['planner']}` | `{r['arm']}` | {n} "
            f"| {_pct(r['right'], n)} | {_pct(r['wrong'], n)} | {_pct(r['declined'], n)} "
            f"| {_pct(r['invalid'], n)} | {r['repaired']} "
            f"| {_pct(r['held_out_right'], r['held_out_total'])} | {med_s} | {med_tok} |"
        )
    return "\n".join(lines) + "\n"
