"""Compare multiple Vera evaluation JSONL logs side by side."""

from __future__ import annotations

import hashlib
import json
import math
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
    planners = sorted({str(r.get("planner") or "?") for r in records})
    arms = sorted({str(r.get("arm") or "plan") for r in records})
    right = sum(1 for r in records if r.get("grade") == "right")
    wrong = sum(1 for r in records if r.get("grade") == "wrong")
    declined = sum(1 for r in records if r.get("grade") == "declined")
    invalid = sum(1 for r in records if r.get("detail") == "invalid")
    repaired = sum(1 for r in records if r.get("repaired"))
    read_errors = sum(1 for r in records if r.get("detail") == "read_error")
    graders = sorted({str(r.get("grader") or "legacy-v1") for r in records})
    # Require the same question identities (including duplicated cases) for a like-for-like comparison.
    identities = sorted(json.dumps([r.get(k) for k in ("seed", "family", "table", "file", "id", "tier", "question")],
                                   ensure_ascii=False) for r in records)
    corpus_id = hashlib.sha256("\n".join(identities).encode("utf-8")).hexdigest()[:12] if records else "—"
    held_out = [r for r in records if r.get("held_out")]
    held_out_right = sum(1 for r in held_out if r.get("grade") == "right")
    secs = [float(r["seconds"]) for r in records if r.get("seconds") is not None]
    p_toks = [int(r["prompt_tokens"]) for r in records if r.get("prompt_tokens") is not None]
    return {
        "run": path.stem,
        "planner": ", ".join(planners) or "—",
        "arm": ", ".join(arms) or "—",
        "grader": ", ".join(graders) or "—",
        "corpus_id": corpus_id,
        "read_errors": read_errors,
        "total": total,
        "right": right,
        "wrong": wrong,
        "declined": declined,
        "invalid": invalid,
        "repaired": repaired,
        "held_out_right": held_out_right,
        "held_out_total": len(held_out),
        "median_s": statistics.median(secs) if secs else None,
        "p95_s": sorted(secs)[math.ceil(len(secs) * 0.95) - 1] if secs else None,
        "median_prompt_tokens": int(statistics.median(p_toks)) if p_toks else None,
    }


def compare_logs(paths: Sequence[Path]) -> str:
    """Render a Markdown comparison table across one or more evaluation JSONL log files."""
    if not paths:
        raise ValueError("Provide at least one evaluation JSONL log file.")
    rows = [summarize_log(Path(p)) for p in paths]
    lines = ["# Vera evaluation comparison", ""]
    if len({r["grader"] for r in rows}) > 1:
        lines += ["**Warning:** Runs use different scorer versions; accuracy figures are not directly comparable.", ""]
    if len({r["corpus_id"] for r in rows}) > 1:
        lines += ["**Warning:** Runs cover different question sets; do not interpret the differences as an ablation.",
                  ""]
    lines += [
        "| Run | Planner | Arm | Questions | Right | Wrong | Declined | Invalid | Repaired "
        "| Held-out Right | Median s | P95 s | Median Prompt Tok | Read failures | Scorer | Corpus |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for r in rows:
        n = r["total"]
        med_s = f"{r['median_s']:.2f}" if r["median_s"] is not None else "—"
        p95 = f"{r['p95_s']:.2f}" if r["p95_s"] is not None else "—"
        med_tok = str(r["median_prompt_tokens"]) if r["median_prompt_tokens"] is not None else "—"
        lines.append(
            f"| {r['run']} | `{r['planner']}` | `{r['arm']}` | {n} "
            f"| {_pct(r['right'], n)} | {_pct(r['wrong'], n)} | {_pct(r['declined'], n)} "
            f"| {_pct(r['invalid'], n)} | {r['repaired']} "
            f"| {_pct(r['held_out_right'], r['held_out_total'])} | {med_s} | {p95} | {med_tok} "
            f"| {r['read_errors']} | `{r['grader']}` | `{r['corpus_id']}` |"
        )
    return "\n".join(lines) + "\n"
