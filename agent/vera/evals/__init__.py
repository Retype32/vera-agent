"""Measuring the agent on made-up reports with known answers.

Two measurements, reported separately because they fail separately:

* **Reading.** Given a file in a layout it was never told about, does the agent find
  the header, the columns and their types, and every cell? Do its own checks (the
  report's printed totals, columns computed from others) pass?
* **Answering.** Given a question, is the answer right, wrong, or declined? A wrong
  answer and a declined one are different failures and are counted apart; questions
  the report cannot answer are right only when declined.

The data comes from `vera.synth`; nothing here touches a real report.
"""

from __future__ import annotations

import datetime as dt
import json
import statistics
import tempfile
import time
from collections import Counter, defaultdict
from collections.abc import Sequence
from contextlib import ExitStack, suppress
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from vera import synth
from vera.agent import MAX_REPAIRS, Agent, Answer
from vera.compare import compare
from vera.core import SeveralTables
from vera.evals import arms
from vera.evals.grading import GRADER_VERSION, grade_cells
from vera.evals.grading import TOLERANCE as TOLERANCE
from vera.planner.base import Planner
from vera.planner.llm import LLMPlanner
from vera.report import Report, ingest, ingest_all
from vera.store import Store, quote

#: Locked test seed: never used to craft prompts, examples, or training data.
TEST_SEED = 7
#: Seed range reserved for training data and example banks (100 through 599 inclusive).
TRAIN_SEEDS = range(100, 600)
#: Report family held out from training and examples to test generalisation to unseen schemas.
HELD_OUT_FAMILY = "expenses"
#: Report families available for training and example banks.
TRAIN_FAMILIES = tuple(f for f in synth.FAMILIES if f != HELD_OUT_FAMILY)
#: Reference date matching the "Printed : 01/07/2026" date written into made-up reports.
SYNTH_TODAY = dt.date(2026, 7, 1)
#: Finer-grained answering grades in reporting order.
DETAIL_GRADES = ("right", "wrong_plan", "declined_answerable", "invalid", "read_error")


def parse_seeds(spec: str) -> list[int]:
    """Parse `--seeds` such as '7', '7,8,9', '100-104', 'test', or 'train'."""
    text = spec.strip().lower()
    if text == "test":
        return [TEST_SEED]
    if text == "train":
        return list(TRAIN_SEEDS)
    seeds: list[int] = []
    for part in (p.strip() for p in text.split(",") if p.strip()):
        if "-" in part and not part.startswith("-"):
            pieces = part.split("-", 1)
            try:
                start, end = int(pieces[0]), int(pieces[1])
            except ValueError as exc:
                raise ValueError(f"'{part}' is not a valid seed range; use e.g. '100-104' or '7,8'.") from exc
            if end < start:
                raise ValueError(f"Seed range '{part}' ends before it starts.")
            seeds.extend(range(start, end + 1))
        else:
            try:
                seeds.append(int(part))
            except ValueError as exc:
                raise ValueError(f"'{part}' is not a valid seed; use integers, ranges like '100-104', "
                                 "'test', or 'train'.") from exc
    if not seeds:
        raise ValueError("At least one seed is needed.")
    return list(dict.fromkeys(seeds))


def parse_families(spec: str) -> list[str]:
    """Parse `--families` such as 'deposits,sales', 'all', 'train', or 'held-out'."""
    text = spec.strip().lower()
    if text == "all":
        return list(synth.FAMILIES)
    if text == "train":
        return list(TRAIN_FAMILIES)
    if text in ("held-out", "held_out", "holdout"):
        return [HELD_OUT_FAMILY]
    chosen = [p.strip() for p in text.split(",") if p.strip()]
    unknown = [f for f in chosen if f not in synth.FAMILIES]
    if unknown:
        valid = ", ".join(synth.FAMILIES)
        raise ValueError(f"Unknown report family '{unknown[0]}'. Valid families: {valid} (or 'all', 'train', "
                         "'held-out').")
    if not chosen:
        raise ValueError("At least one report family is needed.")
    return list(dict.fromkeys(chosen))


