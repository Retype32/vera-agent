"""One total, divided in several ways in the same table.

Below "Total crew" a published table lists men and women, then the occupations, then day
and night shifts. Every division adds up to the same total. A sum over all rows counts each
person once per division, and a ranking of all rows lets "Day shift" win the question about
occupations. The divisions are found by arithmetic: runs of neighbouring rows that each come
to the total the table prints. A sum then reads one of them. A ranking stays within the one
the question names, and when it names none the person is asked.
"""

from __future__ import annotations

import re
from copy import deepcopy
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from vera.blocks import blocks
from vera.coverage import PLAIN
from vera.report import Report
from vera.store import Store, plain, quote
from vera.totals import _RATE, MAX_PARTS, MAX_ROWS, InnerTotal, _adds_up, _selected, inner_totals

_BAND = re.compile(r"\b(?:years?|months?|under|over|older|younger)\b", re.IGNORECASE)
_Cells = list[Decimal | None]


@dataclass
class Cut:
    """One division of the total: neighbouring rows that come to it."""

    rows: list[int]
    labels: list[str]
    #: The rows of the cut and every row below them.
    members: set[int] = field(default_factory=set)
    #: Everything its rows say in words, row by row, for matching with the question.
    texts: list[str] = field(default_factory=list)
    #: The row of the total it comes to, when the table prints it as one.
    printed: int | None = None
    #: The parts of each inner total, by row.
    parts: dict[int, list[int]] = field(default_factory=dict)

    def within(self, chosen: set[int]) -> bool:
        """Are all its rows chosen, each as itself or by its parts?"""
        def held(row: int) -> bool:
            return row in chosen or bool(self.parts.get(row)) and all(held(p) for p in self.parts[row])
        return all(held(row) for row in self.rows)

    def shown(self) -> str:
        return ", ".join(label[:40] for label in self.labels[:3]) + (", …" if len(self.labels) > 3 else "")


def cuts(store: Store, report: Report, totals: list[InnerTotal]) -> list[Cut]:
    """The divisions of the table's total, in file order. Fewer than two mean an ordinary table."""
    columns = report.profile.columns
    measures = [c.name for c in columns if c.role == "measure" and c.type in ("int", "decimal")
                and not _RATE.search(f"{c.header} {c.name}")]
    labels = [c.name for c in sorted(columns, key=lambda c: -c.distinct) if c.type == "text" and c.role != "measure"]
    if not measures or not labels or not 3 <= report.rows <= MAX_ROWS:
        return []
    _, rows = store.query(f"SELECT {', '.join(map(quote, ['_row', *labels, *measures]))} "
                          f"FROM {quote(report.table)} ORDER BY _row")
    cut_at = 1 + len(labels)
    cells: dict[int, _Cells] = {r[0]: [None if v is None else Decimal(str(plain(v))) for v in r[cut_at:]] for r in rows}
    words = {r[0]: [str(v) for v in r[1:cut_at] if v not in (None, "")] for r in rows}
    below = {t.row: t.parts for t in totals}
    wholes: list[tuple[int | None, int | None, _Cells]] = [
        (None, t["row"], [Decimal(t["values"][m]) if m in t["values"] else None for m in measures])
        for t in report.layout["totals"] if not t["covers"]]
    wholes += [(t.row, None, cells[t.row]) for t in totals if t.several and t.row in cells]
    best: list[Cut] = []
    for own, printed, whole in wholes:
        inside = {p for row, parts in below.items() if row != own for p in parts}
        runs = _runs([r for r in cells if r != own and r not in inside], cells, whole)
        if len(runs) > len(best):
            best = [Cut(run, [(words[r] or [f"row {r}"])[0] for r in run], _below(run, below),
                        [" ".join(words[r]) for r in run], printed, below) for run in runs]
    return best


def _runs(nodes: list[int], cells: dict[int, _Cells], whole: _Cells) -> list[list[int]]:
    """Runs of neighbouring rows that come to `whole`, from the top down, none overlapping."""
    first = max((i for i, v in enumerate(whole) if v), key=lambda i: abs(whole[i] or 0), default=None)
    found: list[list[int]] = []
    at = 0
    while first is not None and at < len(nodes):
        target, running = whole[first] or Decimal(0), Decimal(0)
        for end in range(at, min(at + MAX_PARTS, len(nodes))):
            running += cells[nodes[end]][first] or 0
            if end > at and abs(running - target) * 200 <= abs(target) \
                    and _adds_up(whole, [cells[n] for n in nodes[at:end + 1]]):
                found.append(nodes[at:end + 1])
                at = end
                break
        at += 1
    return found


