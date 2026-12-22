"""Two versions of a report: what changed, row by row, adding up exactly to the change in the total.

"Sales are 4,000 lower than in last week's file. Why?" Rows are matched by what names
them (a reference, a store), and every row lands in one place: new, missing, amount
changed, moved (same amount under another heading), or as it was. The effect of each
kind is added up exactly, and the parts are checked against the difference between the
two totals before anything is shown.

Matching is only as good as the key. When no column names each row once in both files,
nothing is guessed: `NeedsKey` says so, because rows matched wrongly give a story that
adds up and is false.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass, field
from decimal import Decimal
from itertools import combinations
from typing import Any

from vera import insights
from vera.answer import show
from vera.categorize import categorize
from vera.profile import ColumnProfile
from vera.report import Report
from vera.store import Store, plain, quote

#: A key found by the code must match at least this share of the smaller report's rows.
ENOUGH_ALONE, ENOUGH_TOGETHER = 0.5, 0.8
#: Rows named in the words; all of them travel with the result.
NAMED = 5


class NeedsKey(ValueError):
    """The rows cannot be matched with what was given. The message says what is needed."""


@dataclass
class Change:
    #: "new", "missing", "changed" or "moved".
    kind: str
    key: list[Any]
    before: str | None
    after: str | None
    #: What the row adds to the change in the total.
    effect: str
    #: Where the row stands in each file.
    before_row: int | None
    after_row: int | None
    #: Other columns that differ: name, before, after.
    other: list[list[Any]] = field(default_factory=list)


@dataclass
class Comparison:
    before: str
    after: str
    measure: str
    key: list[str]
    total_before: str
    total_after: str
    change: str
    #: For each kind: how many rows, and their effect on the total.
    parts: dict[str, dict[str, Any]]
    unchanged: int
    changes: list[Change]
    #: The change under each value of a column: value, before, after, change, and the effect of each kind.
    by: str | None = None
    groups: list[list[Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    text: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


KINDS = ("new", "missing", "changed", "moved")


def _amount(value: Any) -> Decimal:
    return Decimal(0) if value is None else Decimal(str(plain(value)))


def _shared(before: Report, after: Report) -> list[ColumnProfile]:
    return [c for c in before.profile.columns if after.profile.column(c.name) is not None]


def _column(report: Report, asked: str) -> str | None:
    """A column by its name or by what a person calls it."""
    wanted = asked.strip().lower()
    return next((c.name for c in report.profile.columns
                 if wanted in (c.name.lower(), c.header.lower(), c.label.lower())), None)


def _named(before: Report, after: Report, asked: str) -> str:
    name = _column(before, asked)
    if name is None or after.profile.column(name) is None:
        both = ", ".join(c.name for c in _shared(before, after))
        raise NeedsKey(f"'{asked}' is not a column of both reports. Columns in both: {both or 'none'}.")
    return name


def _keys(rows: list[dict[str, Any]], names: tuple[str, ...]) -> list[tuple[str, ...] | None]:
    """Each row's key as text, since one file may hold a number where the other holds words."""
    return [None if any(row[n] is None for n in names)
            else tuple(str(plain(row[n])).strip().casefold() for n in names) for row in rows]


def _find_key(old: list[dict[str, Any]], new: list[dict[str, Any]], shared: list[ColumnProfile]) -> tuple[str, ...]:
    """The first column, or pair of columns, that names every row once in both files and matches most of them."""
    order = {"id": 0, "dimension": 1, "date": 2, "text": 3}
    columns = sorted((c for c in shared if c.role in order), key=lambda c: order[c.role])
    names = [c.name for c in columns]
    for size, enough in ((1, ENOUGH_ALONE), (2, ENOUGH_TOGETHER)):
        for chosen in combinations(names, size):
            a, b = _keys(old, chosen), _keys(new, chosen)
            if None in a or None in b or len(set(a)) < len(a) or len(set(b)) < len(b):
                continue
            if len(set(a) & set(b)) >= enough * min(len(a), len(b)):
                return chosen
    raise NeedsKey("No column names each row once in both reports, so the rows cannot be matched safely. "
                   f"Say which column or columns do. Columns in both: {', '.join(names) or 'none'}.")