# ---------------------------------------------------------------- reading --

def _same(truth: Any, loaded: Any) -> bool:
    if truth is None or loaded is None:
        return truth is None and loaded is None
    if isinstance(truth, bool):
        return bool(loaded) == truth
    if isinstance(truth, int | Decimal):
        try:
            return Decimal(str(loaded)) == Decimal(str(truth))
        except InvalidOperation:
            return False
    if hasattr(truth, "isoformat"):
        return str(loaded)[:10] == truth.isoformat()
    return str(loaded).strip() == str(truth).strip()


def grade_reading(store: Store, report: Report, written: synth.Written) -> dict[str, bool]:
    """Compare what was read from a file with what was written into it."""
    truth = written.truth
    by_header = {c["header"]: c for c in report.layout["columns"]}
    result = {
        "header": report.layout["header_row"] == written.header_row,
        "columns": set(by_header) == {c.header for c in truth.columns},
        "rows": report.rows == len(written.rows),
        "types": False, "cells": False,
        "checks": report.profile.checks_passed,
    }
    if not result["columns"]:
        return result
    types = []
    for column in truth.columns:
        got = by_header[column.header]["type"]
        whole = column.type == "decimal" and all(
            r[column.header] == r[column.header].to_integral_value() for r in truth.rows)
        types.append(got == column.type or (whole and got == "int"))
    result["types"] = all(types)
    if result["rows"]:
        names = [by_header[c.header]["name"] for c in truth.columns]
        # A list printed in halves has a row of each on one line of the file.
        order = "_row, part" if "Part" in by_header else "_row"
        _, loaded = store.query(
            f"SELECT {', '.join(quote(n) for n in names)} FROM {quote(report.table)} ORDER BY {order}")
        result["cells"] = all(
            _same(row[column.header], got[i])
            for row, got in zip(written.rows, loaded, strict=True)
            for i, column in enumerate(truth.columns))
    return result


# -------------------------------------------------------------- answering --

def grade_answer(question: synth.Question, answer: Answer) -> str:
    """Grade the complete answer with the shared strict scorer."""
    return grade_cells(question.kind, question.gold, answer)


def grade_detail(question: synth.Question, answer: Answer) -> str:
    """Finer answering grade: "right", "wrong_plan", "declined_answerable" or "invalid"."""
    coarse = grade_answer(question, answer)
    if coarse == "right":
        return "right"
    if coarse == "wrong":
        return "wrong_plan"
    if answer.attempts and any(a.action == "invalid" or a.errors for a in answer.attempts):
        return "invalid"
    return "declined_answerable"


def _sum_stat(answer: Answer, key: str, *, as_int: bool = False) -> int | float | None:
    values = [a.stats[key] for a in answer.attempts if a.stats and a.stats.get(key) is not None]
    if not values:
        return None
    total = sum(values)
    return int(total) if as_int else round(float(total), 4)


# ----------------------------------------------------------------- report --

def _pct(part: int, whole: int) -> str:
    return f"{100 * part / whole:.1f}%" if whole else "—"


def _iter_llm_planners(planner: Any) -> list[LLMPlanner]:
    found: list[LLMPlanner] = []
    queue = [planner]
    seen: set[int] = set()
    while queue:
        node = queue.pop(0)
        if node is None or id(node) in seen:
            continue
        seen.add(id(node))
        if isinstance(node, LLMPlanner):
            found.append(node)
        for attr in ("primary", "fallback"):
            child = getattr(node, attr, None)
            if child is not None:
                queue.append(child)
    return found


