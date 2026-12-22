"""Totals that sit among the rows of a report, and keeping them out of sums and rankings.

Published tables often print "England" in the same column as its regions, or "Total"
as one more group beside "Men" and "Women". Read as rows they are correct. Added up
with their parts they count everything twice, and ranked against them they always win.
On real tables this was the most misleading kind of wrong answer: a true figure from
the file, given for the wrong thing.

A total is found in two ways: by arithmetic, when a row equals the sum of the rows next
to it in every amount or in at least two of them; and by its name, when that is "Total".
"""

from __future__ import annotations

import re
from copy import deepcopy
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from vera import core
from vera.report import Report
from vera.store import Store, plain, quote

#: Rows searched, and the most parts a total found by arithmetic may have.
MAX_ROWS, MAX_PARTS = 2000, 80
#: Rows left out by name in one plan; beyond this the person is asked.
MAX_LEFT_OUT = 25
#: Amounts under this are too small for a sum to mean anything.
SMALL = 20
_TOTAL = re.compile(r"\W*(?:grand |sub-?)?totals?\d*\W*(?:$|[,:(]|\b(?:of|for|all)\b)|(?:overall|σύνολο|συνολο)\W*$",
                    re.IGNORECASE)

#: Shares, rates and averages do not add up, so they say nothing about a row being a total.
_RATE = re.compile(r"%|percent|(?:^|[\W_])(?:rate|ratio|share|average|mean|median|price|index)(?:$|[\W_])",
                   re.IGNORECASE)


@dataclass
class InnerTotal:
    row: int
    label: str
    #: The rows it adds up, when arithmetic shows them. A total known by name alone has none.
    parts: list[int] = field(default_factory=list)
    #: More than one set of rows adds up to it (by sex, then by age).
    several: bool = False


def _adds_up(total: list[Decimal | None], parts: list[list[Decimal | None]]) -> bool:
    """Whether the parts come to the total in every amount it gives, allowing for printed rounding."""
    matched, missed, unsure, exact = 0, 0, 0, True
    given = [i for i, value in enumerate(total) if value is not None]
    for i in given:
        value, cells = total[i], [p[i] for p in parts]
        if any(c is None for c in cells) or (value == 0 and not any(cells)):
            continue
        # At least two parts have to matter, or a row would "add up" to its own copy.
        if sum(1 for c in cells if c) < 2:
            return False
        places = max(0, min(-v.normalize().as_tuple().exponent for v in (value, *cells) if v))
        difference = abs(sum(cells, Decimal(0)) - value)
        # Rounded figures may miss by a unit or two of the last digit, and only if large beside it.
        # The coarsest figure sets the unit: tables print large numbers whole and small ones not.
        if difference > min(len(parts), 4) * Decimal("0.5") * Decimal(1).scaleb(-places):
            missed += 1
            continue
        if difference * 200 > abs(value):
            # 8 beside 5 and 4: rounding explains it, but so does chance. It speaks neither way.
            unsure += 1
            continue
        exact &= not difference
        matched += abs(value) >= SMALL
    # Small numbers add up by chance; so does a single column, unless it does so exactly over several rows.
    if unsure > 2 * matched:
        return False
    if missed:
        # A total may be printed wrong, or stand over a column that does not add up.
        return matched >= 3 and matched >= 3 * missed
    return matched >= 2 or (matched == len(given) == 1 and exact and len(parts) >= 3
                            and abs(total[given[0]]) >= 5 * SMALL)


def inner_totals(store: Store, report: Report) -> list[InnerTotal]:
    """The rows of `report` that are totals of other rows, in file order."""
    columns = report.profile.columns
    measures = [c for c in columns if c.role == "measure" and c.type in ("int", "decimal")
                and not _RATE.search(f"{c.header} {c.name}")]
    # The column that tells most rows apart comes first: it names a row best.
    labels = [c for c in sorted(columns, key=lambda c: -c.distinct)
              if c.role in ("dimension", "id", "text") and c.type == "text"]
    if not measures or not labels or report.rows < 3:
        return []
    names = ["_row", *(c.name for c in labels), *(c.name for c in measures)]
    _, rows = store.query(f"SELECT {', '.join(quote(n) for n in names)} FROM {quote(report.table)} ORDER BY _row")
    cut = 1 + len(labels)
    found: dict[int, InnerTotal] = {}
    for row in rows:
        named = next((str(v).strip() for v in row[1:cut] if v is not None and _TOTAL.match(str(v).strip())), None)
        if named:
            found[row[0]] = InnerTotal(row[0], named)
    if len(rows) <= MAX_ROWS:
        cells = {row[0]: [None if v is None else Decimal(str(plain(v))) for v in row[cut:]] for row in rows}
        label = {row[0]: next((str(v) for v in row[1:cut] if v is not None), f"row {row[0]}")
                 for row in rows}
        order = [row[0] for row in rows]
        for upwards in (False, True):
            _by_arithmetic(order[::-1] if upwards else order, cells, label, found)
    return [found[n] for n in sorted(found)]


