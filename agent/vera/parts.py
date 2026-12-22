"""Rows of one name in several parts of a table: which of them does the question mean?

"Part time" stands under "Total", under "Men" and under "Women". The core gives every row its
part (`core/src/sections.rs`), in columns that come from no column of the file: a section, a
subsection, a row that heads others. A plan that asks for "Part time" and says nothing of the
part adds the three together, which is a figure for nobody.

Here such a plan is narrowed to one part, and the answer says so: to the part the question
names, or, when it names none, to the part that is the printed total. Where neither settles
it the person is asked, by the names of the parts.
"""

from __future__ import annotations

import re
from copy import deepcopy
from typing import Any

from vera.coverage import _SAME, _WHOLE, PLAIN, _words
from vera.report import Report
from vera.store import Store, quote
from vera.totals import _RATE, _TOTAL, _selected

#: More rows than this under one name are a list of events, not a table with parts.
MAX_PARTS = 40
_ALL = re.compile(r"\W*(?:totals?|all|both|overall)\b", re.IGNORECASE)


def one_part(question: str, plan: dict[str, Any], report: Report,
             store: Store) -> tuple[dict[str, Any], str | None, str | None]:
    """`plan` kept to one part of the table where it mixes several: the plan, a note, or what to ask back."""
    known = report.part_columns()
    if not known:
        return plan, None, None
    changed, notes = deepcopy(plan), []
    for at, step in enumerate(plan["steps"]):
        groups = step.get("group_by") or []
        if step.get("from") or set(groups_named(groups)) & set(known):
            continue
        shared = step.get("filter") or []
        measures = step.get("measures") or []
        places = [("measures", i) for i, m in enumerate(measures) if m.get("filter")] or [("step", 0)]
        for kind, i in places:
            own = measures[i]["filter"] if kind == "measures" else []
            picked = _pick(question, [*shared, *own], groups_named(groups),
                           [measures[i]] if kind == "measures" else measures, known, report, store)
            if picked is None:
                continue
            if isinstance(picked, str):
                return plan, None, picked
            target = changed["steps"][at]["measures"][i] if kind == "measures" else changed["steps"][at]
            target["filter"] = [*(target.get("filter") or []), *picked[0]]
            notes.append(picked[1])
    return (changed, " ".join(dict.fromkeys(notes)), None) if notes else (plan, None, None)


def groups_named(groups: list[Any]) -> list[str]:
    return [g if isinstance(g, str) else g["col"] for g in groups]


def _pick(question: str, conditions: list[dict[str, Any]], groups: list[str], measures: list[dict[str, Any]],
          known: list[str], report: Report, store: Store) -> tuple[list[dict[str, Any]], str] | str | None:
    """The conditions that keep to one part and a note on it, a question to ask back, or nothing to do."""
    names = [c.name for c in report.profile.columns if c.type == "text" and c.name not in known]
    labels = [f for f in conditions if f["col"] in names and f["op"] == "eq"]
    if not labels and not set(groups) & set(names):
        return None
    chosen = set(_selected(store, report, {"filter": conditions}))
    columns = [*known, *(c.name for c in report.profile.columns if c.role != "measure" and c.name not in known)]
    _, rows = store.query(f"SELECT _row, {', '.join(map(quote, columns))} FROM {quote(report.table)} ORDER BY _row")
    cut = 1 + len(known)
    # In a table with parts every row has its own place. In a list of events names come back at will.
    if len({row[1:] for row in rows}) < len(rows):
        return None
    hits = [row for row in rows if row[0] in chosen]
    by_name: dict[tuple, list[tuple]] = {}
    for row in hits:
        by_name.setdefault(row[cut:], []).append(row)
    twins = [found for found in by_name.values() if len(found) > 1]
    if not twins or max(map(len, twins)) > MAX_PARTS or (groups and len(twins) * 2 < len(by_name)):
        return None
    parts = list(dict.fromkeys(row[1:cut] for found in twins for row in found))
    named = _named(question, parts, " ".join(str(f["value"]) for f in labels))
    part = named[0] if len(named) == 1 else None
    rates = [_rate(m, report) for m in measures]
    # The average of a whole and its parts was asked for, not the figure printed for the whole.
    averaged = not groups and any(m["fn"] == "avg" and not r for m, r in zip(measures, rates, strict=True))
    if not named and not averaged:
        wholes = [p for p in parts if any(p)
                  and all(v is None or _TOTAL.match(str(v)) or _ALL.match(str(v)) for v in p)]
        # Of two totals the first is taken only when it is the one that every name stands under.
        part = wholes[0] if wholes and all(any(r[1:cut] == wholes[0] for r in found) for found in twins) else None
    if part is not None:
        where = [{"col": c, "op": "eq", "value": v} if v is not None else {"col": c, "op": "is_null"}
                 for c, v in zip(known, part, strict=True)]
        used = {f["col"] for f in conditions if f["op"] == "eq"}
        rows_read = [r[0] for found in twins for r in found if r[1:cut] == part]
        at = f" (row {rows_read[0]})" if len(rows_read) == 1 else ""
        name = ", ".join(str(v) for v in part if v is not None) or "the rows above every heading"
        return ([w for w in where if w["col"] not in used],
                f"Read under {name}{at}; rows of the same name stand in {len(parts)} parts of the table.")
    # Amounts of several parts can be added when a total is asked for. Rates and averages cannot.
    if groups or not measures or (_WHOLE.search(question) and not averaged and not any(rates)):
        return None
    listed = ", ".join(_say(p) for p in parts[:6]) + (", …" if len(parts) > 6 else "")
    name = labels[0]["value"]
    where = ", ".join(str(row[0]) for row in twins[0][:6]) + (", …" if len(twins[0]) > 6 else "")
    return (f"The report has {len(twins[0])} rows called \"{name}\" (rows {where}), in different parts of the "
            f"table: {listed}. "
            f"Which part do you mean{'' if any(rates) else ', or all of them together'}?")


def _rate(measure: dict[str, Any], report: Report) -> bool:
    column = report.profile.column(measure.get("col") or "")
    return column is not None and bool(_RATE.search(f"{column.header} {column.name}"))


def _say(part: tuple) -> str:
    given = [f'"{v}"' for v in part if v is not None]
    return " / ".join(given) if given else "no heading"


def _named(question: str, parts: list[tuple], label: str) -> list[tuple]:
    """The parts whose own words are in the question; more than one when it sets them side by side."""
    asked = _words(question)
    for group in _SAME:
        asked |= group if asked & group else set()
    texts = [_words(" ".join(str(v) for v in p if v is not None)) for p in parts]
    common = set.intersection(*texts) if texts else set()
    fits = []
    for part, words in zip(parts, texts, strict=True):
        own = {w for w in words - common - PLAIN - _words(label) if len(w) > 2}
        if own & asked:
            fits.append((len(own & asked), part))
    best = max((f[0] for f in fits), default=0)
    return [part for found, part in fits if found == best]
