"""A sum of some of the rows cannot come to more than the total the table prints.

Where no arithmetic shows that two groups overlap ("under 30", "has a locker"), their sum can
still give it away: it is larger than the whole. The plan then counts something twice.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from vera.report import Report
from vera.store import Store, plain, quote
from vera.totals import _RATE, _selected

#: How far above the total a sum may be, for rounding.
ROOM = Decimal("1.01")


def more_than_all(plan: dict[str, Any], report: Report, store: Store) -> dict[str, str] | None:
    """A single sum over rows that is larger than the printed total of its column."""
    totals = [t for t in report.layout["totals"] if not t["covers"]]
    for step in plan["steps"] if totals else []:
        if step.get("from") or step.get("group_by"):
            continue
        for measure in step.get("measures") or []:
            column = report.profile.column(measure.get("col") or "")
            printed = [Decimal(t["values"][column.name]) for t in totals if column and column.name in t["values"]]
            if measure["fn"] != "sum" or not printed or max(printed) <= 0 \
                    or _RATE.search(f"{column.header} {column.name}") \
                    or column.min is None or Decimal(str(column.min)) < 0:
                continue
            conditions = [*(step.get("filter") or []), *(measure.get("filter") or [])]
            chosen = _selected(store, report, {"filter": conditions})
            # Over all rows a mismatch may be a wrong total, which is said beside the answer instead.
            if len(chosen) < 2 or not any(f["col"] != "_row" for f in conditions):
                continue
            _, rows = store.query(f"SELECT _row, {quote(column.name)} FROM {quote(report.table)}")
            added = sum((Decimal(str(plain(v))) for n, v in rows if n in chosen and v is not None), Decimal(0))
            if added > max(printed) * ROOM:
                return {"code": "more_than_all", "at": "question", "message": (
                    f"The rows chosen add up to {added:,f} in {column.name}, more than the total the report prints, "
                    f"{max(printed):,f}. They overlap, so some are counted twice. Choose the one row that fits the "
                    "question, or reply cannot_answer if no row does.")}
    return None


def overlapping(plan: dict[str, Any], report: Report, store: Store) -> str | None:
    """What to ask back when all rows are added up and the report's own total says that they overlap.

    A person who takes two courses stands in two rows and once in the total. Then the rows come to
    more than the total in every column. A total that is merely printed wrong is off in one or two.
    """
    for step in plan["steps"]:
        sums = [m for m in step.get("measures") or [] if m["fn"] == "sum" and not m.get("filter")]
        if step.get("from") or step.get("group_by") or not sums:
            continue
        chosen = set(_selected(store, report, step))
        for total in report.layout["totals"]:
            first, last = total["covers"] or (0, 10 ** 9)
            columns = [c for c in report.profile.columns if c.name in total["values"] and c.role == "measure"
                       and c.type in ("int", "decimal") and not _RATE.search(f"{c.header} {c.name}")]
            if len(columns) < 3 or len(chosen) < 2 or not all(first <= n <= last for n in chosen):
                continue
            names = ", ".join(quote(c.name) for c in columns)
            _, rows = store.query(f"SELECT _row, {names} FROM {quote(report.table)}")
            if {r[0] for r in rows if first <= r[0] <= last} != chosen:
                continue
            added = {c.name: sum((Decimal(str(plain(r[i]))) for r in rows if r[0] in chosen and r[i] is not None),
                                 Decimal(0)) for i, c in enumerate(columns, start=1)}
            printed = {c.name: Decimal(total["values"][c.name]) for c in columns}
            asked = next((m["col"] for m in sums if m["col"] in added), None)
            if asked and all(0 < printed[n] * ROOM < added[n] for n in added):
                return (f"The rows add up to {added[asked]:,f}, but \"{total['label']}\" (row {total['row']}) prints "
                        f"{printed[asked]:,f}, and it is lower in every column. So the rows overlap and the same thing "
                        "is counted in several of them. Do you mean the printed total, or one of the rows?")
    return None
