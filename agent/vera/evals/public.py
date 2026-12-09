"""Public and independent held-out table QA evaluation.

Supports:
1. Vera's bundled 10-table / 100-question independent held-out suite (`heldout_public.json`),
   spanning 10 real-world domains completely outside `vera.synth` with messy CSV layouts
   (preambles, European delimiters, currency prefixes, printed totals rows).
2. Standard Stanford WikiTableQuestions (`--wtq-dir`) TSV + CSV directories.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import statistics
import tempfile
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from importlib import resources
from pathlib import Path
from typing import Any

from vera.agent import MAX_REPAIRS, Agent, Answer
from vera.evals import DETAIL_GRADES, SYNTH_TODAY, TOLERANCE, _iter_llm_planners, _pct, _sum_stat, arms
from vera.planner.base import Planner
from vera.report import ingest
from vera.store import Store


@dataclass
class PublicQuestion:
    id: str
    text: str
    tier: str
    kind: str
    gold: Any


@dataclass
class PublicTable:
    id: str
    title: str
    file_name: str
    csv_text: str
    row_label: str
    expected_rows: int | None
    expected_cols: int | None
    questions: list[PublicQuestion]


def load_bundled() -> list[PublicTable]:
    """Load the bundled 10-table, 100-question independent held-out benchmark."""
    raw = resources.files("vera.evals").joinpath("data/heldout_public.json").read_text(encoding="utf-8")
    payload = json.loads(raw)
    tables: list[PublicTable] = []
    for item in payload["tables"]:
        questions = [
            PublicQuestion(
                id=q["id"],
                text=q["text"],
                tier=q["tier"],
                kind=q["kind"],
                gold=q.get("gold"),
            )
            for q in item["questions"]
        ]
        tables.append(
            PublicTable(
                id=item["id"],
                title=item["title"],
                file_name=item["file_name"],
                csv_text=item["csv_text"],
                row_label=item.get("row_label", "row"),
                expected_rows=item.get("expected_rows"),
                expected_cols=item.get("expected_cols"),
                questions=questions,
            )
        )
    return tables


def _find_wtq_tsv(wtq_dir: Path, split: str) -> Path:
    candidates = [
        wtq_dir / "data" / f"{split}.tsv",
        wtq_dir / f"{split}.tsv",
        wtq_dir / f"{split}.examples.tsv",
    ]
    for path in candidates:
        if path.exists():
            return path
    raise FileNotFoundError(
        f"Could not find WikiTableQuestions split '{split}' under {wtq_dir}. "
        f"Looked for: {', '.join(str(c) for c in candidates)}."
    )


def _resolve_wtq_csv(wtq_dir: Path, context: str) -> Path:
    rel = Path(context.lstrip("/"))
    candidates = [
        wtq_dir / rel,
        wtq_dir / "csv" / rel.name,
        wtq_dir / rel.name,
    ]
    for path in candidates:
        if path.exists():
            return path
    raise FileNotFoundError(f"Could not find WTQ table file '{context}' under {wtq_dir}.")


def load_wtq(
    wtq_dir: Path,
    split: str = "pristine-unseen-tables",
    limit: int | None = None,
) -> list[PublicTable]:
    """Load WikiTableQuestions examples from a local WTQ checkout directory."""
    wtq_dir = Path(wtq_dir)
    tsv_path = _find_wtq_tsv(wtq_dir, split)
    grouped: dict[str, list[PublicQuestion]] = defaultdict(list)
    total = 0
    with tsv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        for row in reader:
            if limit is not None and total >= limit:
                break
            qid = (row.get("id") or f"wtq_{total}").strip()
            utterance = (row.get("utterance") or "").strip()
            context = (row.get("context") or "").strip()
            target = (row.get("targetValue") or "").strip()
            if not utterance or not context:
                continue
            parts = [p.strip() for p in target.split("|") if p.strip()]
            gold: Any = parts[0] if len(parts) == 1 else parts
            grouped[context].append(PublicQuestion(qid, utterance, "wtq", "wtq", gold))
            total += 1

    tables: list[PublicTable] = []
    for context, questions in grouped.items():
        csv_path = _resolve_wtq_csv(wtq_dir, context)
        tables.append(
            PublicTable(
                id=Path(context).stem,
                title=csv_path.stem.replace("_", " ").title(),
                file_name=csv_path.name,
                csv_text=csv_path.read_text(encoding="utf-8"),
                row_label="row",
                expected_rows=None,
                expected_cols=None,
                questions=questions,
            )
        )
    return tables


def _numbers(row: list[Any]) -> list[Decimal]:
    found = []
    for value in row:
        if isinstance(value, bool) or value is None:
            continue
        try:
            found.append(Decimal(str(value).replace(",", "")))
        except InvalidOperation:
            continue
    return found


def _has_number(row: list[Any], gold: Any) -> bool:
    target = Decimal(str(gold))
    return any(abs(n - target) <= TOLERANCE for n in _numbers(row))


def _has_text(row: list[Any], gold: str) -> bool:
    want = str(gold).strip().lower()
    return any(v is not None and str(v).strip().lower() == want for v in row)


def _match_wtq_target(rows: list[list[Any]], target: str) -> bool:
    try:
        num = Decimal(target.replace(",", ""))
    except InvalidOperation:
        num = None
    for row in rows:
        if _has_text(row, target):
            return True
        if num is not None and _has_number(row, num):
            return True
    return False


def grade_public(question: PublicQuestion, answer: Answer) -> str:
    """Return 'right', 'wrong', or 'declined' for a public/held-out evaluation question."""
    if answer.status != "answered":
        return "right" if question.kind == "none" else "declined"
    rows = answer.rows
    gold = question.gold
    if question.kind == "none":
        return "wrong"
    if question.kind == "scalar":
        targets = gold if isinstance(gold, list | tuple) else [gold]
        return (
            "right"
            if len(rows) == 1 and len(_numbers(rows[0])) >= len(targets)
            and all(_has_number(rows[0], g) for g in targets)
            else "wrong"
        )
    if question.kind in ("key", "text"):
        return "right" if rows and _has_text(rows[0], str(gold)) else "wrong"
    if question.kind == "table":
        if not isinstance(gold, dict) or len(rows) != len(gold):
            return "wrong"
        for key, value in gold.items():
            if not any(_has_text(row, str(key)) and _has_number(row, value) for row in rows):
                return "wrong"
        return "right"
    if question.kind == "ranking":
        if not isinstance(gold, list) or len(rows) != len(gold):
            return "wrong"
        fine = all(
            _has_text(row, str(pair[0])) and _has_number(row, pair[1])
            for row, pair in zip(rows, gold, strict=True)
        )
        return "right" if fine else "wrong"
    if question.kind == "wtq":
        targets = gold if isinstance(gold, list) else [gold]
        if not rows:
            return "wrong"
        return "right" if all(_match_wtq_target(rows, str(t)) for t in targets) else "wrong"
    raise ValueError(f"Unsupported question kind: {question.kind}")


def grade_detail(question: PublicQuestion, answer: Answer) -> str:
    coarse = grade_public(question, answer)
    if coarse == "right":
        return "right"
    if coarse == "wrong":
        return "wrong_plan"
    if answer.attempts and any(a.action == "invalid" or a.errors for a in answer.attempts):
        return "invalid"
    return "declined_answerable"


def run_public_eval(
    planner: Planner,
    *,
    wtq_dir: Path | None = None,
    split: str = "pristine-unseen-tables",
    arm: str = "plan",
    limit: int | None = None,
    log: Path | None = None,
) -> str:
    """Evaluate table reading and question answering on the bundled held-out suite or WikiTableQuestions."""
    if arm not in arms.ARMS:
        valid = ", ".join(arms.ARMS)
        raise ValueError(f"Unknown eval arm '{arm}'. Valid arms: {valid}.")
    chat = arms.extract_chat(planner)
    if arm in ("direct-sql", "direct-answer") and chat is None:
        raise ValueError(f"Evaluation arm '{arm}' requires a language model planner (--planner llm or auto).")

    tables = load_wtq(wtq_dir, split=split, limit=limit) if wtq_dir else load_bundled()
    source_label = f"WikiTableQuestions (`{split}`)" if wtq_dir else "bundled public held-out suite (10 domains)"

    pinned: list[tuple[Any, dt.date | None]] = []
    for node in _iter_llm_planners(planner):
        if node.today is None:
            pinned.append((node, node.today))
            node.today = SYNTH_TODAY

    try:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            log_handle = None
            if log is not None:
                log.parent.mkdir(parents=True, exist_ok=True)
                log_handle = log.open("w", encoding="utf-8")
            try:
                store = Store()
                agent = Agent(store, planner, managerial=False,
                              max_repairs=(MAX_REPAIRS if arm == "plan" else 0))
                read_ok = 0
                read_fail: list[str] = []
                by_tier: dict[str, Counter] = defaultdict(Counter)
                by_table: dict[str, Counter] = defaultdict(Counter)
                detailed: Counter = Counter()
                wrong: list[str] = []
                seconds: list[float] = []
                prompt_tokens: list[int] = []
                output_tokens: list[int] = []
                repaired_count = 0
                asked = 0

                for tbl in tables:
                    csv_path = base / tbl.file_name
                    csv_path.write_text(tbl.csv_text, encoding="utf-8")
                    try:
                        report = ingest(store, csv_path, use_library=False)
                    except Exception as exc:  # noqa: BLE001 - misread table recorded
                        read_fail.append(f"{tbl.file_name}: {exc}")
                        continue
                    report.profile.row_label = tbl.row_label
                    ok = True
                    if tbl.expected_rows is not None and report.rows != tbl.expected_rows:
                        ok = False
                        read_fail.append(f"{tbl.file_name}: rows {report.rows} != {tbl.expected_rows}")
                    elif tbl.expected_cols is not None and len(report.profile.columns) != tbl.expected_cols:
                        ok = False
                        read_fail.append(
                            f"{tbl.file_name}: cols {len(report.profile.columns)} != {tbl.expected_cols}"
                        )
                    elif not report.profile.checks_passed:
                        ok = False
                        read_fail.append(f"{tbl.file_name}: self-checks failed")
                    if ok:
                        read_ok += 1

                    for q in tbl.questions:
                        if limit is not None and asked >= limit:
                            break
                        asked += 1
                        started = time.perf_counter()
                        if arm == "direct-sql":
                            answer = arms.ask_direct_sql(store, report, q.text, chat, today=SYNTH_TODAY)
                        elif arm == "direct-answer":
                            answer = arms.ask_direct_answer(store, report, q.text, chat, today=SYNTH_TODAY)
                        else:
                            answer = agent.ask(report, q.text)
                        elapsed = time.perf_counter() - started
                        seconds.append(elapsed)
                        grade = grade_public(q, answer)
                        detail = grade_detail(q, answer)
                        by_tier[q.tier][grade] += 1
                        by_table[tbl.id][grade] += 1
                        detailed[detail] += 1
                        repaired = answer.status == "answered" and len(answer.attempts) > 1
                        if repaired:
                            repaired_count += 1
                        p_tok = _sum_stat(answer, "prompt_tokens", as_int=True)
                        o_tok = _sum_stat(answer, "output_tokens", as_int=True)
                        if isinstance(p_tok, int):
                            prompt_tokens.append(p_tok)
                        if isinstance(o_tok, int):
                            output_tokens.append(o_tok)
                        if grade == "wrong":
                            wrong.append(f"{tbl.file_name} [{q.id}]: {q.text!r} → {answer.text.splitlines()[0][:90]}")
                        if log_handle is not None:
                            last_raw = next((a.raw for a in reversed(answer.attempts) if a.raw is not None), None)
                            errors = [e for a in answer.attempts for e in a.errors]
                            record = {
                                "table": tbl.id,
                                "file": tbl.file_name,
                                "id": q.id,
                                "tier": q.tier,
                                "kind": q.kind,
                                "question": q.text,
                                "planner": planner.name,
                                "arm": arm,
                                "held_out": True,
                                "status": answer.status,
                                "grade": grade,
                                "detail": detail,
                                "attempts": len(answer.attempts),
                                "repaired": repaired,
                                "errors": errors,
                                "raw": last_raw,
                                "plan": answer.plan,
                                "seconds": round(elapsed, 4),
                                "prompt_tokens": p_tok,
                                "output_tokens": o_tok,
                            }
                            log_handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                            log_handle.flush()
            finally:
                if log_handle is not None:
                    log_handle.close()
    finally:
        for node, prev in pinned:
            node.today = prev

    arm_suffix = f" (arm: `{arm}`)" if arm != "plan" else ""
    lines = [
        f"# Vera public held-out evaluation — planner `{planner.name}`{arm_suffix}",
        "",
        f"Source: {source_label}. {len(tables)} tables, {asked} questions.",
        "",
        "## Reading",
        "",
        f"- Tables read cleanly (schema, row counts, self-checks): **{read_ok} / {len(tables)} "
        f"({_pct(read_ok, len(tables))})**",
    ]
    if read_fail:
        lines += ["", "Tables with reading issues:", ""] + [f"- {f}" for f in read_fail[:20]]

    lines += [
        "",
        "## Answering",
        "",
        "| tier | asked | right | wrong | declined |",
        "|---|---:|---:|---:|---:|",
    ]
    tier_labels = {
        "direct": "in the table's own words",
        "paraphrase": "reworded",
        "unanswerable": "not answerable from the table",
        "wtq": "WikiTableQuestions",
    }
    for tier, counts in by_tier.items():
        n = sum(counts.values())
        lines.append(
            f"| {tier_labels.get(tier, tier)} | {n} | {_pct(counts['right'], n)} "
            f"| {_pct(counts['wrong'], n)} | {_pct(counts['declined'], n)} |"
        )
    all_counts: Counter = Counter()
    for counts in by_tier.values():
        all_counts.update(counts)
    lines.append(
        f"| **all** | {asked} | {_pct(all_counts['right'], asked)} "
        f"| {_pct(all_counts['wrong'], asked)} | {_pct(all_counts['declined'], asked)} |"
    )

    lines += ["", "| outcome | count | share |", "|---|---:|---:|"]
    for label in DETAIL_GRADES:
        lines.append(f"| {label} | {detailed[label]} | {_pct(detailed[label], asked)} |")

    lines += ["", "| table | asked | right | wrong | declined |", "|---|---:|---:|---:|---:|"]
    for tbl in tables:
        counts = by_table[tbl.id]
        n = sum(counts.values())
        if n:
            lines.append(
                f"| {tbl.id} | {n} | {_pct(counts['right'], n)} "
                f"| {_pct(counts['wrong'], n)} | {_pct(counts['declined'], n)} |"
            )

    if seconds:
        lines += ["", f"Median time per question: {statistics.median(seconds):.2f} s (slowest {max(seconds):.2f} s)."]
    if prompt_tokens or output_tokens or repaired_count:
        bits = []
        if repaired_count:
            bits.append(f"repaired: {repaired_count}")
        if prompt_tokens:
            bits.append(f"median prompt tokens: {int(statistics.median(prompt_tokens))}")
        if output_tokens:
            bits.append(f"median output tokens: {int(statistics.median(output_tokens))}")
        lines.append("Model details: " + "; ".join(bits) + ".")
    if wrong:
        lines += ["", "Wrong answers:", ""] + [f"- {w}" for w in wrong[:30]]
        if len(wrong) > 30:
            lines.append(f"- … and {len(wrong) - 30} more")
    return "\n".join(lines) + "\n"
