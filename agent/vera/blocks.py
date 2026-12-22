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


#: Words that ask for all the blocks together.
_TOGETHER = re.compile(r"\b(?:totals?|combined|altogether|together|overall|all|both|sum)\b", re.IGNORECASE)


def which_block(store: Store, report: Report, blocks: dict[str, str], question: str,
                plan: dict[str, Any]) -> str | None:
    """What to ask back when the same rows stand in every block and neither question nor plan says which block.

    One figure for "season 2031" exists per crew. Their sum is an answer when all are asked for
    together; any one of them, or the average, would be an answer to a question nobody put.
    """
    steps = [s for s in plan.get("steps") or [] if not s.get("from")]
    for column in report.layout["columns"]:
        name = column["name"]
        # Years are no such parts: the highest of all years is what "the highest" asks for.
        if column["source"] is not None or column["type"] != "text" or column["distinct"] < 2 or name in blocks:
            continue
        silent = [s for s in steps
                  if not any(_names(s.get(k), name) for k in ("filter", "measures", "group_by", "select"))]
        keys = _row_keys(store, report, name) if silent else set()
        if any(_picks_one(step, keys, question, report) for step in silent):
            listed = ", ".join(f'"{v}"' for v in column["samples"][:4]) + (", …" if column["distinct"] > 4 else "")
            return (f"The report gives these rows once for each of {column['distinct']} parts: {listed}. "
                    "Which part do you mean?")
    return None


def _picks_one(step: dict[str, Any], keys: set[str], question: str, report: Report) -> bool:
    """Whether the step's figure belongs to one block, though it is taken from all of them."""
    if not keys:
        return False
    measures = step.get("measures") or []
    if not measures or any(m["fn"] in ("min", "max", "avg", "median") for m in measures):
        return True
    named = any(f.get("col") in keys and f.get("op") == "eq"
                for f in [*(step.get("filter") or []), *(f for m in measures for f in m.get("filter") or [])])
    return named and any(m["fn"] == "sum" for m in measures) and not _TOGETHER.search(question)


def _row_keys(store: Store, report: Report, block: str) -> set[str]:
    """Columns that name each row once in a block, with names that come back in other blocks."""
    found = set()
    others = [c for c in report.profile.columns if c.name != block]
    for at, column in enumerate(others):
        # The first column names the rows even when it holds numbers, such as seasons.
        if column.role == "measure" and (at or column.type != "int"):
            continue
        key, part = quote(column.name), quote(block)
        _, rows = store.query(
            f"SELECT count(*), count(DISTINCT ({part}, {key})), count(DISTINCT {key}) FROM {quote(report.table)} "
            f"WHERE {key} IS NOT NULL")
        total, pairs, names = rows[0]
        # Once per block, and half of the names or more in at least two blocks.
        if names >= 2 and total == pairs and pairs * 2 >= names * 3:
            found.add(column.name)
    return found
