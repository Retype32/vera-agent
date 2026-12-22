"""Which of several rows with the same name a question is about.

A published table often gives everybody first, and then the same rows again for each part: for
men, for women, for each region. A question names the row and not the part, and the plan adds up
every row of that name, which counts everybody twice. When one of those rows is plainly the
whole, by the name of its section or because the rows after it add up to it, that row is the
answer. When none is, adding them up is no answer either, and the person is asked.
"""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any

from vera.coverage import PLAIN, _repeated, _words
from vera.printed import figures_only
from vera.report import Report
from vera.store import Store, plain, quote
from vera.totals import _RATE, _TOTAL, _adds_up, _selected

#: Words that ask for several rows together, and not only for a figure that is called a total.
_TOGETHER = re.compile(r"\b(?:sum|combined|altogether|all|across|average|mean|together|both|every|each)\b",
                       re.IGNORECASE)
#: Parts that a table seldom names in the rows themselves. A question that gives one does not want the whole.
_PARTS = frozenset("""men man male males boys women woman female females girls white black asian hispanic latino
urban rural""".split())


def one_of_like_named(question: str, plan: dict[str, Any], report: Report,
                      store: Store) -> tuple[dict[str, Any], str | None, str | None]:
    """`plan` narrowed to the row for the whole: the plan to run, a note, or what to ask back."""
    step = figures_only(plan)
    if step is None or any(m["fn"] != "sum" for m in step["measures"]) or not step.get("filter"):
        return plan, None, None
    rows = sorted(_selected(store, report, step))
    if not 2 <= len(rows) <= 60:
        return plan, None, None
    named = _in_total_section(question, rows, report, store)
    row = named[0] if named else None
    if row is None:
        unnamed = _repeated(step["filter"], report, store)
        if unnamed is None:
            return plan, None, None
        if not _words(question) & _PARTS:
            row = _followed_by_parts(rows, report, store)
        if row is None:
            return plan, None, None if _TOGETHER.search(question) else unnamed
    where = f"{named[1]} (row {row})" if named else f"row {row}"
    narrowed = {**step, "filter": [*step["filter"], {"col": "_row", "op": "eq", "value": row}]}
    others = ", ".join(str(r) for r in rows[:6] if r != row) + (", …" if len(rows) > 6 else "")
    return ({**plan, "steps": [narrowed]},
            f"Read from {where}, which is for the whole. Row {others} has the same name and is for a part of it.",
            None)


def _in_total_section(question: str, rows: list[int], report: Report, store: Store) -> tuple[int, str] | None:
    """The row under a heading such as "Total", with that heading, when only the heading tells the rows apart."""
    texts = [c.name for c in report.profile.columns if c.type == "text" and c.role != "measure"]
    if len(texts) < 2:
        return None
    _, found = store.query(f"SELECT _row, {', '.join(map(quote, texts))} FROM {quote(report.table)}")
    chosen = [row for row in found if row[0] in rows]
    differ = [i for i in range(1, len(texts) + 1) if len({row[i] for row in chosen}) > 1]
    if len(differ) != 1:
        return None
    headings = {row[0]: str(row[differ[0]] or "").strip() for row in chosen}
    whole = [n for n, heading in headings.items() if _TOTAL.match(heading)]
    if len(whole) != 1:
        return None
    parts = [n for n in rows if n != whole[0]]
    asked = _words(question)
    if asked & _PARTS or any((_words(headings[n]) - PLAIN - _words(headings[whole[0]])) & asked for n in parts):
        return None  # The question names one of the parts, and the plan does not.
    first, rest = _amounts([whole[0], *parts], report, store)
    return (whole[0], headings[whole[0]]) if first and _none_larger(first, rest) else None


def _followed_by_parts(rows: list[int], report: Report, store: Store) -> int | None:
    """The first of `rows`, when the next ones add up to it in the amounts and none is larger."""
    first, rest = _amounts(rows, report, store)
    if len(rest) < 2 or not first or not _none_larger(first, rest):
        return None
    return rows[0] if any(_adds_up(first, rest[:k]) for k in range(2, len(rest) + 1)) else None


def _amounts(rows: list[int], report: Report, store: Store) -> tuple[list[Decimal | None], list[list[Decimal | None]]]:
    """What can be added up in the first of `rows`, and in the others."""
    names = [c.name for c in report.profile.columns
             if c.role == "measure" and c.type in ("int", "decimal") and not _RATE.search(f"{c.header} {c.name}")]
    if not names:
        return [], []
    _, found = store.query(f"SELECT _row, {', '.join(map(quote, names))} FROM {quote(report.table)}")
    cells = {row[0]: [None if v is None else Decimal(str(plain(v))) for v in row[1:]] for row in found}
    return cells[rows[0]], [cells[n] for n in rows[1:]]


def _none_larger(whole: list[Decimal | None], parts: list[list[Decimal | None]]) -> bool:
    return not any(v is not None and w is not None and v > w
                   for part in parts for v, w in zip(part, whole, strict=True))
