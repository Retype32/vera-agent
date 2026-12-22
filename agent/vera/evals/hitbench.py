"""Real published tables and questions other people wrote: RealHiTBench.

The made-up reports measure what their author thought of. RealHiTBench holds real
statistics tables with deep headings, and questions written against them by its
authors (Wu et al., 2025). It is licensed CC BY-NC 4.0, so nothing of it is kept in this
repository: `scripts/fetch-realhitbench.sh` puts a copy in a folder of your choice, and
this module reads that folder. The log quotes questions and answers, so keep it out of
the repository too.

Only questions of a kind Vera claims to answer are asked: looking up, counting, adding
up, comparing and ranking. Charts, summaries and forecasts are left out and counted.

The dataset's own scorer uses a language model as a judge. This one does not: an answer
is right when every value of the expected answer is in it, at the precision asked for,
and it gives no more rows than there are expected values. Some expected answers are
themselves mistaken, so the scores compare ways of answering and are no absolute mark.
"""

from __future__ import annotations

import json
import math
import random
import re
import statistics
import time
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from vera.agent import MAX_REPAIRS, Agent, Answer
from vera.core import CoreError
from vera.evals import _pct, arms
from vera.planner.base import Planner
from vera.report import Report, ingest_all
from vera.store import Store

#: The dataset's names for the kinds of question asked, and what they are called here.
KINDS = {"Value-Matching": "look up", "Counting": "count", "Calculation": "calculate",
         "Comparison": "compare", "Ranking": "rank"}


def load(folder: Path) -> tuple[list[dict[str, Any]], int]:
    """The questions of the kinds asked, and how many of other kinds were left out."""
    path = folder / "QA_final.json"
    if not path.exists():
        raise FileNotFoundError(f"{path} is not there. scripts/fetch-realhitbench.sh FOLDER downloads the dataset.")
    everything = json.loads(path.read_text(encoding="utf-8"))["queries"]
    asked = [q for q in everything if q.get("SubQType") in KINDS and str(q.get("ProcessedAnswer") or "").strip()]
    return asked, len(everything) - len(asked)


def _number(text: Any) -> tuple[Decimal, int] | None:
    """A printed number and how many decimals it shows."""
    cleaned = re.sub(r"[,$€£%\s]", "", str(text))
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        return None
    return (value, max(0, -value.as_tuple().exponent)) if value.is_finite() else None


def expected_parts(gold: str) -> list[str]:
    """'1955, 62,170' → ['1955', '62,170']: commas between values, not inside a number."""
    return [p.strip() for p in re.split(r",(?!\d{3}(?:\D|$))|;", gold) if p.strip()]


def _matches(cell: Any, wanted: str) -> bool:
    if cell is None:
        return False
    target, got = _number(wanted), _number(cell)
    if target is None or got is None:
        return re.sub(r"[\W_]+", " ", str(cell)).strip().casefold() == re.sub(r"[\W_]+", " ", wanted).strip().casefold()
    (value, places), found = target, got[0]
    close = Decimal(1).scaleb(-places) / 2 + Decimal("1e-9")
    # A share can be given as 0.23 or as 23%.
    scales = (1, 100) if "%" in wanted else (1,)
    return any(abs(found * s - value) <= close for s in scales)


def _name(text: str) -> set[str]:
    return set(re.findall(r"[^\W_]+", text.casefold()))


def grade(gold: str, answer: Answer) -> str:
    if answer.status != "answered":
        return "declined"
    parts = expected_parts(gold)
    if len(answer.compared) == 2 and len(parts) == 1 \
            and (_number(gold) is None or re.fullmatch(r"(?:19|20)\d\d", gold.strip())):
        # "Which is higher?": the answer names the winner, and only the winner may bear the name.
        wanted, (winner, loser) = _name(gold), map(_name, answer.compared)
        return "right" if wanted <= winner and not wanted <= loser else "wrong"
    cells = [c for row in answer.rows for c in row]
    found = all(any(_matches(c, p) for c in cells) for p in parts)
    return "right" if parts and found and not answer.truncated and len(answer.rows) <= max(1, len(parts)) else "wrong"


def interval(part: int, whole: int) -> str:
    """A 95% range for a share (Wilson): how far a sample this size can be trusted."""
    if not whole:
        return "—"
    z, p = 1.96, part / whole
    middle = (p + z * z / (2 * whole)) / (1 + z * z / whole)
    reach = z * math.sqrt(p * (1 - p) / whole + z * z / (4 * whole * whole)) / (1 + z * z / whole)
    return f"{100 * max(0.0, middle - reach):.0f}–{100 * min(1.0, middle + reach):.0f}%"


def sample(questions: list[dict[str, Any]], size: int | None, seed: int) -> list[dict[str, Any]]:
    """`size` questions, chosen by `seed` alone, so that every arm is asked the same ones."""
    if size is None or size >= len(questions):
        return questions
    return sorted(random.Random(seed).sample(questions, size), key=lambda q: q["id"])