def _harder_layouts(store: Store, agent: Agent, folder: Path, seeds: Sequence[int], families: Sequence[str],
                    per_family: int) -> list[str]:
    """Deep, foreign and year headings, and two tables on a sheet; reported apart from the main question set."""
    tally: dict[str, Counter] = {v: Counter() for v in synth.HARD_LAYOUTS}
    for seed in seeds:
        for family in families:
            for k in range(per_family):
                truth = synth.make(family, seed * 1000 + k)
                for variant in synth.HARD_LAYOUTS:
                    written = synth.write(truth, variant, folder, f"{seed}_{family}_{k}_{variant}")
                    counts = tally[variant]
                    counts["files"] += 1
                    split = variant in synth.SPLIT_LAYOUTS
                    try:
                        found = ingest_all(store, written.path, use_library=False)
                        if split:
                            # Without a choice the sheet must be refused: mixing the two gives wrong totals.
                            with suppress(SeveralTables):
                                ingest(store, written.path, use_library=False)
                                counts["mixed"] += 1
                    except Exception:  # noqa: BLE001 - a file that cannot be read is a result
                        counts["declined"] += len(written.truth.questions)
                        continue
                    report = found[0]
                    report.profile.row_label = written.truth.row_label
                    counts["ok"] += (len(found) == (2 if split else 1) and not counts["mixed"]
                                     and all(grade_reading(store, report, written).values())
                                     and (not split or found[1].rows == len(synth.STAFF)))
                    for question in written.truth.questions:
                        answer = agent.ask(report, question.text)
                        # Asking which column is meant is the right reply to an ambiguous question.
                        asked_back = question.tier == "ambiguous" and answer.status == "clarify"
                        counts["right" if asked_back else grade_answer(question, answer)] += 1
    lines = ["", "## Harder layouts", "",
             "Headings two and three rows deep, years as headings, Greek headings, headings over several "
             "columns, one list printed in two halves, and two tables on one sheet. "
             "The two tables have to be read apart, and never mixed.", "",
             "| layout | files | read right | questions right | wrong | declined |", "|---|---|---|---|---|---|"]
    for variant, counts in tally.items():
        lines.append(f"| {variant} | {counts['files']} | {counts['ok']} | {counts['right']} | {counts['wrong']} "
                     f"| {counts['declined']} |")
    return lines


def _rows_or_things(store: Store, agent: Agent, folder: Path, seeds: Sequence[int], per_family: int) -> list[str]:
    """Questions with two honest figures: the right reply asks which is meant."""
    tally: dict[str, Counter] = {"two readings": Counter(), "one reading": Counter()}
    for seed in seeds:
        for k in range(per_family):
            truth = synth.make("sales", seed * 1000 + k)
            report = ingest(store, synth.write(truth, "plain", folder, f"{seed}_things_{k}").path, use_library=False)
            report.profile.row_label = truth.row_label
            for question in synth.things_questions(truth):
                answer = agent.ask(report, question.text)
                if question.tier == "ambiguous":
                    counts, got = tally["two readings"], {"clarify": "right", "answered": "wrong"}.get(
                        answer.status, "declined")
                else:
                    counts, got = tally["one reading"], grade_answer(question, answer)
                counts[got] += 1
    lines = ["", "## Rows or things", "",
             "\"How many lamps?\" can mean the sales of lamps or the lamps sold. With two readings, the right reply "
             "is to ask; with one, to answer.", "", "| question | asked | right | wrong | declined |",
             "|---|---|---|---|---|"]
    for kind, counts in tally.items():
        lines.append(f"| {kind} | {sum(counts.values())} | {counts['right']} | {counts['wrong']} "
                     f"| {counts['declined']} |")
    return lines


