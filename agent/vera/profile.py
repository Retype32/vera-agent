"""What a report's columns are, worked out from the report itself and then checked.

The core says where the table is. This module says what the columns are *for*: which
are amounts to add up, which name things, which are dates; which columns are computed
from others (`diff = counted - declared`); and whether the reading holds up against
the report's own printed totals. Everything here is deterministic. A person can
correct it, and corrections are remembered for the next report with the same columns.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from decimal import Decimal
from typing import Any

from vera.paths import work_dir
from vera.store import Store, plain, quote

#: Columns with at most this many different values have all their values listed.
MAX_LISTED_VALUES = 60
#: Rows read when looking for relations between columns.
RELATION_ROWS = 5000
#: Printed totals may be rounded; sums within this of the printed figure agree.
TOTAL_TOLERANCE = Decimal("0.01")

ID_WORDS = {"id", "no", "number", "num", "ref", "reference", "code", "seal", "user", "account",
            "lodgement", "serial", "key", "barcode", "postcode", "zip", "phone", "year"}
DIFF_WORDS = {"diff", "difference", "variance", "discrepancy", "delta", "over", "short", "net",
              "balance", "change", "adjustment", "deviation"}


@dataclass
class ColumnProfile:
    name: str
    header: str
    type: str
    #: "measure" (a number to add up), "id", "dimension" (a group), "date", "flag" or "text".
    role: str
    non_null: int = 0
    distinct: int = 0
    min: str | None = None
    max: str | None = None
    total: str | None = None
    samples: list[str] = field(default_factory=list)
    #: Every value, when there are few enough to list.
    values: list[str] | None = None
    #: What a person calls it, other words for it, and anything worth knowing.
    label: str = ""
    synonyms: list[str] = field(default_factory=list)
    note: str = ""


@dataclass
class Relation:
    #: "difference" (target = a - b), "sum" (target = a + b + …) or "equal".
    kind: str
    target: str
    parts: list[str]
    holds: int
    rows: int

    @property
    def exact(self) -> bool:
        return self.holds == self.rows

    def text(self) -> str:
        joiner = {"difference": " − ", "sum": " + ", "equal": " = "}[self.kind]
        return f"{self.target} = {joiner.join(self.parts)}"


@dataclass
class Check:
    #: "grand_total", "subtotal" or "relation".
    kind: str
    subject: str
    ok: bool
    detail: str


@dataclass
class Profile:
    fingerprint: str
    title: str | None
    columns: list[ColumnProfile]
    relations: list[Relation] = field(default_factory=list)
    checks: list[Check] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    #: "new", "known" (same columns seen and confirmed before) or "confirmed".
    status: str = "new"
    #: What one row is: "deposit", "transaction", …
    row_label: str = "row"
    notes: str = ""

    def column(self, name: str) -> ColumnProfile | None:
        return next((c for c in self.columns if c.name == name), None)

    @property
    def checks_passed(self) -> bool:
        return all(c.ok for c in self.checks)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Profile:
        """The inverse of `to_dict`: a profile as it was saved, without reading the report again."""
        relation_keys = {"kind", "target", "parts", "holds", "rows"}
        return cls(
            fingerprint=data["fingerprint"], title=data.get("title"),
            columns=[ColumnProfile(**c) for c in data["columns"]],
            relations=[Relation(**{k: v for k, v in r.items() if k in relation_keys})
                       for r in data.get("relations", [])],
            checks=[Check(**c) for c in data.get("checks", [])],
            warnings=list(data.get("warnings", [])), status=data.get("status", "new"),
            row_label=data.get("row_label", "row"), notes=data.get("notes", ""),
        )

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        for relation, source in zip(data["relations"], self.relations, strict=True):
            relation["text"] = source.text()
            relation["exact"] = source.exact
        data["checks_passed"] = self.checks_passed
        return data


def _words(name: str) -> set[str]:
    return set(name.split("_"))


def _scaled(value: Any) -> int:
    if value is None:
        return 0
    return int((Decimal(str(value)) * 10000).to_integral_value())


def mine_relations(store: Store, table: str, numeric: list[str]) -> list[Relation]:
    """Find columns that are computed from other columns, by trying it on the rows.

    Three shapes are looked for: two columns that are always equal; a column that is
    the sum or difference of two others; a column that is the sum of a run of three or
    more neighbouring columns (a count per note adding up to a total). A relation that
    holds on nearly every row is kept too, with its count: the rows where it fails are
    worth a look.
    """
    if len(numeric) < 2:
        return []
    cols = ", ".join(quote(c) for c in numeric)
    _, rows = store.query(f"SELECT {cols} FROM {quote(table)} ORDER BY _row LIMIT {RELATION_ROWS}")
    n = len(rows)
    if n < 2:
        return []
    vectors = {name: tuple(_scaled(row[i]) for row in rows) for i, name in enumerate(numeric)}
    live = [c for c in numeric if any(vectors[c])]
    relations: list[Relation] = []

    # Equal columns: keep the first of each set as the one the others equal.
    first_with: dict[tuple, str] = {}
    duplicates: dict[str, str] = {}
    for name in live:
        seen = first_with.setdefault(vectors[name], name)
        if seen != name:
            duplicates[name] = seen
            relations.append(Relation("equal", name, [seen], n, n))
    distinct = [c for c in live if c not in duplicates]
    by_vector = {vectors[c]: c for c in distinct}

    def informative(*names: str) -> list[int]:
        """Rows where at least one of the columns is not zero: only these are evidence."""
        return [i for i in range(n) if any(vectors[c][i] for c in names)]

    enough = 2 if n < 10 else 3
    seen_triples: set[frozenset[str]] = set()
    for i, a in enumerate(distinct):
        for b in distinct[i + 1:]:
            evidence = informative(a, b)
            if len(evidence) < enough:
                continue
            total = tuple(x + y for x, y in zip(vectors[a], vectors[b], strict=True))
            target = by_vector.get(total)
            if target is None and len(evidence) >= 10:
                # Not exact: look for a column that agrees on nearly all of a spread of rows.
                probe = evidence[:: max(1, len(evidence) // 12)][:12]
                for c in distinct:
                    if c not in (a, b) and sum(vectors[c][r] == total[r] for r in probe) >= len(probe) - 1:
                        target = c
                        break
            if target is None or target in (a, b):
                continue
            triple = frozenset((a, b, target))
            if triple in seen_triples:
                continue
            seen_triples.add(triple)
            # Each part must earn its place: where it is not zero, the relation must hold.
            # (Otherwise two nearly equal columns "relate" through any column of zeros.)
            earned = True
            for part in (a, b):
                where = informative(part)
                wrong = sum(1 for r in where if total[r] != vectors[target][r])
                earned &= len(where) - wrong >= enough and wrong <= max(1, len(where) // 10)
            if not earned:
                continue
            misses = sum(1 for r in range(n) if total[r] != vectors[target][r])
            relations.append(_orient(a, b, target, n - misses, n))

    # A total that is the sum of a run of neighbouring columns.
    in_pair = {r.target for r in relations if r.kind == "sum"}
    for i in range(len(distinct)):
        running = list(vectors[distinct[i]])
        for j in range(i + 1, len(distinct)):
            running = [x + y for x, y in zip(running, vectors[distinct[j]], strict=True)]
            if j - i + 1 < 3:
                continue
            target = by_vector.get(tuple(running))
            if (target and target not in distinct[i:j + 1] and target not in in_pair
                    and len(informative(target)) >= enough):
                relations.append(Relation("sum", target, distinct[i:j + 1], n, n))
                in_pair.add(target)
    return relations


def _orient(a: str, b: str, total: str, holds: int, rows: int) -> Relation:
    """`total = a + b` can be read as `a = total - b`. A column named like a difference is one."""
    for part, other in ((a, b), (b, a)):
        if _words(part) & DIFF_WORDS:
            return Relation("difference", part, [total, other], holds, rows)
    return Relation("sum", total, [a, b], holds, rows)


def _role(column: dict, totalled: set[str], related: set[str], names: set[str] = frozenset()) -> str:
    kind, name = column["type"], column["name"]
    words = _words(name)
    if "no" in words and any(_words(other) - {"yes"} == words - {"no"} for other in names if "yes" in _words(other)):
        words = words - {"no"}  # "Responses: No" beside "Responses: Yes" is an answer, not a number
    non_null, distinct = column["non_null"], column["distinct"]
    if kind in ("date", "datetime"):
        return "date"
    if kind == "bool":
        return "flag"
    if kind in ("int", "decimal"):
        if name in totalled or name in related or kind == "decimal":
            return "measure"
        if words & ID_WORDS or column.get("id_like"):
            return "id" if non_null >= 5 and distinct * 10 >= non_null * 9 else "dimension"
        return "measure"
    if non_null >= 5 and distinct * 10 >= non_null * 9:
        longest = max((len(s) for s in column.get("samples", [])), default=0)
        return "text" if longest > 40 else "id"
    return "dimension"


def build(store: Store, table: str, layout: dict) -> Profile:
    """Read the columns' roles and relations off the loaded table, and check the reading."""
    columns = layout["columns"]
    numeric = [c["name"] for c in columns if c["type"] in ("int", "decimal")]
    totalled = {name for total in layout["totals"] for name in total["values"]}
    # Identifiers take no part in arithmetic; leave them out unless the report totals them.
    candidates = [
        c["name"] for c in columns
        if c["name"] in numeric and not (c["name"] not in totalled and _words(c["name"]) & ID_WORDS)
    ]
    relations = mine_relations(store, table, candidates)
    related = {name for r in relations if r.kind != "equal" for name in (r.target, *r.parts)}

    profiles: list[ColumnProfile] = []
    for column in columns:
        role = _role(column, totalled, related, {c["name"] for c in columns})
        profile = ColumnProfile(
            name=column["name"], header=column["header"], type=column["type"], role=role,
            non_null=column["non_null"], distinct=column["distinct"], min=column["min"], max=column["max"],
            samples=column["samples"], label=column["header"] or column["name"],
        )
        q = quote(column["name"])
        if role == "measure":
            profile.total = plain(store.query(f"SELECT coalesce(sum({q}), 0) FROM {quote(table)}")[1][0][0])
        if role in ("dimension", "flag", "id") and column["distinct"] <= MAX_LISTED_VALUES:
            _, rows = store.query(
                f"SELECT CAST({q} AS VARCHAR) FROM {quote(table)} WHERE {q} IS NOT NULL "
                f"GROUP BY 1 ORDER BY count(*) DESC, 1"
            )
            profile.values = [row[0] for row in rows]
        profiles.append(profile)

    result = Profile(
        fingerprint=layout["fingerprint"], title=layout.get("title"), columns=profiles,
        relations=relations, warnings=list(layout.get("warnings", [])),
    )
    # A relation that holds on every row confirms the reading. One that holds on nearly
    # every row is not a failed check: its exceptions are findings, reported by the audit.
    result.checks = check_totals(store, table, layout) + [
        Check("relation", r.text(), True, "holds on every row")
        for r in relations if r.kind != "equal" and r.exact
    ]
    for relation in relations:
        target = result.column(relation.target)
        if target is None or target.note:
            continue
        if relation.kind == "equal":
            target.note = f"always equal to {relation.parts[0]}"
        elif relation.exact:
            target.note = relation.text()
        else:
            target.note = f"{relation.text()} on {relation.holds} of {relation.rows} rows"
    return result


