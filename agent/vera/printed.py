"""Reading one printed value from a column of text.

Most questions about a published table ask for one figure that is already there. A model still
writes them as a sum, which is harmless while the conditions fit one row. But the column may hold
text, because a few of its cells say "n/a" or carry a mark. Nothing can be added up then, and the
checker rightly refuses. One cell can still be read, and that is what was asked for.

A model asked for "the part that is short by 3" also tends to stop at one row. When two parts are
short by 3, the second is then left out without a word, so a limit nobody asked for is dropped.
"""

from __future__ import annotations

import re
from typing import Any

from vera.report import Report
from vera.store import Store, quote
from vera.totals import _selected

_READABLE = ("sum", "avg", "min", "max")
#: Words that ask for some of the rows that fit, and not for each of them.
_SOME = re.compile(r"\b(?:first|top|last|any|one|example|sample|single|latest|earliest|up to|at most)\b",
                   re.IGNORECASE)


def figures_only(plan: dict[str, Any]) -> dict[str, Any] | None:
    """The step of a plan that is nothing but figures over some rows of the report."""
    steps = plan.get("steps") or []
    if len(steps) != 1 or any(steps[0].get(k) for k in ("from", "group_by", "compute", "select")) \
            or not steps[0].get("measures") or any(m.get("filter") for m in steps[0]["measures"]):
        return None
    return steps[0]


def as_printed(plan: dict[str, Any], report: Report, store: Store) -> dict[str, Any] | None:
    """`plan` as a reading of its cells, when it adds up a column of text over a single row."""
    step = figures_only(plan)
    if step is None or not step.get("filter"):
        return None
    columns = [report.profile.column(m.get("col") or "") for m in step["measures"]]
    if any(c is None for c in columns) or any(m.get("fn") not in _READABLE for m in step["measures"]) \
            or not any(c.type == "text" for c in columns):
        return None
    rows = _selected(store, report, step)
    if len(rows) != 1:
        return None
    names = list(dict.fromkeys(c.name for c in columns))
    _, cells = store.query(f"SELECT {', '.join(map(quote, names))} FROM {quote(report.table)} WHERE _row = ?",
                           [next(iter(rows))])
    if not all(re.search(r"\d", str(cell)) for cell in cells[0]):
        return None
    return {"steps": [{"id": step["id"], "filter": step["filter"], "select": names}], "answer": step["id"]}


def every_match(question: str, plan: dict[str, Any]) -> dict[str, Any]:
    """`plan` without a limit on an unordered list, unless the question asks for some rows only."""
    steps = plan.get("steps") or []
    step = steps[-1] if steps else {}
    limit = step.get("limit")
    if not limit or not step.get("select") or not step.get("filter") or step.get("order_by") \
            or plan.get("answer") not in (None, step.get("id")) \
            or _SOME.search(question) or re.search(rf"(?<!\d){limit}(?!\d)", question):
        return plan
    return {**plan, "steps": [*steps[:-1], {k: v for k, v in step.items() if k != "limit"}]}
