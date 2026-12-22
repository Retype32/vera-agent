"""\"How many gadgets?\": rows about gadgets, or gadgets? One word can mean two figures.

In a report with a column of units, 14 orders may hold 135 gadgets. "How many gadgets
did we ship?" asks for one of the two, and a planner that counts rows gives the other
without a sign that anything is off. The check here is on the plan, so it holds for the
rules and for a language model alike: when the question counts things, the report has a
column of how many, and the plan only counts rows, the person is asked which they mean.
"""

from __future__ import annotations

import re
from typing import Any

from vera.profile import ColumnProfile
from vera.report import Report

#: Words that name a column saying how many things a row is about.
QUANTITY_WORDS = {"unit", "units", "quantity", "quantities", "qty", "piece", "pieces", "pcs", "items", "copies",
                  "ποσότητα", "ποσοτητα", "μονάδες", "μοναδες", "τεμάχια", "τεμαχια"}
#: "Unit price" is not a quantity.
_MONEY_WORDS = {"price", "cost", "rate", "value", "amount", "total", "revenue", "sales", "fee", "τιμή", "τιμη"}
_THINGS = {"item", "items", "product", "products", "goods", "things", "pieces", "articles", "copies"}
_HOW_MANY = re.compile(r"\b(?:how many|number of|count of|count)\s+(?:of\s+)?(?:the\s+|our\s+|different\s+)?(.+)")


def quantities(report: Report) -> list[ColumnProfile]:
    """The columns that say how many things each row is about."""
    found = []
    for column in report.profile.columns:
        words = set(re.findall(r"[^\W_]+", f"{column.name} {column.label}".lower().replace("_", " ")))
        if column.role == "measure" and words & QUANTITY_WORDS and not words & _MONEY_WORDS:
            found.append(column)
    return found


def _starts_with(text: str, phrase: str) -> bool:
    return bool(phrase) and re.match(rf"{re.escape(phrase)}(?:e?s)?(?!\w)", text) is not None


def _final_step(plan: dict[str, Any]) -> dict[str, Any]:
    steps = plan.get("steps") or [{}]
    return next((s for s in steps if s.get("id") == plan.get("answer")), steps[-1])


def rows_or_things(question: str, plan: dict[str, Any], report: Report) -> str | None:
    """What to ask back when `plan` counts rows and the question may be about things; else None."""
    asked = _HOW_MANY.search(question.lower())
    if not asked:
        return None
    columns = quantities(report)
    measures = _final_step(plan).get("measures") or []
    if not columns or not any(m.get("fn") == "count" for m in measures) \
            or any(m.get("col") in {c.name for c in columns} and m.get("fn") == "sum" for m in measures):
        return None
    counted, row = asked.group(1), report.profile.row_label.lower()
    if _starts_with(counted, row):
        return None
    thing = next((str(v) for c in report.profile.columns if c.role == "dimension" for v in c.values or []
                  if _starts_with(counted, str(v).lower())), None)
    if thing is None and not any(_starts_with(counted, w) for w in _THINGS) \
            and not any(_starts_with(counted, (c.label or c.name).lower()) for c in columns):
        return None
    about = f" for {thing}" if thing else ""
    names = " or ".join(f'"total {(c.label or c.name).lower()}{about}"' for c in columns[:3])
    return (f"That could mean two figures: how many {row}s there are{about}, or how many things they add up to. "
            f'Ask for "how many {row}s{about}" or for {names}.')