def compare_pairs(store: Store, folder: Path, pairs: int, seed: int = TEST_SEED) -> Counter:
    """Made-up pairs of versions with known edits: is every edit found, as what it is, and nothing else?"""
    counts: Counter = Counter(pairs=pairs)
    families = list(synth.ROW_NAMES)
    for k in range(pairs):
        pair = synth.make_pair(families[k % len(families)], seed * 1000 + k)
        variant = synth.VARIANTS[k % len(synth.VARIANTS)]
        before, after = (ingest(store, synth.write(t, variant, folder, f"pair_{k}_{name}").path, use_library=False)
                         for name, t in (("before", pair.before), ("after", pair.after)))
        measure = next(c.name for c in before.profile.columns if c.header == pair.measure)
        found = compare(store, before, after, measure=measure)
        got: dict[str, dict[str, Decimal]] = {kind: {} for kind in pair.planted}
        for change in found.changes:
            got[change.kind][str(change.key[0])] = Decimal(change.effect)
        edits = sum(len(v) for v in pair.planted.values())
        counts["edits"] += edits
        counts["found"] += sum(1 for kind, rows in pair.planted.items() for name, effect in rows.items()
                               if got[kind].get(name) == effect)
        counts["invented"] += max(0, len(found.changes) - edits)
        truth = [sum((Decimal(str(r[pair.measure])) for r in t.rows), Decimal(0)) for t in (pair.before, pair.after)]
        counts["exact"] += (got == pair.planted and Decimal(found.total_before) == truth[0]
                            and Decimal(found.total_after) == truth[1])
    return counts


def _two_versions(store: Store, folder: Path, pairs: int = 100) -> list[str]:
    counts = compare_pairs(store, folder, pairs)
    return ["", "## Two versions of a report", "",
            "Rows added, dropped, corrected and moved between two made-up files in every layout. A pair is right when "
            "every edit is found with its exact effect, nothing else is reported, and both totals are right.", "",
            "| pairs | right | edits planted | edits found | invented |", "|---|---|---|---|---|",
            f"| {counts['pairs']} | {counts['exact']} | {counts['edits']} | {counts['found']} "
            f"| {counts['invented']} |"]