def _check_key(rows: list[dict[str, Any]], names: tuple[str, ...], report: Report) -> None:
    keys = _keys(rows, names)
    empty = [row["_row"] for row, key in zip(rows, keys, strict=True) if key is None]
    if empty:
        raise NeedsKey(f"{' and '.join(names)} is empty on row {empty[0]} of {report.file_name}, "
                       "so it cannot be used to match rows.")
    key, times = Counter(keys).most_common(1)[0]
    if times > 1:
        at = [str(row["_row"]) for row, k in zip(rows, keys, strict=True) if k == key][:4]
        raise NeedsKey(f"{' and '.join(names)} does not name each row once: \"{' / '.join(key)}\" is on rows "
                       f"{', '.join(at)} of {report.file_name}. Add another column to tell them apart.")


def _measure(store: Store, before: Report, after: Report) -> str:
    """The report's main amount, if both have it."""
    for column in insights.main_measures(before, categorize(before.profile, before.file_name)):
        other = after.profile.column(column.name)
        if other is not None and other.role == "measure":
            return column.name
    raise NeedsKey("The two reports share no column of amounts to compare.")


def compare(store: Store, before: Report, after: Report, *, key: list[str] | None = None,
            measure: str | None = None, by: str | None = None) -> Comparison:
    """How `after` differs from `before`, in rows and in the total of `measure`."""
    if before.id == after.id:
        raise NeedsKey("These are the same report.")
    amount = _named(before, after, measure) if measure else _measure(store, before, after)
    for report in (before, after):
        if report.profile.column(amount).type not in ("int", "decimal"):
            raise NeedsKey(f"'{amount}' is not a column of amounts in {report.file_name}.")
    shared = _shared(before, after)
    names = ["_row", *(c.name for c in shared)]
    listed = ", ".join(quote(n) for n in names)
    old, new = (store.rows(f"SELECT {listed} FROM {quote(r.table)} ORDER BY _row") for r in (before, after))
    if key:
        chosen = tuple(dict.fromkeys(_named(before, after, k) for k in key))
        _check_key(old, chosen, before)
        _check_key(new, chosen, after)
    else:
        chosen = _find_key(old, new, shared)
    group = _named(before, after, by) if by else None

    was = dict(zip(_keys(old, chosen), old, strict=True))
    now = dict(zip(_keys(new, chosen), new, strict=True))
    # Amounts that differ along with the main one are its companions (net and tax), not another story.
    watched = [c.name for c in shared if c.name not in (amount, *chosen) and c.role != "measure"]
    amounts = [c.name for c in shared if c.name not in (amount, *chosen) and c.role == "measure"]
    changes, unchanged, elsewhere = [], 0, 0
    for k in dict.fromkeys([*was, *now]):
        a, b = was.get(k), now.get(k)
        effect = (_amount(b[amount]) if b else Decimal(0)) - (_amount(a[amount]) if a else Decimal(0))
        other: list[list[Any]] = []
        if a and b:
            other = [[n, plain(a[n]), plain(b[n])] for n in watched
                     if str(plain(a[n])).strip() != str(plain(b[n])).strip()]
            if not effect and not other:
                unchanged += 1
                elsewhere += any(_amount(a[n]) != _amount(b[n]) for n in amounts)
                continue
        row = b or a
        changes.append(Change(
            "new" if a is None else "missing" if b is None else "changed" if effect else "moved",
            [plain(row[n]) for n in chosen], plain(a[amount]) if a else None, plain(b[amount]) if b else None,
            str(plain(effect)), a["_row"] if a else None, b["_row"] if b else None, other))
    changes.sort(key=lambda c: (-abs(Decimal(c.effect)), KINDS.index(c.kind), c.after_row or c.before_row or 0))

    total_before = sum((_amount(r[amount]) for r in old), Decimal(0))
    total_after = sum((_amount(r[amount]) for r in new), Decimal(0))
    parts = {kind: {"rows": sum(c.kind == kind for c in changes),
                    "effect": str(plain(sum((Decimal(c.effect) for c in changes if c.kind == kind), Decimal(0))))}
             for kind in KINDS}
    if sum(Decimal(p["effect"]) for p in parts.values()) != total_after - total_before:
        raise RuntimeError("The parts do not add up to the change in the total; nothing is shown.")
    result = Comparison(
        before.file_name, after.file_name, amount, list(chosen), str(plain(total_before)), str(plain(total_after)),
        str(plain(total_after - total_before)), parts, unchanged, changes, group,
        _by_group(was, now, group, amount) if group else [])
    result.notes = _notes(result, before, after, chosen, was, now, elsewhere)
    result.text = _words(result, before)
    return result