def _below(rows: list[int], parts: dict[int, list[int]]) -> set[int]:
    seen: set[int] = set()
    left = list(rows)
    while left:
        row = left.pop()
        if row not in seen:
            seen.add(row)
            left += parts.get(row, [])
    return seen


def one_cut(store: Store, report: Report, question: str, found: list[Cut], plan: dict[str, Any],
            ranking: bool) -> tuple[dict[str, Any], str | None, str | None]:
    """`plan` kept to one division of the total: the plan to run, a note, or what to ask back.

    Sums are looked at before inner totals are taken out, since the total itself may be a row.
    Rankings (`ranking`) come after, when "Men" no longer stands beside the ages of men.
    """
    if len(found) < 2:
        return plan, None, None
    changed, note = deepcopy(plan), None
    for at, step in enumerate(plan.get("steps") or []):
        measures = step.get("measures") or []
        adds = bool(measures) and all(m["fn"] == "sum" and not m.get("filter") for m in measures)
        ranks = bool(step.get("limit") and step.get("order_by"))
        if step.get("from") or ranks != ranking or not (ranks or (adds and not step.get("group_by"))):
            continue
        chosen = _selected(store, report, step)
        whole = [c for c in found if c.within(set(chosen))]
        rest = set(chosen).difference(*(c.members for c in whole))
        if ranks:
            if len(whole) < 2:
                continue
            kept = _named(question, whole)
            if kept is None:
                return plan, None, ("The rows divide the same total in several ways: "
                                    + "; ".join(c.shown() for c in whole[:4])
                                    + ". Ranked together they would not be compared fairly. "
                                      "Which of these do you mean?")
            note = (f"Ranked only {kept.shown()}. The table divides the same total in other ways too, and those rows "
                    "are left out.")
        else:
            if len(whole) < 2:
                continue
            if rest and step.get("filter"):
                return plan, None, ("These rows divide the same total in several ways: "
                                    + "; ".join(c.shown() for c in whole[:4])
                                    + ". Added together they would count the same thing more than once. "
                                      "Which of these do you mean?")
            kept = whole[0]
            note = (f"Added up only {kept.shown()}, which come to the total of the table. Its other rows divide the "
                    "same total again or are part of it.")
        changed["steps"][at]["filter"] = [*(step.get("filter") or []), {
            "col": "_row", "op": "in", "value": sorted(set(chosen) & kept.members)}]
    return (changed, note, None) if note else (plan, None, None)


def recheck(store: Store, report: Report) -> None:
    """Pass a printed total that every division of the table comes to, or its group of everybody.

    All rows together add up to several times that total, which looks like a report that
    contradicts itself. It is the opposite: the total is confirmed once per division.
    """
    failed = [c for c in report.profile.checks if not c.ok and c.kind in ("grand_total", "subtotal")]
    if not failed:
        return
    found = cuts(store, report, inner_totals(store, report))
    if not found or found[0].printed is None:
        return
    if len(found) < 2:
        everybody = [b for made in blocks(store, report) for b in made if b.everybody]
        if not any(b.head_row == found[0].printed and b.rows & found[0].members for b in everybody):
            return
    for check in failed:
        if check.subject.endswith(f"(row {found[0].printed})"):
            check.ok = True
            groups = "1 group" if len(found) == 1 else f"{len(found)} groups"
            # Without the names: the connector passes this on, and names are cells of the report.
            check.detail = f"{groups} of rows below come to it"


def _named(question: str, found: list[Cut]) -> Cut | None:
    """The one division whose rows bear a word of the question ("occupation", "age")."""
    asked = [w for w in re.findall(r"[^\W\d_]+", question.lower()) if len(w) >= 4 and w not in PLAIN]
    tests = [re.compile(rf"\b{re.escape(w[:max(4, len(w) - 2)])}", re.IGNORECASE) for w in asked]
    if re.search(r"\bage[ds]?\b", question, re.IGNORECASE):
        tests.insert(0, _BAND)
    named = []
    for test in tests:
        shares = [sum(bool(test.search(t)) for t in c.texts) / len(c.texts) for c in found]
        if test is _BAND:
            # "Boys and men from 4 years" and "Girls and women from 4 years" are not told apart by age.
            shares = [share if len({tuple(re.findall(r"\d+", t)) for t in c.texts}) > 1 else 0
                      for c, share in zip(found, shares, strict=True)]
        fits = [c for c, share in zip(found, shares, strict=True) if share >= 0.5]
        if len(fits) == 1 and sum(share > 0 for share in shares) == 1:
            named.append(fits[0])
    return named[0] if named and all(c is named[0] for c in named) else None