def check_totals(store: Store, table: str, layout: dict) -> list[Check]:
    """Do the data rows add up to the totals the report prints? The report checks our reading."""
    checks: list[Check] = []
    for total in layout["totals"]:
        names = [n for n in total["values"] if re.fullmatch(r"[^\W\d]\w*", n)]
        if not names:
            continue
        sums = ", ".join(f"coalesce(sum({quote(n)}), 0)" for n in names)
        where, params = "", []
        if total["covers"]:
            where, params = " WHERE _row BETWEEN ? AND ?", list(total["covers"])
        if total.get("part"):  # a list printed in halves: each half has rows and totals of its own
            part = quote(layout["columns"][-1]["name"])
            where += f"{' AND' if where else ' WHERE'} {part} = ?"
            params.append(total["part"])
        _, rows = store.query(f"SELECT {sums} FROM {quote(table)}{where}", params)
        wrong = []
        for name, added in zip(names, rows[0], strict=True):
            printed = Decimal(total["values"][name])
            if abs(Decimal(str(added)) - printed) > TOTAL_TOLERANCE:
                wrong.append(f"{name}: rows add up to {plain(Decimal(str(added)))}, the report prints {plain(printed)}")
        kind = "grand_total" if total["kind"] == "grand" else "subtotal"
        subject = f"'{total['label']}' (row {total['row']})"
        detail = f"{len(names)} column(s) add up to the printed figures" if not wrong else "; ".join(wrong)
        checks.append(Check(kind, subject, not wrong, detail))
    return checks