def _by_group(was: dict, now: dict, group: str, amount: str) -> list[list[Any]]:
    """The change under each value of `group`. A moved row leaves one group and enters another."""
    table: dict[str, dict[str, Decimal]] = {}

    def add(row: dict[str, Any], column: str, value: Decimal) -> None:
        name = "(empty)" if row[group] is None else str(plain(row[group]))
        entry = table.setdefault(name, dict.fromkeys(("before", "after", *KINDS), Decimal(0)))
        entry[column] += value

    for k in dict.fromkeys([*was, *now]):
        a, b = was.get(k), now.get(k)
        if a:
            add(a, "before", _amount(a[amount]))
        if b:
            add(b, "after", _amount(b[amount]))
        if a is None:
            add(b, "new", _amount(b[amount]))
        elif b is None:
            add(a, "missing", -_amount(a[amount]))
        elif a[group] == b[group]:
            add(b, "changed", _amount(b[amount]) - _amount(a[amount]))
        else:
            add(a, "moved", -_amount(a[amount]))
            add(b, "moved", _amount(b[amount]))
    lines = [[name, *(str(plain(v)) for v in (e["before"], e["after"], e["after"] - e["before"],
                                              *(e[k] for k in KINDS)))] for name, e in table.items()]
    return sorted(lines, key=lambda line: (-abs(Decimal(line[3])), line[0]))


def _notes(result: Comparison, before: Report, after: Report, key: tuple[str, ...], was: dict, now: dict,
           elsewhere: int) -> list[str]:
    notes = []
    gone = [c.name for c in before.profile.columns if after.profile.column(c.name) is None]
    added = [c.name for c in after.profile.columns if before.profile.column(c.name) is None]
    if gone:
        notes.append(f"Only in {before.file_name}: {', '.join(gone)}.")
    if added:
        notes.append(f"Only in {after.file_name}: {', '.join(added)}.")
    for report in (before, after):
        if not report.profile.checks_passed:
            notes.append(f"{report.file_name} does not agree with its own printed totals, so check it first.")
    both = len(set(was) & set(now))
    differ = sum(1 for c in result.changes if c.kind in ("changed", "moved") and c.other)
    if both and differ * 2 > both:
        notes.append(f"Most rows matched by {' and '.join(key)} differ in other columns too. "
                     "It may be a running number and not a name: choose another key if so.")
    if elsewhere:
        notes.append(f"{elsewhere} rows with the same {result.measure} differ in another amount.")
    return notes


def _words(result: Comparison, before: Report) -> str:
    column = before.profile.column(result.measure)
    label = column.label or column.name

    def figure(value: Any, signed: bool = False) -> str:
        text = show(abs(Decimal(value)) if signed else value, column.type)
        return ("+" if Decimal(value) > 0 else "−" if Decimal(value) < 0 else "") + text if signed else text

    row = before.profile.row_label
    lines = [f"Total {label.lower()} went from {figure(result.total_before)} to {figure(result.total_after)}: "
             f"{figure(result.change, True) if Decimal(result.change) else 'no change'}."]
    said = {"new": "new", "missing": "missing", "changed": "with another amount",
            "moved": "with the same amount but other details"}
    for kind in KINDS:
        part = result.parts[kind]
        if part["rows"]:
            effect = "no effect on the total" if kind == "moved" else figure(part["effect"], True)
            lines.append(f"- {part['rows']:,} {row}{'' if part['rows'] == 1 else 's'} {said[kind]}: {effect}")
    lines.append(f"- {result.unchanged:,} as before")
    if result.changes:
        lines.append(f"Largest, matched by {' and '.join(result.key)}:")
    for c in result.changes[:NAMED]:
        where = ", ".join(w for w in (f"row {c.before_row} before" if c.before_row else "",
                                      f"row {c.after_row} after" if c.after_row else "") if w)
        what = {"new": f"new, {figure(c.after or 0)}", "missing": f"missing, was {figure(c.before or 0)}",
                "changed": f"{figure(c.before or 0)} to {figure(c.after or 0)}"}.get(c.kind, "")
        details = "; ".join(f"{n} {show(a)} to {show(b)}" for n, a, b in c.other[:3])
        lines.append(f"- {' / '.join(str(v) for v in c.key)}: {'; '.join(w for w in (what, details) if w)} ({where})")
    return "\n".join(lines)