def run_hitbench(planner: Planner, folder: Path, *, arm: str = "plan", size: int | None = None, seed: int = 7,
                 log: Path | None = None) -> str:
    """Ask `size` questions (all, if left out) about the tables in `folder`; return the results as Markdown."""
    if arm not in arms.ARMS:
        raise ValueError(f"Unknown eval arm '{arm}'. Valid arms: {', '.join(arms.ARMS)}.")
    chat = arms.extract_chat(planner)
    if arm in ("direct-sql", "direct-answer") and chat is None:
        raise ValueError(f"Evaluation arm '{arm}' requires a language model planner (--planner llm or auto).")
    every, left_out = load(folder)
    questions = sample(every, size, seed)
    store = Store()
    agent = Agent(store, planner, managerial=False, max_repairs=MAX_REPAIRS if arm == "plan" else 0)
    reports: dict[str, Report | None] = {}
    why: Counter = Counter()
    by_kind: dict[str, Counter] = defaultdict(Counter)
    seconds: list[float] = []
    handle = log.open("w", encoding="utf-8") if log else None
    try:
        for q in questions:
            name = q["FileName"]
            if name not in reports:
                reports[name] = _read(store, folder / "tables" / f"{name}.xlsx", why)
            report, kind = reports[name], KINDS[q["SubQType"]]
            if report is None:
                by_kind[kind]["unread"] += 1
                result, answer = "unread", None
            else:
                started = time.perf_counter()
                if arm == "direct-sql":
                    answer = arms.ask_direct_sql(store, report, q["Question"], chat)
                elif arm == "direct-answer":
                    answer = arms.ask_direct_answer(store, report, q["Question"], chat)
                else:
                    answer = agent.ask(report, q["Question"])
                seconds.append(time.perf_counter() - started)
                result = grade(str(q["ProcessedAnswer"]), answer)
                by_kind[kind][result] += 1
            if handle:
                handle.write(json.dumps({
                    "id": q["id"], "file": name, "kind": kind, "question": q["Question"], "arm": arm,
                    "expected": q["ProcessedAnswer"], "grade": result, "planner": planner.name,
                    "answer": answer.text if answer else None, "plan": answer.plan if answer else None,
                    "seconds": round(seconds[-1], 2) if answer else None}, ensure_ascii=False, default=str) + "\n")
                handle.flush()
    finally:
        if handle:
            handle.close()

    total: Counter = sum(by_kind.values(), Counter())
    n = len(questions)
    read = sum(1 for r in reports.values() if r)
    chosen = "every question of the kinds asked" if n == len(every) else f"a random {n} of {len(every)}, seed {seed}"
    lines = [
        f"# Real published tables — planner `{planner.name}`, arm `{arm}`", "",
        "[RealHiTBench](https://huggingface.co/datasets/spzy/RealHiTBench) "
        "([Wu et al., 2025](https://arxiv.org/abs/2506.13405), CC BY-NC 4.0). "
        f"{n} questions, {chosen}. {left_out} questions that ask for charts, summaries, forecasts or reasoning in "
        "several hops were left out. The scoring is Vera's own, by value and without a judge model.", "",
        f"Tables read: {read} of {len(reports)}." + (f" Not read: {'; '.join(f'{k} ({c})' for k, c in why.items())}."
                                                     if why else ""), "",
        "| kind | asked | right | wrong | declined | table not read |", "|---|---:|---:|---:|---:|---:|"]
    for kind, counts in [*sorted(by_kind.items()), ("**all**", total)]:
        asked = sum(counts.values())
        lines.append(f"| {kind} | {asked} | " + " | ".join(
            f"{counts[g]} ({_pct(counts[g], asked)})" for g in ("right", "wrong", "declined", "unread")) + " |")
    answered = total["right"] + total["wrong"]
    lines += ["", f"Of all questions, {interval(total['wrong'], n)} got a wrong answer and "
                  f"{interval(total['right'], n)} a right one (95% range)."]
    if answered:
        lines.append(f"Of the {answered} it answered, {_pct(total['right'], answered)} were right "
                     f"({interval(total['right'], answered)}).")
    if seconds:
        lines.append(f"Median time per question: {statistics.median(seconds):.2f} s.")
    return "\n".join(lines) + "\n"


def _read(store: Store, path: Path, why: Counter) -> Report | None:
    """The table on the sheet. Of several, the largest: the questions do not say which is meant."""
    try:
        return max(ingest_all(store, path, use_library=False), key=lambda r: r.rows)
    except (CoreError, OSError) as exc:
        text = str(exc)
        why["several tables that could not be told apart" if "more than one table" in text
            else "no table found" if "no table" in text or "no rows" in text else "file missing or damaged"] += 1
        return None