def _by_arithmetic(order: list[int], cells: dict[int, list[Decimal | None]], label: dict[int, str],
                   found: dict[int, InnerTotal]) -> None:
    """Totals followed by their parts, from the innermost out, so that a total of totals is seen too."""
    nodes: list[int] = []  # what follows, nearest last, with parts folded into their total
    for row in reversed(order):
        sets = 0
        while nodes:
            size = next((k for k in _sizes(row, nodes, cells)
                         if _adds_up(cells[row], [cells[n] for n in nodes[-k:]])), None)
            if size is None:
                break
            parts = nodes[-size:]
            del nodes[-size:]
            sets += 1
            total = found.setdefault(row, InnerTotal(row, label[row]))
            if not total.parts:
                total.parts = sorted(parts)
            elif total.parts != sorted(parts):
                total.several = True
        nodes.append(row)


def _sizes(row: int, nodes: list[int], cells: dict[int, list[Decimal | None]]) -> list[int]:
    """How many of the nearest `nodes` could add up to `row`, going by its largest amount alone."""
    first = max((i for i, v in enumerate(cells[row]) if v), key=lambda i: abs(cells[row][i]), default=None)
    if first is None:
        return []
    value, running, fits = cells[row][first], Decimal(0), []
    for size, node in enumerate(reversed(nodes[-MAX_PARTS:]), start=1):
        running += cells[node][first] or 0
        if size > 1 and abs(running - value) * 200 <= abs(value):
            fits.append(size)
    return fits


def keep_apart(store: Store, report: Report, totals: list[InnerTotal],
               plan: dict[str, Any]) -> tuple[dict[str, Any], str | None, str | None]:
    """`plan` with totals kept out where they would mislead: the plan to run, a note, or what to ask back."""
    if not totals:
        return plan, None, None
    steps = plan.get("steps") or []
    ranked = any(s.get("limit") and s.get("order_by") for s in steps)
    changed = deepcopy(plan)
    left_out: dict[int, InnerTotal] = {}
    read_from: list[InnerTotal] = []
    for at, step in enumerate(steps):
        measures = [m for m in step.get("measures") or [] if m["fn"] != "min" and not m.get("filter")]
        if step.get("from") or not (measures or (ranked and not step.get("measures"))):
            continue
        chosen = _selected(store, report, step)
        inside = [t for t in totals if t.row in chosen and
                  (set(t.parts) & set(chosen) if t.parts else len(chosen) > 1)]
        # Everything chosen is a total ("Total, working" and "Total, retired"): nothing is mixed.
        if not inside or all(n in {t.row for t in totals} for n in chosen):
            continue
        if not ranked:
            inside = [t for t in inside if any(chosen[n] == chosen[t.row] for n in (t.parts or chosen)
                                               if n != t.row and n in chosen)]
            if not inside:
                continue
            unsure = [t for t in inside if not t.parts or t.several or not set(t.parts) <= set(chosen)]
            if unsure and not step.get("group_by") and all(m["fn"] == "sum" for m in measures) \
                    and not any(t.parts for t in unsure):
                # "Total", "Men" and "Women" each give the figure, and the question names none of
                # them: the total is the whole that was asked for.
                changed["steps"][at]["filter"] = [*(step.get("filter") or []),
                                                  {"col": "_row", "op": "in", "value": sorted(t.row for t in unsure)}]
                read_from += unsure
                continue
            if unsure and any(m["fn"] != "max" for m in measures):
                return plan, None, _ask(unsure)
        if len(inside) > MAX_LEFT_OUT:
            return plan, None, _ask(inside)
        left_out |= {t.row: t for t in inside}
        changed["steps"][at]["filter"] = [*(step.get("filter") or []),
                                          *({"col": "_row", "op": "ne", "value": t.row} for t in inside)]
    notes = []
    if read_from:
        notes.append(f"Read from the total the report prints: {_list(read_from)}. The other rows are parts of it.")
    if left_out:
        notes.append(f"Left out, because they are totals of other rows: {_list(list(left_out.values()))}.")
    return (changed, " ".join(notes), None) if notes else (plan, None, None)


