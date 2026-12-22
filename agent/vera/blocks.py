"""The same rows printed under several groups, and which group a question means.

"18 to 44 years" stands under everybody, under "Men" and under "Women". A plan can only name
the row, so it takes all three. Where the names of a table repeat in the same order, each time
below a row of its own, those rows are the names of the groups. The group whose words the
question uses is the one that is read. When it uses none and the first group stands below the
printed total, that one is everybody. Otherwise nothing is chosen here, and the person is asked.
"""

from __future__ import annotations

import re
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from vera import core
from vera.coverage import _SAME, PLAIN
from vera.report import Report
from vera.store import Store, quote
from vera.totals import MAX_ROWS

#: Names that must repeat together before they count as blocks.
MIN_NAMES = 2
_TOGETHER = re.compile(r"\b(?:total|sum|combined|together|both|altogether|overall|all)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Block:
    #: The row that names the group. The printed total for the block of everybody.
    head: str
    head_row: int
    everybody: bool
    rows: frozenset[int]
    #: The words of its rows' own names, which say nothing about the group.
    names: frozenset[str] = frozenset()


def blocks(store: Store, report: Report) -> list[list[Block]]:
    """Every set of blocks in the table, each set in file order."""
    labels = sorted((c for c in report.profile.columns if c.type == "text" and c.role != "measure"),
                    key=lambda c: -c.distinct)
    if not labels or not 4 <= report.rows <= MAX_ROWS:
        return []
    _, rows = store.query(f"SELECT _row, {quote(labels[0].name)} FROM {quote(report.table)} ORDER BY _row")
    named: dict[str, list[int]] = defaultdict(list)
    for number, name in rows:
        named[str(name or "").strip()].append(number)
    once = {at[0]: name for name, at in named.items() if len(at) == 1 and name}
    printed = {t["row"]: t["label"] for t in report.layout["totals"] if not t["covers"]}
    alike: dict[int, list[list[int]]] = defaultdict(list)
    words: dict[int, set[str]] = defaultdict(set)
    for name, at in named.items():
        if name and len(at) >= 2:
            alike[len(at)].append(at)
            words[len(at)] |= _words(name)
    found = []
    for times, places in alike.items():
        if len(places) >= MIN_NAMES:
            made = _blocks([frozenset(at[i] for at in places) for i in range(times)], once, printed,
                           frozenset(words[times]))
            if made:
                found.append(made)
    return found


def _blocks(sets: list[frozenset[int]], once: dict[int, str], printed: dict[int, str],
            names: frozenset[str]) -> list[Block] | None:
    """The sets of rows with the row that heads each, or None when they do not follow one another so."""
    made: list[Block] = []
    before = 0
    for rows in sets:
        start = min(rows)
        if start <= before or any(start < row < max(rows) for row in once):
            return None
        heads = [row for row in once if before < row < start]
        whole = [row for row in printed if before < row < start]
        if heads:
            made.append(Block(once[max(heads)], max(heads), False, rows, names))
        elif whole and not made:
            made.append(Block(printed[max(whole)], max(whole), True, rows, names))
        else:
            return None
        before = max(rows)
    return made


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[^\W\d_]+|\b\d{4}\b", text.lower()) if len(w) >= 3 and w not in PLAIN}


def _hits(question: str, found: list[Block]) -> list[Block]:
    """The groups, other than everybody, that the question names."""
    asked = _words(question)
    for group in _SAME:
        asked |= group if asked & group else set()
    heads = [_words(b.head) for b in found]
    hits = []
    for i, block in enumerate(found):
        others = set().union(*(h for k, h in enumerate(heads) if k != i))
        own = heads[i] - others - block.names
        if not block.everybody and any(a == w or (min(len(a), len(w)) >= 5 and a[:5] == w[:5] and not w.isdigit())
                                       for w in own for a in asked):
            hits.append(block)
    return hits


def _meant(question: str, found: list[Block]) -> Block | None:
    hits = _hits(question, found)
    if len(hits) == 1:
        return hits[0]
    return next((b for b in found if b.everybody), None) if not hits else None


def set_against(question: str, plan: dict[str, Any], report: Report, store: Store,
                found: list[list[Block]]) -> str | None:
    """What to ask back when one figure stands for a row of several groups the question names."""
    step = next((s for s in plan["steps"] if s["id"] == plan.get("answer")), plan["steps"][-1])
    if not found or _TOGETHER.search(question) or step.get("from") or step.get("group_by") \
            or not step.get("measures"):
        return None
    for measure in step["measures"]:
        conditions = [*(step.get("filter") or []), *(measure.get("filter") or [])]
        if not any(f["op"] in ("eq", "in") and f["col"] != "_row" for f in conditions):
            continue
        chosen = set(_rows_of(store, report, conditions))
        for made in found:
            hits = _hits(question, [b for b in made if b.rows & chosen])
            if len(hits) > 1:
                return ("The rows you name stand under several groups: "
                        + ", ".join(f"{b.head} (row {b.head_row})" for b in hits)
                        + ". One figure cannot answer for them all. Ask about one group at a time.")
    return None


def _rows_of(store: Store, report: Report, conditions: list[dict[str, Any]]) -> dict[int, tuple]:
    probe = {"steps": [{"id": "rows", "filter": conditions, "select": [c["col"] for c in conditions]
                        if conditions else [report.profile.columns[0].name]}]}
    reply = core.compile_plan(report.schema(), probe, {"max_rows": 1_000_000, "max_steps": 1})
    if not reply["ok"]:
        return {}
    query = reply["compiled"]["steps"][0]
    return {row[0]: tuple(row[1:]) for row in store.query(query["sql"], query["params"])[1]}


def one_block(store: Store, report: Report, question: str, found: list[list[Block]],
              plan: dict[str, Any]) -> tuple[dict[str, Any], str | None, list[str]]:
    """`plan` kept to the group the question means: the plan to run, a note, and the names of the groups."""
    if not found:
        return plan, None, []
    changed = deepcopy(plan)
    read: dict[int, Block] = {}
    for step in changed.get("steps") or []:
        measures = step.get("measures") or []
        if step.get("from") or not (measures or step.get("limit") or step.get("filter")):
            continue
        own = [m for m in measures if m.get("filter")]
        for holder in own or [step]:
            conditions = [*(step.get("filter") or []), *((holder.get("filter") or []) if own else [])]
            chosen = _rows_of(store, report, conditions)
            named = any(f.get("op") in ("eq", "in") and f.get("col") != "_row" for f in conditions)
            out: set[int] = set()
            for made in found:
                touched = [b for b in made if b.rows & set(chosen)]
                block = _meant(question, touched) if len(touched) > 1 else None
                # Over all rows, "everybody" is a matter of sums, which `vera.cuts` looks at.
                if block and (named or not block.everybody):
                    out |= set().union(*(b.rows for b in touched if b is not block)) & set(chosen)
                    if not named or (measures and not step.get("group_by") and not block.everybody):
                        # The heads are the groups themselves, not rows within one. "Women" and
                        # "45 or older" chosen together mean the women of that age.
                        out |= {b.head_row for b in touched} & set(chosen)
                    read[block.head_row] = block
            if out:
                holder["filter"] = [*(holder.get("filter") or []),
                                    {"col": "_row", "op": "in", "value": sorted(set(chosen) - out)}]
    if not read:
        return plan, None, []
    heads = [read[row] for row in sorted(read)]
    return (changed, "The same rows stand under several groups. Read from: "
            + ", ".join(f"{b.head} (row {b.head_row})" for b in heads) + ".", [b.head for b in heads])
