"""Categorising a report: what kind of report it is, and what kind of thing each column holds.

The profile says what a column is *for* in a query (an amount to add up, a group, a
date). This module adds what it *means* to a manager: money or a quantity, a person or
a place, so that a brief can say "revenue by store" rather than "column 7 by column 2",
and so that the memory can be searched by kind ("the stock reports").

A category is a label, never a figure. It is worked out from the report's own evidence
where there is some (decimal places, ranges, roles) and from column names where there
is not, and every category carries the reasons it was given, so a person can see why
and correct it. Nothing here changes how a figure is computed.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from vera.profile import ColumnProfile, Profile

#: Words in a column name that say what a number is.
_MONEY = {"amount", "price", "cost", "revenue", "sales", "value", "net", "gross", "discount", "tax", "vat",
          "fee", "fees", "paid", "pay", "balance", "debit", "credit", "spend", "budget", "income", "expense",
          "expenses", "profit", "salary", "wage", "wages", "eur", "usd", "gbp", "cash", "deposit", "refund",
          "refunds", "charged", "declared", "counted", "diff", "turnover"}
_QUANTITY = {"qty", "quantity", "units", "unit", "hours", "items", "pieces", "pcs", "volume", "weight", "kg",
             "stock", "received", "issued", "opening", "closing", "headcount", "days", "visits", "orders"}
_PERCENT = {"pct", "percent", "percentage", "ratio", "share", "yield"}
#: Words that make a number a price or rate per unit: it is compared or averaged, never added up.
_PER_UNIT = {"price", "rate", "per", "avg", "average", "mean", "tariff"}
#: Words in a column name that say what a group or identifier names.
_ENTITY_WORDS = {
    "person": {"employee", "staff", "cashier", "teller", "claimant", "name", "manager", "owner", "agent", "rep",
               "salesperson", "user", "approver", "driver", "operator", "worker", "person"},
    "place": {"store", "branch", "region", "city", "site", "location", "country", "warehouse", "depot", "area",
              "zone", "office", "shop", "territory", "district"},
    "product": {"product", "item", "sku", "article", "service", "model", "brand", "material"},
    "account": {"account", "ledger", "gl", "centre", "center", "cost", "budget"},
    "party": {"customer", "client", "supplier", "vendor", "partner", "payee", "payer", "tenant"},
    "group": {"category", "type", "class", "department", "dept", "channel", "segment", "status", "rule",
              "division", "team", "line", "group", "kind"},
}
#: Words that point to a kind of report, with how strongly.
_REPORT_WORDS = {
    "sales": {"sales": 2, "revenue": 2, "customer": 1, "product": 1, "units": 1, "discount": 1, "order": 1,
              "invoice": 1, "store": 1},
    "finance": {"ledger": 2, "debit": 2, "credit": 2, "account": 1, "journal": 2, "posted": 1, "fee": 1,
                "transaction": 2, "charged": 1, "balance": 1},
    "inventory": {"stock": 2, "sku": 2, "warehouse": 2, "inventory": 2, "qty": 1, "received": 1, "issued": 1,
                  "reorder": 2},
    "workforce": {"hours": 2, "employee": 2, "timesheet": 2, "overtime": 2, "shift": 2, "pay": 1, "staff": 1,
                  "department": 1},
    "expenses": {"expense": 2, "claim": 2, "claimant": 2, "vat": 1, "receipt": 2, "mileage": 2, "reimburse": 2},
    "cash": {"deposit": 2, "counted": 2, "declared": 2, "cashier": 1, "till": 2, "seal": 1, "float": 1},
}
REPORT_KINDS = (*_REPORT_WORDS, "general")
#: What a manager would call the report kinds.
REPORT_NAMES = {"sales": "sales", "finance": "financial transactions", "inventory": "stock and inventory",
                "workforce": "staff time and pay", "expenses": "expense claims", "cash": "cash handling",
                "general": "general"}


@dataclass
class ColumnCategory:
    name: str
    #: For numbers: "money", "quantity", "percent", "rate" (a price or rate per unit), "number".
    #: For groups: "person", "place", "product", "account", "party", "group", "other".
    #: Else "identifier", "period", "flag", "text".
    category: str
    #: Why: the evidence or the words that decided it.
    reasons: list[str] = field(default_factory=list)


@dataclass
class Categories:
    #: One of REPORT_KINDS.
    report: str
    #: 0 to 1: how clearly the words point to that kind.
    confidence: float
    reasons: list[str]
    columns: list[ColumnCategory]

    def of(self, name: str) -> str | None:
        return next((c.category for c in self.columns if c.name == name), None)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Categories:
        return cls(data["report"], data["confidence"], list(data["reasons"]),
                   [ColumnCategory(**c) for c in data["columns"]])


def words(text: str) -> set[str]:
    return {w for w in re.split(r"[^a-z0-9]+", text.lower()) if w}


def _places(text: str | None) -> int | None:
    if text is None:
        return None
    try:
        exponent = Decimal(str(text)).normalize().as_tuple().exponent
    except InvalidOperation:
        return None
    return max(0, -exponent) if isinstance(exponent, int) else None


def _number_category(column: ColumnProfile, named: set[str]) -> ColumnCategory:
    hits = {kind: sorted(named & vocabulary) for kind, vocabulary in
            (("percent", _PERCENT), ("quantity", _QUANTITY), ("money", _MONEY))}
    # A name that says percent or quantity outranks one that merely sounds like money ("unit price" is money).
    per_unit = sorted(named & _PER_UNIT) or (["unit cost"] if {"unit", "cost"} <= named else [])
    if per_unit:
        return ColumnCategory(column.name, "rate", [f"named '{w}': a price or rate per unit, not added up"
                                                    for w in per_unit])
    if "%" in column.header and not hits["percent"]:
        hits["percent"] = ["%"]
    if hits["percent"] and not hits["money"]:
        return ColumnCategory(column.name, "percent", [f"named '{w}'" for w in hits["percent"]])
    if hits["quantity"] and not (hits["money"] and column.type == "decimal"):
        return ColumnCategory(column.name, "quantity", [f"named '{w}'" for w in hits["quantity"]])
    if hits["money"]:
        return ColumnCategory(column.name, "money", [f"named '{w}'" for w in hits["money"]])
    places = [p for p in (_places(column.min), _places(column.max), *map(_places, column.samples))
              if p is not None]
    if column.type == "decimal" and places and max(places) <= 2:
        return ColumnCategory(column.name, "money", ["decimal with at most 2 places"])
    if column.type == "int":
        return ColumnCategory(column.name, "quantity", ["whole numbers"])
    return ColumnCategory(column.name, "number", ["no evidence of a unit"])


def column_category(column: ColumnProfile) -> ColumnCategory:
    named = words(" ".join([column.name, column.header, column.label, *column.synonyms]))
    if column.role == "date":
        return ColumnCategory(column.name, "period", [f"{column.type} values"])
    if column.role == "flag":
        return ColumnCategory(column.name, "flag", ["yes/no values"])
    if column.role == "measure":
        return _number_category(column, named)
    if column.role == "text":
        return ColumnCategory(column.name, "text", ["long free text"])
    for kind, vocabulary in _ENTITY_WORDS.items():
        found = sorted(named & vocabulary)
        if found:
            if column.role == "id" and kind not in ("person", "product", "party"):
                break
            return ColumnCategory(column.name, kind, [f"named '{w}'" for w in found])
    if column.role == "id":
        return ColumnCategory(column.name, "identifier", ["a different value on nearly every row"])
    return ColumnCategory(column.name, "other", ["a group with no telling name"])


def categorize(profile: Profile, file_name: str = "") -> Categories:
    """What kind of report this is, and what each column holds."""
    columns = [column_category(c) for c in profile.columns]
    vocabulary = words(" ".join([profile.title or "", file_name, profile.row_label,
                                 *(f"{c.name} {c.header} {c.label}" for c in profile.columns)]))
    scores: dict[str, int] = {}
    matched: dict[str, list[str]] = {}
    for kind, weights in _REPORT_WORDS.items():
        found = sorted(w for w in weights if w in vocabulary or f"{w}s" in vocabulary)
        scores[kind] = sum(weights[w] for w in found)
        matched[kind] = found
    best = max(scores, key=lambda k: (scores[k], k == "general"))
    total = sum(scores.values())
    if scores[best] < 3:
        reasons = ["no kind of report is clearly named in the title or columns"]
        return Categories("general", 0.0, reasons, columns)
    confidence = round(scores[best] / total, 2) if total else 0.0
    return Categories(best, confidence, [f"mentions '{w}'" for w in matched[best]], columns)