def whole_among(store: Store, report: Report, plan: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
    """`plan` without the row that is the sum of all the others it adds up, and a note saying so.

    A table may list its years first and all the quarters after them. The year is then nowhere near
    its parts, and only the rows a question picks out show that one of them is the whole.
    """
    changed = deepcopy(plan)
    notes = []
    for at, step in enumerate(plan.get("steps") or []):
        measures = step.get("measures") or []
        columns = list(dict.fromkeys(m["col"] for m in measures if m["fn"] == "sum" and not m.get("filter")))
        if step.get("from") or not columns or len(columns) != len(measures):
            continue
        chosen = _selected(store, report, step)
        if not 4 <= len(chosen) <= MAX_ROWS:
            continue
        labels = [c.name for c in report.profile.columns if c.role != "measure"]
        _, rows = store.query(f"SELECT _row, {', '.join(map(quote, [*columns, *labels]))} FROM {quote(report.table)}")
        groups: dict[tuple, list[tuple]] = {}
        for row in rows:
            if row[0] in chosen:
                groups.setdefault(chosen[row[0]], []).append(row)
        wholes = [w for members in groups.values() if (w := _whole(members, len(columns))) is not None]
        if not wholes or len(wholes) > MAX_LEFT_OUT:
            continue
        single = not step.get("group_by")
        condition = [{"col": "_row", "op": "eq", "value": wholes[0]}] if single else \
            [{"col": "_row", "op": "ne", "value": w} for w in wholes]
        changed["steps"][at]["filter"] = [*(step.get("filter") or []), *condition]
        listed = ", ".join(map(str, wholes[:5])) + (", …" if len(wholes) > 5 else "")
        notes.append(f"Read from row {listed}, which is the sum of the other rows that fit." if single
                     else f"Left out, because each is the sum of the other rows of its group: row {listed}.")
    return (changed, " ".join(notes)) if notes else (plan, None)


def _whole(rows: list[tuple], amounts: int) -> int | None:
    """The one row that equals the sum of the rest in every amount, when it also looks unlike them."""
    if len(rows) < 4:
        return None
    cells = [[Decimal(str(plain(v))) if v is not None else Decimal(0) for v in row[1:1 + amounts]] for row in rows]
    sums = [sum(column) for column in zip(*cells, strict=True)]
    found = [i for i, line in enumerate(cells)
             if all(v * 2 == total and v >= SMALL for v, total in zip(line, sums, strict=True))]
    if len(found) != 1:
        return None
    labels = [[v in (None, "") for v in row[1 + amounts:]] for row in rows]
    blank = any(labels[found[0]][k] and not any(other[k] for i, other in enumerate(labels) if i != found[0])
                for k in range(len(labels[0])))
    return rows[found[0]][0] if blank or cells[found[0]][0] >= 1000 else None


def _selected(store: Store, report: Report, step: dict[str, Any]) -> dict[int, tuple]:
    """The file rows a step reads, each with the group it falls in."""
    groups = [g if isinstance(g, str) else g["col"] for g in step.get("group_by") or []]
    probe = {"steps": [{"id": "rows", "filter": step.get("filter") or [], "select": list(dict.fromkeys(groups))}]}
    reply = core.compile_plan(report.schema(), probe, {"max_rows": 1_000_000, "max_steps": 1})
    if not reply["ok"]:
        return {}
    query = reply["compiled"]["steps"][0]
    return {row[0]: tuple(row[1:]) if groups else () for row in store.query(query["sql"], query["params"])[1]}


def _list(totals: list[InnerTotal]) -> str:
    shown = ", ".join(f"{t.label[:60]} (row {t.row})" for t in totals[:5])
    return shown + (f" and {len(totals) - 5} more" if len(totals) > 5 else "")


def _ask(totals: list[InnerTotal]) -> str:
    return (f"Some of these rows are totals of others: {_list(totals)}. Taken together they would count the same "
            "thing more than once. Ask for the total row by its name, or for the groups you want.")