# ---------------------------------------------------------------- library --

#: What a person may set on a column, and so what is remembered.
_KEPT = ("role", "label", "synonyms", "note")


def _library_path(fingerprint: str):
    folder = work_dir() / "profiles"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{fingerprint}.json"


def remember(profile: Profile) -> None:
    """Keep what a person confirmed about this kind of report."""
    data = {
        "fingerprint": profile.fingerprint,
        "columns": {c.name: {k: getattr(c, k) for k in _KEPT} for c in profile.columns},
        "row_label": profile.row_label,
        "notes": profile.notes,
    }
    _library_path(profile.fingerprint).write_text(json.dumps(data, indent=2), encoding="utf-8")


def recall(profile: Profile) -> Profile:
    """Apply what was confirmed before to a report with the same, or nearly the same, columns."""
    path = _library_path(profile.fingerprint)
    saved = None
    if path.exists():
        saved = json.loads(path.read_text(encoding="utf-8"))
    else:
        # Reports of one kind can differ by a column or two (a denomination not present today).
        names = {c.name for c in profile.columns}
        best = 0.0
        for other in path.parent.glob("*.json"):
            candidate = json.loads(other.read_text(encoding="utf-8"))
            theirs = set(candidate["columns"])
            overlap = len(names & theirs) / max(1, len(names | theirs))
            if overlap >= 0.7 and overlap > best:
                best, saved = overlap, candidate
    if saved is None:
        return profile
    for column in profile.columns:
        kept = saved["columns"].get(column.name)
        if kept:
            for key in _KEPT:
                setattr(column, key, kept[key])
    profile.row_label = saved.get("row_label", profile.row_label)
    profile.notes = saved.get("notes", profile.notes)
    profile.status = "known"
    return profile


def apply_edits(profile: Profile, edits: dict[str, Any]) -> Profile:
    """A person's corrections: per-column role, label, synonyms and note; the row label; notes."""
    roles = {"measure", "id", "dimension", "date", "flag", "text"}
    for name, changes in (edits.get("columns") or {}).items():
        column = profile.column(name)
        if column is None:
            raise ValueError(f"no column called {name!r}")
        if "role" in changes:
            if changes["role"] not in roles:
                raise ValueError(f"not a role: {changes['role']!r}")
            if changes["role"] == "measure" and column.type not in ("int", "decimal"):
                raise ValueError(f"{name!r} is not a number and cannot be added up")
            column.role = changes["role"]
        if "label" in changes:
            column.label = str(changes["label"]).strip()[:80]
        if "synonyms" in changes:
            column.synonyms = [str(s).strip()[:40] for s in changes["synonyms"] if str(s).strip()][:12]
        if "note" in changes:
            column.note = str(changes["note"]).strip()[:300]
    if "row_label" in edits:
        profile.row_label = str(edits["row_label"]).strip()[:40] or "row"
    if "notes" in edits:
        profile.notes = str(edits["notes"]).strip()[:1000]
    profile.status = "confirmed"
    return profile
