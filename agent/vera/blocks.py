"""A report printed in blocks whose first block is the whole: "Total", then "Men", then "Women".

Every row name then comes once per block, and the block called "Total" is the sum of the
others. A ranking, a count or a list that names no block means the whole: over all the
blocks it would rank the whole against its parts and count everything twice. A question that
names a block, or asks for a figure per block, keeps what it says.
"""

from __future__ import annotations

import re
from copy import deepcopy
from typing import Any

from vera.report import Report
from vera.store import Store, quote

_WHOLE = re.compile(r"\W*(?:grand |overall )?totals?\W*", re.IGNORECASE)
_PICKS = ("count", "count_distinct", "min", "max")


def whole_blocks(store: Store, report: Report) -> dict[str, str]:
    """Columns that say which block a row is in, each with the name of the block that is the whole."""
    found = {}
    for column in report.layout["columns"]:
        # Made from the lines above the blocks, or printed once down the side.
        if column["type"] != "text" or not (column["source"] is None or column["fill_down"]) or column["distinct"] < 2:
            continue
        name = quote(column["name"])
        _, rows = store.query(f"SELECT DISTINCT {name} FROM {quote(report.table)} WHERE {name} IS NOT NULL")
        wholes = [row[0] for row in rows if _WHOLE.fullmatch(row[0])]
        if len(wholes) == 1:
            found[column["name"]] = wholes[0]
    return found


def read_the_whole(blocks: dict[str, str], plan: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
    """`plan` kept to the block that is the whole where it names none, and a note saying so."""
    changed = deepcopy(plan)
    notes = []
    for before, step in zip(plan.get("steps") or [], changed.get("steps") or [], strict=True):
        ranked = before.get("limit") and before.get("order_by")
        # Sums and averages over the whole and its parts are settled in `totals.py`.
        if before.get("from") or not (ranked or all(m["fn"] in _PICKS for m in before.get("measures") or [])):
            continue
        for column, whole in blocks.items():
            if _names(before.get("filter"), column) or _names(before.get("measures"), column):
                continue
            if _names(before.get("group_by"), column) or _names(before.get("select"), column):
                # Per block, the whole is an answer too, but it wins every ranking.
                if not ranked:
                    continue
                step["filter"] = [*(step.get("filter") or []), {"col": column, "op": "ne", "value": whole}]
                notes.append(f'Left out the part called "{whole}", which is the sum of the others.')
            else:
                step["filter"] = [*(step.get("filter") or []), {"col": column, "op": "eq", "value": whole}]
                notes.append(f'Read from the part of the table called "{whole}"; the other parts are counted in it.')
    return (changed, " ".join(dict.fromkeys(notes))) if notes else (plan, None)


def told_apart(blocks: dict[str, str], plan: dict[str, Any]) -> set[str]:
    """Block names that make no total of their rows in this plan: it reads one block, or gives a figure per block."""
    return {whole for column, whole in blocks.items()
            if any(_names(step.get("group_by"), column)
                   or any(f.get("col") == column and f.get("op") == "eq" for f in step.get("filter") or [])
                   for step in plan.get("steps") or [])}


def _names(part: Any, column: str) -> bool:
    """Whether this part of a step mentions the column, at any depth."""
    if isinstance(part, dict):
        return any(_names(v, column) for v in part.values())
    if isinstance(part, list):
        return any(_names(v, column) for v in part)
    return part == column
