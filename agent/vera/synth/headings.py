"""Made-up reports whose heading is easy to read wrongly.

Kept apart from the other layouts because each one stands for one mistake the reader once
made: a heading cut short at a row with a single word, details above the table joined to
its names, and age bands taken for amounts.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from decimal import Decimal
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from vera.synth import Truth

VARIANTS = ("merged_down", "key_box", "bands")

_BANDS = ("Under 5", "5–9", "10–14", "15–19")

#: The cells, the header's 1-based row, and the merged blocks (first row, first column, last row, last column).
Drawn = tuple[list[list[Any]], int, list[tuple[int, int, int, int]]]


def draw(t: Truth, variant: str) -> tuple[Truth, Drawn]:
    """`t` reshaped for the layout, and how the sheet prints it."""
    return {"merged_down": _merged_down, "key_box": _key_box, "bands": _bands}[variant](t)


def _body(t: Truth) -> list[list[Any]]:
    return [[r[c.header] for c in t.columns] for r in t.rows]


def _merged_down(t: Truth) -> tuple[Truth, Drawn]:
    """Labels merged over three rows. The middle row holds one word, under one of two groups."""
    from vera.synth import Question, _two_periods

    t = _two_periods(t)
    names = {c.header: c.header.replace("This Year ", "This Year Forecast ") for c in t.columns}
    columns = [replace(c, header=names[c.header]) for c in t.columns]
    rows = [{names[h]: v for h, v in r.items()} for r in t.rows]
    questions = [Question(q.text.replace("this year", "this year forecast"), q.tier, q.kind, q.gold)
                 for q in t.questions]
    t = replace(t, columns=columns, rows=rows, questions=questions)
    kept = [c.header for c in columns if not c.totalled]
    own = [c.header.removeprefix("Last Year ") for c in columns if c.header.startswith("Last Year ")]
    n, blank = len(kept), [None] * len(kept)
    grid = [[*kept, "This Year", None, "Last Year", None], [*blank, "Forecast", None, None, None], blank + own * 2]
    merges = [(1, c, 3, c) for c in range(1, n + 1)]
    merges += [(1, n + 1, 1, n + 2), (2, n + 1, 2, n + 2), (1, n + 3, 2, n + 4)]
    return t, (grid + _body(t), 3, merges)


def _key_box(t: Truth) -> tuple[Truth, Drawn]:
    """Who made the report and for which days, in merged boxes right on top of the names."""
    width = len(t.columns)
    gap = [None] * (width - 3)
    grid = [["Prepared for:", *gap, "Period:", None], ["Head office", *gap, "First week", None],
            [c.header for c in t.columns]]
    return t, (grid + _body(t), 3, [(r, width - 1, r, width) for r in (1, 2)])


def _bands(t: Truth) -> tuple[Truth, Drawn]:
    """One line per group, with a column for each age band."""
    from vera.synth import Col, Question

    amount = next(c for c in t.columns if c.totalled)
    sums: dict[str, dict[str, Decimal]] = defaultdict(lambda: dict.fromkeys(_BANDS, Decimal(0)))
    for i, r in enumerate(t.rows):
        sums[r[t.group]][_BANDS[i % 4]] += Decimal(str(r[amount.header]))
    rows = [{t.group: group} | line for group, line in sums.items()]
    columns = [Col(t.group, "text"), *(Col(b, "decimal", True) for b in _BANDS)]
    questions = [Question("What is the total under 5?", "direct", "scalar", sum(r["Under 5"] for r in rows))]
    t = replace(t, columns=columns, rows=rows, questions=questions, row_label="line")
    return t, ([[c.header for c in columns], *_body(t)], 1, [])
