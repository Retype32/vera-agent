"""One level at a time: rows of one name that stand once for the whole and again for its parts.

A published table lists its age bands for everybody, then for men, then for women. "18 to 44
years" is then in it three times, and the first is the sum of the other two. `vera.totals`
finds a row that adds up its neighbours; these are blocks apart. Added together they count
every person twice, and nothing in the rows themselves says so. The figures do: when the
same row of one block is the sum of its namesakes in two or more other blocks, name after
name and column after column, that block is the whole.
"""

from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from decimal import Decimal
from typing import Any

from vera.report import Report
from vera.store import Store, plain, quote
from vera.totals import _RATE, MAX_ROWS, SMALL, InnerTotal, _list, _selected

#: Times a name may be repeated, and the most blocks that make up a whole.
MAX_REPEATS, MAX_BLOCKS = 40, 6
#: Figures that must come out right before a block counts as the whole of others.
ENOUGH = 3


def cross_totals(store: Store, report: Report) -> dict[int, InnerTotal]:
    """The rows that are the sum of rows of the same name further away, by row number."""
    columns = report.profile.columns
    measures = [c.name for c in columns if c.role == "measure" and c.type in ("int", "decimal")
                and not _RATE.search(f"{c.header} {c.name}")]
    labels = sorted((c for c in columns if c.type == "text" and c.role != "measure"), key=lambda c: -c.distinct)
    if not measures or not labels or not 3 <= report.rows <= MAX_ROWS:
        return {}
    _, rows = store.query(f"SELECT {', '.join(map(quote, ['_row', labels[0].name, *measures]))} "
                          f"FROM {quote(report.table)} ORDER BY _row")
    named: dict[str, list[int]] = defaultdict(list)
    cells: dict[int, list[Decimal | None]] = {}
    for number, name, *values in rows:
        if name not in (None, ""):
            named[str(name).strip()].append(number)
            cells[number] = [None if v is None else Decimal(str(plain(v))) for v in values]
    repeated = {n: at for n, at in named.items() if 3 <= len(at) <= MAX_REPEATS}
    # Names repeated equally often mostly stand in the same blocks, so they are judged together first.
    alike: dict[int, list[str]] = defaultdict(list)
    for name, at in repeated.items():
        alike[len(at)].append(name)
    found: dict[int, InnerTotal] = {}
    for times, names in alike.items():
        for whole in range(times):
            for size in range(2, min(MAX_BLOCKS, times - 1) + 1):
                for start in (whole + 1, whole - size):
                    if start < 0 or start + size > times:
                        continue
                    parts = {n: repeated[n][start:start + size] for n in names}
                    sums = {n: (cells[repeated[n][whole]], [cells[p] for p in parts[n]]) for n in names}
                    together = _all_add_up(list(sums.values()))
                    for n in names:
                        row = repeated[n][whole]
                        if together or _all_add_up([sums[n]]):
                            found.setdefault(row, InnerTotal(row, n, parts[n]))
    return found


def _all_add_up(sums: list[tuple[list[Decimal | None], list[list[Decimal | None]]]]) -> bool:
    """Whether every whole is the sum of its parts in every column, and enough figures show it."""
    right = 0
    for whole, parts in sums:
        for i, value in enumerate(whole):
            given = [p[i] for p in parts]
            if value is None or any(v is None for v in given):
                continue
            places = max(0, min((-v.normalize().as_tuple().exponent for v in (value, *given) if v), default=0))
            difference = abs(sum(given, Decimal(0)) - value)
            if difference > min(len(parts) + 1, 4) * Decimal("0.5") * Decimal(1).scaleb(-places):
                return False
            right += abs(value) >= SMALL and sum(1 for v in given if v) >= 2 and difference * 200 <= abs(value)
    return right >= ENOUGH


def one_level(store: Store, report: Report, wholes: dict[int, InnerTotal],
              plan: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
    """`plan` with the parts left out wherever it adds them to their whole, and a note saying so."""
    if not wholes:
        return plan, None
    changed = deepcopy(plan)
    kept: dict[int, InnerTotal] = {}
    for at, step in enumerate(plan.get("steps") or []):
        measures = step.get("measures") or []
        if step.get("from") or not measures or any(m["fn"] not in ("sum", "avg") or m.get("filter") for m in measures):
            continue
        chosen = _selected(store, report, step)
        out: set[int] = set()
        for row, whole in wholes.items():
            beside = {p for p in whole.parts if row in chosen and chosen.get(p) == chosen[row]}
            if beside:
                out |= beside
                kept[row] = whole
        if out:
            changed["steps"][at]["filter"] = [*(step.get("filter") or []),
                                              {"col": "_row", "op": "in", "value": sorted(set(chosen) - out)}]
    # A whole that is itself part of a larger one was left out with the rest.
    dropped = {p for whole in kept.values() for p in whole.parts}
    top = [kept[row] for row in sorted(kept) if row not in dropped]
    if not top:
        return plan, None
    return changed, (f"Read once, from the rows for the whole: {_list(top)}. Rows of the same name further away "
                     "are parts of them.")