def run_eval(planner: Planner, seed: int = TEST_SEED, per_family: int = 4,
             folder: Path | None = None, *, seeds: Sequence[int] | None = None,
             families: Sequence[str] | None = None, log: Path | None = None,
             arm: str = "plan") -> str:
    """Write the made-up reports, read every one, ask every question; return the results as Markdown."""
    if arm not in arms.ARMS:
        valid = ", ".join(arms.ARMS)
        raise ValueError(f"Unknown eval arm '{arm}'. Valid arms: {valid}.")
    chat = arms.extract_chat(planner)
    manifest = arms.model_manifest(chat)
    if arm in ("direct-sql", "direct-answer") and chat is None:
        raise ValueError(f"Evaluation arm '{arm}' requires a language model planner (--planner llm or auto).")

    chosen_seeds = list(seeds) if seeds is not None else [seed]
    chosen_families = list(families) if families is not None else list(synth.FAMILIES)
    unknown = [f for f in chosen_families if f not in synth.FAMILIES]
    if unknown:
        valid = ", ".join(synth.FAMILIES)
        raise ValueError(f"Unknown report family '{unknown[0]}'. Valid families: {valid}.")
    if not chosen_seeds:
        raise ValueError("At least one seed is needed.")

    pinned: list[tuple[LLMPlanner, dt.date | None]] = []
    for node in _iter_llm_planners(planner):
        if node.today is None:
            pinned.append((node, node.today))
            node.today = SYNTH_TODAY

    try:
        with ExitStack() as stack:
            base = folder or Path(stack.enter_context(tempfile.TemporaryDirectory()))
            log_handle = None
            if log is not None:
                log.parent.mkdir(parents=True, exist_ok=True)
                log_handle = stack.enter_context(log.open("w", encoding="utf-8"))
            store = Store()
            agent = Agent(store, planner, managerial=False,
                          max_repairs=(MAX_REPAIRS if arm == "plan" else 0))
            reading: dict[str, list[dict[str, bool]]] = defaultdict(list)
            misread: list[str] = []
            answering: dict[tuple[str, str], Counter] = defaultdict(Counter)
            detailed: Counter = Counter()
            wrong: list[str] = []
            seconds: list[float] = []
            prompt_tokens: list[int] = []
            output_tokens: list[int] = []
            repaired_count = 0
            asked: set[tuple[int, str, int]] = set()
            total_files = 0

            for current_seed in chosen_seeds:
                target_dir = base / f"seed_{current_seed}" if len(chosen_seeds) > 1 else base
                written = synth.write_all(target_dir, seed=current_seed, per_family=per_family,
                                          families=chosen_families)
                total_files += len(written)
                for number, item in enumerate(written):
                    # Each data set is questioned once, in a layout that rotates between data sets.
                    data_set = number // len(synth.VARIANTS)
                    selected = synth.VARIANTS[data_set % len(synth.VARIANTS)] == item.variant
                    try:
                        report = ingest(store, item.path, use_library=False)
                    except Exception as exc:  # noqa: BLE001 - a file that cannot be read is a result
                        reading[item.variant].append(dict.fromkeys(
                            ("header", "columns", "rows", "types", "cells", "checks"), False))
                        misread.append(f"{item.path.name}: {exc}")
                        if selected:
                            asked.add((current_seed, item.truth.family, data_set))
                            for question in item.truth.questions:
                                answering[(item.truth.family, question.tier)]["declined"] += 1
                                detailed["read_error"] += 1
                                if log_handle is not None:
                                    record = {
                                        "seed": current_seed, "family": item.truth.family,
                                        "held_out": item.truth.family == HELD_OUT_FAMILY,
                                        "variant": item.variant, "file": item.path.name,
                                        "tier": question.tier, "kind": question.kind, "question": question.text,
                                        "planner": planner.name, "arm": arm, "grader": GRADER_VERSION,
                                        "model_manifest": manifest,
                                        "status": "read_error", "grade": "declined", "detail": "read_error",
                                        "attempts": 0, "repaired": False, "seconds": None,
                                    }
                                    log_handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                        continue
                    # One thing a person confirms on first sight is what a row is; the rest is as read.
                    report.profile.row_label = item.truth.row_label
                    grades = grade_reading(store, report, item)
                    reading[item.variant].append(grades)
                    if not all(grades.values()):
                        misread.append(f"{item.path.name}: " + ", ".join(k for k, v in grades.items() if not v))
                    if not selected:
                        continue
                    asked.add((current_seed, item.truth.family, data_set))
                    for question in item.truth.questions:
                        started = time.perf_counter()
                        if arm == "direct-sql":
                            answer = arms.ask_direct_sql(store, report, question.text, chat, today=SYNTH_TODAY)
                        elif arm == "direct-answer":
                            answer = arms.ask_direct_answer(store, report, question.text, chat, today=SYNTH_TODAY)
                        else:
                            answer = agent.ask(report, question.text)
                        elapsed = time.perf_counter() - started
                        seconds.append(elapsed)
                        grade = grade_answer(question, answer)
                        detail = grade_detail(question, answer)
                        answering[(item.truth.family, question.tier)][grade] += 1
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
                            wrong.append(f"{item.path.name}: {question.text!r} → {answer.text.splitlines()[0][:90]}")
                        if log_handle is not None:
                            last_raw = next((a.raw for a in reversed(answer.attempts) if a.raw is not None), None)
                            errors = [e for a in answer.attempts for e in a.errors]
                            record = {
                                "seed": current_seed,
                                "family": item.truth.family,
                                "held_out": item.truth.family == HELD_OUT_FAMILY,
                                "variant": item.variant,
                                "file": item.path.name,
                                "tier": question.tier,
                                "kind": question.kind,
                                "question": question.text,
                                "planner": planner.name,
                                "arm": arm,
                                "grader": GRADER_VERSION, "model_manifest": manifest,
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
                                "load_seconds": _sum_stat(answer, "load_seconds"),
                                "eval_seconds": _sum_stat(answer, "eval_seconds"),
                            }
                            log_handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                            log_handle.flush()
            harder = (_harder_layouts(store, agent, base / "harder", chosen_seeds, chosen_families, per_family)
                      if arm == "plan" else [])
            if arm == "plan" and "sales" in chosen_families:
                harder += _rows_or_things(store, agent, base / "harder", chosen_seeds, per_family)
            if arm == "plan" and families is None and per_family >= 4:
                harder += _two_versions(store, base / "pairs")
    finally:
        for node, prev in pinned:
            node.today = prev

    seed_label = (f"seed {chosen_seeds[0]}" if len(chosen_seeds) == 1
                  else f"seeds {', '.join(str(s) for s in chosen_seeds[:5])}"
                  + (f" … ({len(chosen_seeds)} total)" if len(chosen_seeds) > 5 else ""))
    arm_suffix = f" (arm: `{arm}`)" if arm != "plan" else ""
    lines = [f"# Vera evaluation — planner `{planner.name}`{arm_suffix}", "",
             f"{total_files} made-up report files ({len(chosen_families)} kinds × {per_family} data sets × "
             f"{len(synth.VARIANTS)} layouts), {seed_label}. No real data. Each report is used as read, with "
             "one thing confirmed as a person would: what a row is called.", "", "## Reading", "",
             "| layout | files | header | columns | types | rows | every cell | own checks pass | all right |",
             "|---|---|---|---|---|---|---|---|---|"]
    keys = ("header", "columns", "types", "rows", "cells", "checks")
    everything: list[dict[str, bool]] = []
    for variant in synth.VARIANTS:
        grades = reading[variant]
        everything += grades
        cells = [_pct(sum(g[k] for g in grades), len(grades)) for k in keys]
        lines.append(f"| {variant} | {len(grades)} | " + " | ".join(cells)
                     + f" | {_pct(sum(all(g.values()) for g in grades), len(grades))} |")
    cells = [_pct(sum(g[k] for g in everything), len(everything)) for k in keys]
    lines.append(f"| **all** | {len(everything)} | " + " | ".join(cells)
                 + f" | {_pct(sum(all(g.values()) for g in everything), len(everything))} |")
    if misread:
        lines += ["", "Files not read fully right:", ""] + [f"- {m}" for m in misread[:20]]
    lines += harder

    total_questions = sum(sum(c.values()) for c in answering.values())
    lines += ["", "## Answering", "",
              f"{total_questions} questions over {len(asked)} reports.", "",
              f"Scorer: `{GRADER_VERSION}`. Read errors count as failed questions, not correct declines.", "",
              "| questions | asked | right | wrong | declined |", "|---|---|---|---|---|"]
    for tier, title in (("direct", "in the report's own words"), ("paraphrase", "reworded"),
                        ("unanswerable", "not answerable from the report")):
        total: Counter = Counter()
        for (_, t), counts in answering.items():
            if t == tier:
                total.update(counts)
        n = sum(total.values())
        lines.append(f"| {title} | {n} | {_pct(total['right'], n)} | {_pct(total['wrong'], n)} | "
                     f"{_pct(total['declined'], n)} |")
    lines += ["", "| outcome | count | share |", "|---|---|---|"]
    for label in DETAIL_GRADES:
        lines.append(f"| {label} | {detailed[label]} | {_pct(detailed[label], total_questions)} |")
    lines += ["", "| kind of report | asked | right | wrong | declined |", "|---|---|---|---|---|"]
    mark_held_out = len(chosen_families) > 1 and HELD_OUT_FAMILY in chosen_families
    for family in chosen_families:
        total = Counter()
        for (f, _), counts in answering.items():
            if f == family:
                total.update(counts)
        n = sum(total.values())
        name = f"{family} (held out)" if mark_held_out and family == HELD_OUT_FAMILY else family
        lines.append(f"| {name} | {n} | {_pct(total['right'], n)} | {_pct(total['wrong'], n)} | "
                     f"{_pct(total['declined'], n)} |")
    if seconds:
        lines += ["", f"Median time per question: {statistics.median(seconds):.2f} s "
                      f"(slowest {max(seconds):.2f} s)."]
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
