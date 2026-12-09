"""Audit rules that need no knowledge of the report: they run on roles and relations.

Each rule is a SQL file under `sql/rules/`. This module decides which columns each
rule applies to in a given report, runs it, and words the findings. Findings are
things worth a look, not accusations: every one names its rows.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from itertools import permutations
from typing import Any

from vera import sqlfiles
from vera.report import Report
from vera.store import Store, plain

#: A robust z-score beyond this is unusual (3.5 is the conventional cut for MAD scores).
OUTLIER_THRESHOLD = 3.5
#: The most findings a rule reports for one column.
LIMIT = 25

#: Plain-English explanation of why each audit rule matters when reviewing a report.
WHY: dict[str, str] = {
    "duplicate_rows": (
        "Identical rows across every column often come from a double export, a copy-paste mistake, "
        "or a transaction posted twice, which inflates totals and counts unless the repeats are genuinely "
        "separate identical events."
    ),
    "repeated_entries": (
        "Rows that match on every date, amount, and category but carry a different identifier can mean "
        "the same transaction was entered twice under a new reference or split across duplicate records."
    ),
    "relation_breaks": (
        "When an arithmetic rule holds on almost the whole report, the few rows that break it usually "
        "signal a manual override, a rounding mismatch, a broken spreadsheet formula, or a mis-keyed figure."
    ),
    "outliers": (
        "Amounts this far outside the column's normal spread can be genuinely large or negative entries, "
        "or they can point to a misplaced decimal point, a typo, or a summary line mixed into data rows."
    ),
    "outliers_by_group": (
        "Even when an amount looks normal across the whole file, standing far apart from what is usual "
        "for its own group can point to a misassigned record, an unusual spike, or a local entry error."
    ),
    "broken_pairing": (
        "When one field almost always maps one-to-one to another across the file, the rare exceptions "
        "often point to a miscoded label, a typo in a name or code, or a reassignment worth confirming."
    ),
}


@dataclass
class Finding:
    rule: str
    #: "high", "medium" or "low": how likely the finding is to matter.
    severity: str
    title: str
    detail: str
    columns: list[str]
    #: File rows the finding points at.
    rows: list[int] = field(default_factory=list)
    table: dict[str, Any] | None = None
    #: Plain-English explanation of why this kind of finding is worth checking.
    why: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _n(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def _table(names: list[str], rows: list[tuple]) -> dict[str, Any]:
    return {"columns": names, "rows": [[plain(v) for v in row] for row in rows]}


def _flat(rows: list[tuple], index: int) -> list[int]:
    seen: list[int] = []
    for row in rows:
        value = row[index]
        for item in value if isinstance(value, list) else [value]:
            if item not in seen:
                seen.append(item)
    return seen


def run(store: Store, report: Report) -> list[Finding]:
    profile = report.profile
    table = report.table
    names = [c.name for c in profile.columns]
    measures = [c for c in profile.columns if c.role == "measure" and c.distinct > 1]
    ids = [c for c in profile.columns if c.role == "id"]
    findings: list[Finding] = []

    # 1. Rows identical in every column.
    cols, rows = store.query(sqlfiles.render("rules/duplicate_rows", table=table, columns=names), {"limit": LIMIT})
    if rows:
        findings.append(Finding(
            "duplicate_rows", "high", _n(len(rows), "set of identical rows", "sets of identical rows"),
            "These rows are the same in every column.", names, _flat(rows, 0), _table(cols, rows),
            WHY["duplicate_rows"]))
    duplicated = {r for row in rows for r in row[0]}

    # 2. Rows identical except for their own identifiers.
    others = [n for n in names if n not in {c.name for c in ids}]
    if ids and len(others) >= 4 and any(c.name in others for c in measures):
        cols, rows = store.query(
            sqlfiles.render("rules/repeated_entries", table=table, columns=others), {"limit": LIMIT})
        rows = [row for row in rows if not set(row[0]) <= duplicated]
        if rows:
            findings.append(Finding(
                "repeated_entries", "medium",
                _n(len(rows), "set of rows", "sets of rows") + " that differ only by identifier",
                f"Same in every column except {', '.join(c.name for c in ids)}.",
                others, _flat(rows, 0), _table(cols, rows), WHY["repeated_entries"]))

    # 3. Rows that break a relation holding on nearly every row.
    for relation in profile.relations:
        if relation.exact or relation.kind == "equal":
            continue
        # diff = a − b is the same fact as a = diff + b.
        total, parts = ((relation.parts[0], [relation.target, relation.parts[1]])
                        if relation.kind == "difference" else (relation.target, relation.parts))
        cols, rows = store.query(
            sqlfiles.render("rules/relation_breaks", table=table, total=total, parts=parts), {"limit": LIMIT})
        if rows:
            findings.append(Finding(
                "relation_breaks", "high", _n(len(rows), "row", "rows") + f" where {relation.text()} does not hold",
                f"The relation holds on {relation.holds} of {relation.rows} rows.",
                [relation.target, *relation.parts], _flat(rows, 0), _table(cols, rows), WHY["relation_breaks"]))

    # 4. Unusual amounts, overall and for their group. Columns that only make up a
    #    total (one per note, one per product) or repeat another column are left out:
    #    the total speaks for them.
    parts = {p for r in profile.relations if r.kind == "sum" and len(r.parts) >= 3 for p in r.parts}
    copies = {r.target for r in profile.relations if r.kind == "equal"}
    watched = [m for m in measures if m.name not in parts and m.name not in copies]
    groups = [c for c in profile.columns if c.role == "dimension" and 2 <= c.distinct <= 200]
    params = {"threshold": OUTLIER_THRESHOLD, "limit": LIMIT}
    overall: list[tuple] = []
    for measure in watched:
        _, rows = store.query(sqlfiles.render("rules/outliers", table=table, col=measure.name), params)
        if len(rows) * 20 <= report.rows:
            overall += [(row[0], measure.name, *row[1:]) for row in rows]
    if overall:
        overall.sort(key=lambda row: -abs(float(row[4])))
        flagged = _flat(overall, 0)
        findings.append(Finding(
            "outliers", "medium", _n(len(flagged), "row", "rows") + " with unusual amounts",
            f"Far from the usual value of the column (robust z-score beyond {OUTLIER_THRESHOLD}).",
            sorted({row[1] for row in overall}), flagged,
            _table(["_row", "column", "value", "usual", "score"], overall[:LIMIT]), WHY["outliers"]))
    seen = {(row[0], row[1]) for row in overall}
    for group in groups[:4]:
        local: list[tuple] = []
        for measure in watched:
            _, rows = store.query(
                sqlfiles.render("rules/outliers_by_group", table=table, col=measure.name, group=group.name),
                params | {"min_group": 8})
            if len(rows) * 20 <= report.rows:
                local += [(row[0], measure.name, *row[1:]) for row in rows if (row[0], measure.name) not in seen]
        if local:
            local.sort(key=lambda row: -abs(float(row[5])))
            flagged = _flat(local, 0)
            findings.append(Finding(
                "outliers_by_group", "low", _n(len(flagged), "row", "rows") + f" unusual for their {group.label}",
                f"Far from the usual value for the same {group.label}.",
                sorted({row[1] for row in local}) + [group.name], flagged,
                _table(["_row", "column", group.name, "value", "usual", "score"], local[:LIMIT]),
                WHY["outliers_by_group"]))

    # 5. Pairings that nearly always hold, and their exceptions.
    keys = [c for c in profile.columns if c.role in ("dimension", "id") and c.distinct >= 2][:10]
    for a, b in permutations(keys, 2):
        if a.distinct < 5:
            continue
        check = store.rows(sqlfiles.render("checks/pairing", table=table, a=a.name, b=b.name))[0]
        repeating, single = check["repeating"], check["single"]
        if repeating < 8 or single == repeating or single * 10 < repeating * 9:
            continue
        cols, rows = store.query(
            sqlfiles.render("rules/broken_pairing", table=table, a=a.name, b=b.name), {"limit": LIMIT})
        if rows:
            findings.append(Finding(
                "broken_pairing", "medium",
                _n(len(rows), "value", "values") + f" of {a.label} seen with more than one {b.label}",
                f"{single} of the {repeating} repeating values of {a.label} always go with one {b.label}.",
                [a.name, b.name], _flat(rows, 3), _table(cols, rows), WHY["broken_pairing"]))

    order = {"high": 0, "medium": 1, "low": 2}
    return sorted(findings, key=lambda f: order[f.severity])
