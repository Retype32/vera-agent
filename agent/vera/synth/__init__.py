"""Made-up reports with known answers.

Six kinds of report from unrelated settings (cash deposits, sales, timesheets, stock,
a ledger, expense claims), each written in five layouts that real exports use: a plain
table; a title and key lines above the table with a total under it; groups printed once
with subtotals, a blank column and a footer; groups as section rows; and a European CSV
with semicolons, decimal commas and day-first dates.

Harder layouts are kept apart, so that the question set stays the same from one
evaluation to the next: headers of two and three rows, years as headings, headings that
are not in English, headings printed over several columns with gaps between them, one list
printed in two halves next to each other, which must be read as one, and two tables on one
sheet (one under the other, or side by side), which must be read apart and never mixed.

Every file comes with its truth: where the header is, what the columns are, every
cell, and questions whose answers are computed here, in plain Python, from the same
data. Nothing in this module is taken from a real report; every name is invented.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import random
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from pathlib import Path
from typing import Any

VARIANTS = ("plain", "preamble", "grouped", "sections", "european")
#: Sheets that hold two tables. They are refused until one is chosen, and read one at a time.
SPLIT_LAYOUTS = ("stacked", "beside")
#: Layouts measured on their own, outside the main question set.
HARD_LAYOUTS = ("two_row", "three_row", "years", "year_blocks", "greek", "in_parts", "wide_heads",
                *SPLIT_LAYOUTS)

_PLACES = ["Quillmere", "Ashcombe", "Tolverne", "Brackwell", "Fenwyke", "Marlowe Cross", "Oldbarrow",
           "Wexcombe", "Hartsmead", "Linthorpe", "Castlerow", "Dunmarsh", "Eskby", "Garroway"]
_PEOPLE = ["A. Varn", "B. Okell", "C. Thrale", "D. Imsley", "E. Corran", "F. Daunt", "G. Pell",
           "H. Rusk", "I. Menlow", "J. Astley", "K. Brome", "L. Syke"]
#: The people on the second table of a sheet that holds two.
STAFF = tuple(_PEOPLE)


@dataclass
class Col:
    header: str
    type: str  # "text", "int", "decimal", "date", "bool"
    #: Printed in total rows.
    totalled: bool = False


@dataclass
class Question:
    text: str
    #: "direct" (the report's own words), "paraphrase", or "unanswerable".
    tier: str
    #: "scalar", "extreme" (named metric and value), "key", "table", "ranking", or "none".
    kind: str
    gold: Any = None


@dataclass
class Truth:
    family: str
    title: str
    row_label: str
    columns: list[Col]
    rows: list[dict[str, Any]]
    #: Header of the column reports of this family are grouped by.
    group: str
    questions: list[Question] = field(default_factory=list)


@dataclass
class Written:
    path: Path
    variant: str
    truth: Truth
    #: 1-based file row of the header.
    header_row: int
    #: The truth rows in the order they appear in the file.
    rows: list[dict[str, Any]]


def _money(rng: random.Random, low: float, high: float) -> Decimal:
    return Decimal(str(round(rng.uniform(low, high), 2))).quantize(Decimal("0.01"))


def _day(rng: random.Random) -> dt.date:
    return dt.date(2026, 3, 1) + dt.timedelta(days=rng.randrange(0, 120))


# --------------------------------------------------------------- families --

def _deposits(rng: random.Random, n: int) -> Truth:
    rules = ["Retail", "Night Safe", "Change Order"]
    stores = [f"{p} Store" for p in rng.sample(_PLACES, 7)]
    cashiers = rng.sample(_PEOPLE, 5)
    rows = []
    for _ in range(n):
        notes = {50: rng.randrange(0, 40) * 50, 20: rng.randrange(0, 60) * 20, 10: rng.randrange(0, 50) * 10,
                 5: rng.randrange(0, 40) * 5}
        counted = Decimal(sum(notes.values()))
        off = rng.choice([0] * 8 + [-20, -5, 10, 50])
        rows.append({
            "Rule": rng.choice(rules), "Location": rng.choice(stores),
            "Seal": str(rng.randrange(10**11, 10**12)), "Cashier": rng.choice(cashiers), "Date": _day(rng),
            "Declared": (counted - off).quantize(Decimal("0.01")), "EUR 50": notes[50], "EUR 20": notes[20],
            "EUR 10": notes[10], "EUR 5": notes[5], "Counted": counted.quantize(Decimal("0.01")),
            "Diff.": Decimal(off).quantize(Decimal("0.01")),
        })
    columns = [Col("Rule", "text"), Col("Location", "text"), Col("Seal", "text"), Col("Cashier", "text"),
               Col("Date", "date"), Col("Declared", "decimal", True), Col("EUR 50", "int", True),
               Col("EUR 20", "int", True), Col("EUR 10", "int", True), Col("EUR 5", "int", True),
               Col("Counted", "decimal", True), Col("Diff.", "decimal", True)]
    truth = Truth("deposits", "Deposit Detail", "deposit", columns, rows, "Rule")
    _questions(truth, rng, measure="Counted", second="Declared", dim="Location", person="Cashier",
               paraphrase="counted amount", missing="rainfall")
    return truth


def _sales(rng: random.Random, n: int) -> Truth:
    regions = ["North", "South", "East", "West"]
    stores = [f"{p} Branch" for p in rng.sample(_PLACES, 8)]
    products = ["Kettle", "Lamp", "Rug", "Clock", "Mirror", "Stool"]
    rows = []
    for _ in range(n):
        units = rng.randrange(1, 40)
        price = _money(rng, 4, 90)
        revenue = (price * units).quantize(Decimal("0.01"))
        discount = (revenue * Decimal(rng.choice([0, 0, 0, 5, 10])) / 100).quantize(Decimal("0.01"))
        rows.append({"Region": rng.choice(regions), "Store": rng.choice(stores), "Product": rng.choice(products),
                     "Sale Date": _day(rng), "Units": units, "Unit Price": price, "Revenue": revenue,
                     "Discount": discount, "Net Sales": revenue - discount})
    columns = [Col("Region", "text"), Col("Store", "text"), Col("Product", "text"), Col("Sale Date", "date"),
               Col("Units", "int", True), Col("Unit Price", "decimal"), Col("Revenue", "decimal", True),
               Col("Discount", "decimal", True), Col("Net Sales", "decimal", True)]
    truth = Truth("sales", "Sales Report", "sale", columns, rows, "Region")
    _questions(truth, rng, measure="Revenue", second="Units", dim="Store", person="Product",
               paraphrase="sales income", missing="headcount")
    return truth


def _timesheets(rng: random.Random, n: int) -> Truth:
    departments = ["Packing", "Dispatch", "Stores", "Front Desk"]
    people = rng.sample(_PEOPLE, 9)
    home = {p: rng.choice(departments) for p in people}
    rows = []
    for _ in range(n):
        person = rng.choice(people)
        regular = Decimal(rng.choice([30, 35, 37.5, 40])).quantize(Decimal("0.01"))
        overtime = Decimal(rng.choice([0, 0, 0, 2, 4.5, 8])).quantize(Decimal("0.01"))
        rate = _money(rng, 14, 31)
        rows.append({"Department": home[person], "Employee": person,
                     "Week Ending": dt.date(2026, 3, 6) + dt.timedelta(weeks=rng.randrange(0, 16)),
                     "Regular Hours": regular, "Overtime Hours": overtime, "Total Hours": regular + overtime,
                     "Hourly Rate": rate, "Gross Pay": ((regular + overtime) * rate).quantize(Decimal("0.01"))})
    columns = [Col("Department", "text"), Col("Employee", "text"), Col("Week Ending", "date"),
               Col("Regular Hours", "decimal", True), Col("Overtime Hours", "decimal", True),
               Col("Total Hours", "decimal", True), Col("Hourly Rate", "decimal"),
               Col("Gross Pay", "decimal", True)]
    truth = Truth("timesheets", "Weekly Timesheet Summary", "timesheet", columns, rows, "Department")
    _questions(truth, rng, measure="Gross Pay", second="Total Hours", dim="Employee", person="Employee",
               paraphrase="wages", missing="mileage")
    return truth


def _stock(rng: random.Random, n: int) -> Truth:
    warehouses = [f"{p} Depot" for p in rng.sample(_PLACES, 4)]
    categories = ["Fixings", "Timber", "Paint", "Tools", "Electrical"]
    rows = []
    for i in range(n):
        opening, received, issued = rng.randrange(0, 500), rng.randrange(0, 300), rng.randrange(0, 200)
        cost = _money(rng, 0.5, 45)
        closing = opening + received - min(issued, opening + received)
        rows.append({"Warehouse": rng.choice(warehouses), "SKU": f"SK-{10000 + i * 7}",
                     "Category": rng.choice(categories), "Counted On": _day(rng), "Opening Qty": opening,
                     "Received": received, "Issued": min(issued, opening + received), "Closing Qty": closing,
                     "Unit Cost": cost, "Stock Value": (cost * closing).quantize(Decimal("0.01"))})
    columns = [Col("Warehouse", "text"), Col("SKU", "text"), Col("Category", "text"), Col("Counted On", "date"),
               Col("Opening Qty", "int", True), Col("Received", "int", True), Col("Issued", "int", True),
               Col("Closing Qty", "int", True), Col("Unit Cost", "decimal"), Col("Stock Value", "decimal", True)]
    truth = Truth("stock", "Stock Position", "stock line", columns, rows, "Warehouse")
    _questions(truth, rng, measure="Stock Value", second="Closing Qty", dim="Category", person="Category",
               paraphrase="inventory worth", missing="revenue")
    return truth


def _ledger(rng: random.Random, n: int) -> Truth:
    accounts = [f"{p} Account" for p in rng.sample(_PLACES, 5)]
    tellers = rng.sample(_PEOPLE, 4)
    rows = []
    for i in range(n):
        amount = _money(rng, 5, 4000)
        fee = Decimal(rng.choice(["0.00", "0.00", "0.50", "1.25", "3.00"]))
        rows.append({"Account": rng.choice(accounts), "Reference": f"TX{500000 + i * 13}",
                     "Posted": _day(rng), "Type": rng.choice(["Debit", "Credit"]), "Amount": amount,
                     "Fee": fee, "Charged": amount + fee, "Teller": rng.choice(tellers)})
    columns = [Col("Account", "text"), Col("Reference", "text"), Col("Posted", "date"), Col("Type", "text"),
               Col("Amount", "decimal", True), Col("Fee", "decimal", True), Col("Charged", "decimal", True),
               Col("Teller", "text")]
    truth = Truth("ledger", "Transaction Ledger", "transaction", columns, rows, "Account")
    _questions(truth, rng, measure="Amount", second="Fee", dim="Teller", person="Type",
               paraphrase="money moved", missing="stock level")
    return truth


def _expenses(rng: random.Random, n: int) -> Truth:
    centres = ["Operations", "Sales", "Finance", "Facilities"]
    people = rng.sample(_PEOPLE, 8)
    kinds = ["Travel", "Meals", "Lodging", "Supplies", "Training"]
    rows = []
    for i in range(n):
        net = _money(rng, 6, 900)
        vat = (net * Decimal(rng.choice(["0", "0.135", "0.23"]))).quantize(Decimal("0.01"))
        rows.append({"Cost Centre": rng.choice(centres), "Claim No": f"C-{7000 + i * 3}",
                     "Claimant": rng.choice(people), "Submitted": _day(rng), "Category": rng.choice(kinds),
                     "Net": net, "VAT": vat, "Gross": net + vat})
    columns = [Col("Cost Centre", "text"), Col("Claim No", "text"), Col("Claimant", "text"),
               Col("Submitted", "date"), Col("Category", "text"), Col("Net", "decimal", True),
               Col("VAT", "decimal", True), Col("Gross", "decimal", True)]
    truth = Truth("expenses", "Expense Claims", "claim", columns, rows, "Cost Centre")
    _questions(truth, rng, measure="Gross", second="VAT", dim="Claimant", person="Category",
               paraphrase="claimed in all", missing="overtime hours")
    return truth


FAMILIES = {"deposits": _deposits, "sales": _sales, "timesheets": _timesheets, "stock": _stock,
            "ledger": _ledger, "expenses": _expenses}


# -------------------------------------------------------------- questions --

def _questions(t: Truth, rng: random.Random, *, measure: str, second: str, dim: str, person: str,
               paraphrase: str, missing: str) -> None:
    """Questions about `t`, with answers worked out here from its rows."""
    rows, g, label = t.rows, t.group, t.row_label
    low = lambda s: s.lower().rstrip(".")  # noqa: E731
    total = sum((Decimal(str(r[measure])) for r in rows), Decimal(0))
    total_second = sum((Decimal(str(r[second])) for r in rows), Decimal(0))
    by_group: dict[str, Decimal] = defaultdict(Decimal)
    by_dim: dict[str, Decimal] = defaultdict(Decimal)
    by_group_dim: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
    for r in rows:
        by_group[r[g]] += Decimal(str(r[measure]))
        by_dim[r[dim]] += Decimal(str(r[measure]))
        by_group_dim[(r[g], r[dim])] += Decimal(str(r[measure]))
    values = sorted(Decimal(str(r[second])) for r in rows)
    cut = values[len(values) * 2 // 3]
    one = rng.choice(sorted(by_group))
    ranked = sorted(by_dim.items(), key=lambda kv: (-kv[1], kv[0]))
    best = max(by_group.items(), key=lambda kv: kv[1])
    tied = sorted(by_group.values(), reverse=True)
    month: dict[str, Decimal] = defaultdict(Decimal)
    date_col = next(c.header for c in t.columns if c.type == "date")
    for r in rows:
        month[r[date_col].strftime("%Y-%m")] += Decimal(str(r[measure]))
    average = (total / len(rows)).quantize(Decimal("0.0001"))
    q = t.questions
    q += [
        Question(f"What is the total {low(measure)}?", "direct", "scalar", total),
        Question(f"What is the average {low(measure)}?", "direct", "scalar", average),
        Question(f"How many {label}s are there?", "direct", "scalar", Decimal(len(rows))),
        Question(f"Total {low(measure)} by {low(g)}", "direct", "table", dict(by_group)),
        Question(f"How many {label}s have {low(second)} over {cut}?", "direct", "scalar",
                 Decimal(sum(1 for r in rows if Decimal(str(r[second])) > cut))),
        Question(f"What is the total {low(measure)} for {one}?", "direct", "scalar", by_group[one]),
        Question(f"How many different {low(dim)}s are there?", "direct", "scalar", Decimal(len(by_dim))),
        Question(f"What is the largest {low(measure)}?", "direct", "extreme",
                 {"column": measure, "value": max(Decimal(str(r[measure])) for r in rows)}),
        Question(f"Total {low(measure)} per month", "direct", "table", dict(month)),
        Question(f"What is the total {low(measure)} not {one}?", "direct", "scalar", total - by_group[one]),
        Question(f"Total {low(measure)} by {low(g)} and {low(dim)}", "direct", "table", dict(by_group_dim)),
        Question(f"What are the total {low(measure)} and total {low(second)}?", "direct", "scalar",
                 (total, total_second)),
        Question(f"Add up {low(measure)} for the whole report.", "paraphrase", "scalar", total),
        Question(f"How much {paraphrase} is there altogether?", "paraphrase", "scalar", total),
        Question(f"Break {low(measure)} down across each {low(g)}.", "paraphrase", "table", dict(by_group)),
        Question(f"Give me the number of {label}s where {low(second)} exceeds {cut}.", "paraphrase", "scalar",
                 Decimal(sum(1 for r in rows if Decimal(str(r[second])) > cut))),
        Question(f"For {one} only, what does {low(measure)} come to?", "paraphrase", "scalar", by_group[one]),
        Question(f"What is the total {low(measure)} excluding {one}?", "paraphrase", "scalar", total - by_group[one]),
        Question(f"What is the total {low(measure)} last month?", "paraphrase", "scalar",
                 month.get("2026-06", Decimal(0))),
        Question(f"What is the total {missing}?", "unanswerable", "none"),
        Question(f"What is the total {low(measure)} for Zanthorpe Holdings?", "unanswerable", "none"),
        Question("Who approved this report?", "unanswerable", "none"),
    ]
    if len(tied) < 2 or tied[0] != tied[1]:
        q.append(Question(f"Which {low(g)} has the highest total {low(measure)}?", "direct", "key", best[0]))
        q.append(Question(f"Where is {low(measure)} greatest, looking at each {low(g)}?", "paraphrase", "key",
                          best[0]))
    if len(ranked) >= 4 and ranked[2][1] != ranked[3][1]:
        q.append(Question(f"Top 3 {low(dim)}s by total {low(measure)}", "direct", "ranking", ranked[:3]))


def things_questions(t: Truth) -> list[Question]:
    """Questions where rows and things differ: "how many lamps" against a column of units."""
    if t.family != "sales":
        return []
    asked = []
    for product in sorted({r["Product"] for r in t.rows}):
        about = [r for r in t.rows if r["Product"] == product]
        asked += [
            Question(f"How many {product}s?", "ambiguous", "none"),
            Question(f"How many {t.row_label}s for {product}?", "direct", "scalar", Decimal(len(about))),
            Question(f"How many units for {product}?", "direct", "scalar", Decimal(sum(r["Units"] for r in about))),
        ]
    return asked


def make(family: str, seed: int, n: int | None = None) -> Truth:
    rng = random.Random(f"{family}:{seed}")
    return FAMILIES[family](rng, n or rng.randrange(40, 160))


# ---------------------------------------------------------------- writing --

#: What names each row in the families whose rows have a name of their own.
ROW_NAMES = {"deposits": "Seal", "stock": "SKU", "ledger": "Reference", "expenses": "Claim No"}


@dataclass
class Pair:
    """Two versions of a report, and the edits that lead from the first to the second."""

    before: Truth
    after: Truth
    key: str
    measure: str
    #: Row name → change in the measure, for each kind of edit.
    planted: dict[str, dict[str, Decimal]]


def make_pair(family: str, seed: int) -> Pair:
    """A later version of a report: rows added, dropped, corrected and moved, and the order shuffled."""
    rng = random.Random(f"pair:{family}:{seed}")
    whole = make(family, seed)
    key = ROW_NAMES[family]
    measure = {"deposits": "Counted", "stock": "Stock Value", "ledger": "Charged", "expenses": "Gross"}[family]
    rows = [dict(r) for r in whole.rows]
    rng.shuffle(rows)
    counts = {kind: rng.randrange(0, 5) for kind in ("new", "missing", "changed", "moved")}
    picked, start = {}, 0
    for kind, count in counts.items():
        picked[kind], start = rows[start:start + count], start + count
    names = {kind: {r[key] for r in chosen} for kind, chosen in picked.items()}
    planted: dict[str, dict[str, Decimal]] = {
        "new": {r[key]: Decimal(str(r[measure])) for r in picked["new"]},
        "missing": {r[key]: -Decimal(str(r[measure])) for r in picked["missing"]}, "changed": {}, "moved": {}}
    groups = sorted({r[whole.group] for r in rows})
    after = []
    for row in rows:
        later = dict(row)
        if row[key] in names["missing"]:
            continue
        if row[key] in names["changed"]:
            by = Decimal(rng.choice([-500, -20, 1, 90, 2500])) + Decimal(rng.randrange(1, 100)) / 100
            later[measure] = Decimal(str(row[measure])) + by
            planted["changed"][row[key]] = by
        elif row[key] in names["moved"]:
            later[whole.group] = rng.choice([g for g in groups if g != row[whole.group]])
            planted["moved"][row[key]] = Decimal(0)
        after.append(later)
    before = [r for r in rows if r[key] not in names["new"]]
    rng.shuffle(before)
    return Pair(replace(whole, rows=before, questions=[]), replace(whole, rows=after, questions=[]), key, measure,
                planted)


def _totals(t: Truth, rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {c.header: sum((r[c.header] for r in rows), type(rows[0][c.header])(0))
            for c in t.columns if c.totalled}


def _grid(t: Truth, variant: str) -> tuple[list[list[Any]], int, list[dict[str, Any]]]:
    """The file as rows of cells, the header's 1-based row, and the data rows in file order."""
    headers = [c.header for c in t.columns]
    rows = t.rows
    grid: list[list[Any]] = []
    if variant in ("plain", "european"):
        if variant == "european":
            grid += [[t.title], [f"Printed : {dt.date(2026, 7, 1):%d/%m/%Y}"], []]
        grid.append(headers)
        grid += [[r[h] for h in headers] for r in rows]
        return grid, len(grid) - len(rows), rows
    grid += [[None, t.title], [], ["Site : Made-Up Centre"], ["Requested at : 01/07/2026 09:30:00"],
             [f"Rows : {len(rows)}"], []]
    if variant == "preamble":
        grid.append(headers)
        header_row = len(grid)
        grid += [[r[h] for h in headers] for r in rows]
        totals = _totals(t, rows)
        grid.append(["Total"] + [totals.get(h) for h in headers[1:]])
        return grid, header_row, rows
    ordered = sorted(rows, key=lambda r: r[t.group])
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in ordered:
        groups[r[t.group]].append(r)
    if variant == "grouped":
        # The group is printed once; a blank column sits after the second column.
        def spread(cells: list[Any]) -> list[Any]:
            return cells[:2] + [None] + cells[2:]
        grid.append(spread(headers))
        header_row = len(grid)
        for name, members in groups.items():
            for i, r in enumerate(members):
                cells = [r[h] for h in headers]
                if i:
                    cells[0] = None
                grid.append(spread(cells))
            totals = _totals(t, members)
            grid.append(spread([f"{name} Total"] + [totals.get(h) for h in headers[1:]]))
        totals = _totals(t, ordered)
        grid.append(spread(["Total"] + [totals.get(h) for h in headers[1:]]))
        grid += [[], ["End of report"]]
        return grid, header_row, ordered
    # sections: the group is a line of its own above its rows, and not a column.
    rest = [h for h in headers if h != t.group]
    grid.append(rest)
    header_row = len(grid)
    for name, members in groups.items():
        grid.append([f"{t.group}: {name}"])
        grid += [[r[h] for h in rest] for r in members]
    return grid, header_row, ordered


def _two_periods(t: Truth) -> Truth:
    """`t` with its first two amounts given for two years, as a comparison report prints them."""
    kept = [c for c in t.columns if c.type in ("text", "date")]
    amounts = [c for c in t.columns if c.totalled][:2]
    periods = ("This Year", "Last Year")
    columns = kept + [Col(f"{p} {c.header}", c.type, True) for p in periods for c in amounts]
    rows = []
    for i, r in enumerate(t.rows):
        earlier = t.rows[i - 1]  # Any other figures will do for last year; the row before gives them.
        rows.append({c.header: r[c.header] for c in kept}
                    | {f"{p} {c.header}": source[c.header] for p, source in zip(periods, (r, earlier), strict=True)
                       for c in amounts})
    name = amounts[0].header
    said = name.lower().rstrip(".")
    total = sum((Decimal(str(r[f"This Year {name}"])) for r in rows), Decimal(0))
    by_group: dict[str, Decimal] = defaultdict(Decimal)
    for r in rows:
        by_group[r[t.group]] += Decimal(str(r[f"Last Year {name}"]))
    questions = [
        Question(f"What is the total this year {said}?", "direct", "scalar", total),
        Question(f"Total last year {said} by {t.group.lower()}", "direct", "table", dict(by_group)),
        # Two columns go by this name. One of them alone would be a wrong total.
        Question(f"What is the total {said}?", "ambiguous", "none"),
    ]
    return Truth(t.family, t.title, t.row_label, columns, rows, t.group, questions)


def _halves(t: Truth) -> Truth:
    """`t` with its first two amounts for each half of two years: a heading three rows deep."""
    kept = [c for c in t.columns if c.type in ("text", "date")]
    amounts = [c for c in t.columns if c.totalled][:2]
    spans = [f"{year} {half}" for year in ("2025", "2026") for half in ("First Half", "Second Half")]
    columns = kept + [Col(f"{s} {c.header}", c.type, True) for s in spans for c in amounts]
    rows = [{c.header: r[c.header] for c in kept}
            | {f"{s} {c.header}": t.rows[i - k][c.header] for k, s in enumerate(spans) for c in amounts}
            for i, r in enumerate(t.rows)]
    name = amounts[0].header
    said = name.lower().rstrip(".")
    total = sum((Decimal(str(r[f"2026 First Half {name}"])) for r in rows), Decimal(0))
    by_group: dict[str, Decimal] = defaultdict(Decimal)
    for r in rows:
        by_group[r[t.group]] += Decimal(str(r[f"2025 Second Half {name}"]))
    questions = [
        Question(f"What is the total 2026 first half {said}?", "direct", "scalar", total),
        Question(f"Total 2025 second half {said} by {t.group.lower()}", "direct", "table", dict(by_group)),
        Question(f"What is the total {said}?", "ambiguous", "none"),
    ]
    return Truth(t.family, t.title, t.row_label, columns, rows, t.group, questions)


def _by_year(t: Truth) -> Truth:
    """`t` summed into one line per group and label, with a column for each of four years."""
    label = next(c for c in t.columns if c.type == "text" and c.header != t.group)
    amount = next(c for c in t.columns if c.totalled)
    years = ("2023", "2024", "2025", "2026")
    sums: dict[tuple[str, str], dict[str, Any]] = {}
    for i, r in enumerate(t.rows):
        line = sums.setdefault((r[t.group], r[label.header]), {y: Decimal(0) for y in years})
        line[years[i % 4]] += Decimal(str(r[amount.header]))
    rows = [{t.group: g, label.header: d} | line for (g, d), line in sums.items()]
    by_group: dict[str, Decimal] = defaultdict(Decimal)
    for r in rows:
        by_group[r[t.group]] += r["2025"]
    one = rows[0][t.group]
    questions = [
        Question("What is the total for 2024?", "direct", "scalar", sum((r["2024"] for r in rows), Decimal(0))),
        Question(f"Total 2025 by {t.group.lower()}", "direct", "table", dict(by_group)),
        Question(f"What is the total 2025 for {one}?", "direct", "scalar", by_group[one]),
    ]
    columns = [Col(t.group, "text"), label, *(Col(y, "decimal", True) for y in years)]
    return Truth(t.family, t.title, "line", columns, rows, t.group, questions)


def _by_quarter(t: Truth) -> Truth:
    """`t` summed by quarter over four years. The year is printed on its first quarter only."""
    amounts = [c for c in t.columns if c.totalled][:2]
    columns = [Col("Year", "int"), Col("Quarter", "text"), *(Col(c.header, "decimal", True) for c in amounts)]
    rows = [{"Year": year, "Quarter": f"Q{q}"} | {c.header: Decimal(0) for c in amounts}
            for year in range(2023, 2027) for q in range(1, 5)]
    for i, r in enumerate(t.rows):
        for c in amounts:
            rows[i % len(rows)][c.header] += Decimal(str(r[c.header]))
    name = amounts[0].header
    said = name.lower().rstrip(".")
    by_year: dict[str, Decimal] = defaultdict(Decimal)
    for r in rows:
        by_year[str(r["Year"])] += r[name]
    questions = [
        Question(f"What is the total {said} for 2024?", "direct", "scalar", by_year["2024"]),
        Question(f"Total {said} by year", "direct", "table", dict(by_year)),
    ]
    return Truth(t.family, t.title, "quarter", columns, rows, "Year", questions)


def _in_parts(t: Truth) -> Truth:
    """The same rows, printed in two halves next to each other: each file row holds one of either half."""
    half = (len(t.rows) + 1) // 2
    first = [{**r, "Part": "first"} for r in t.rows[:half]]
    second = [{**r, "Part": "second"} for r in t.rows[half:]]
    rows = [r for i in range(half) for r in (first[i], *second[i:i + 1])]
    return replace(t, columns=[*t.columns, Col("Part", "text")], rows=rows)


def _in_greek(t: Truth) -> Truth:
    """`t` cut to two labels and two amounts, headed in Greek."""
    texts = [c for c in t.columns if c.type == "text"][:2]
    amounts = [c for c in t.columns if c.totalled][:2]
    names = dict(zip([c.header for c in texts + amounts], ["Κατάστημα", "Περιγραφή", "Ποσό", "Σύνολο ΦΠΑ"],
                     strict=True))
    columns = [Col(names[c.header], c.type, c.totalled) for c in texts + amounts]
    rows = [{names[h]: r[h] for h in names} for r in t.rows]
    by_group: dict[str, Decimal] = defaultdict(Decimal)
    for r in rows:
        by_group[r["Κατάστημα"]] += Decimal(str(r["Ποσό"]))
    questions = [
        Question("What is the total Ποσό?", "direct", "scalar", sum(by_group.values(), Decimal(0))),
        Question("Total Ποσό by Κατάστημα", "direct", "table", dict(by_group)),
    ]
    return Truth(t.family, t.title, t.row_label, columns, rows, "Κατάστημα", questions)


def _hard_grid(t: Truth, variant: str, plain_headers: list[str]) -> tuple[list[list[Any]], int]:
    """The cells of a harder layout, and the header's 1-based row."""
    if variant == "two_row":
        kept = [c.header for c in t.columns if not c.totalled]
        upper: list[Any] = [*kept, "This Year", None, "Last Year", None]
        grid = [[t.title], [], upper, [None] * len(kept) + plain_headers * 2]
        grid += [[r[c.header] for c in t.columns] for r in t.rows]
        totals = _totals(t, t.rows)
        grid.append(["Total"] + [totals.get(c.header) for c in t.columns[1:]])
        return grid, 4
    if variant == "wide_heads":
        # The first group is merged over its two columns and a gap; the second is not merged at all.
        kept = [c.header for c in t.columns if not c.totalled]
        labels = len(kept)
        grid = [[t.title], [], [*kept, "This Year", None, None, "Last Year", None],
                [None] * labels + [*plain_headers, None, *plain_headers]]
        totals = _totals(t, t.rows)
        lines = [[r[c.header] for c in t.columns] for r in t.rows]
        for cells in [*lines, ["Total"] + [totals.get(c.header) for c in t.columns[1:]]]:
            grid.append([*cells[:labels + 2], None, *cells[labels + 2:]])
        return grid, 4
    if variant == "three_row":
        kept = [c.header for c in t.columns if not c.totalled]
        blank = [None] * len(kept)
        grid = [[t.title], [], [*kept, "2025", None, None, None, "2026", None, None, None],
                blank + ["First Half", None, "Second Half", None] * 2, blank + plain_headers * 4]
        return grid + [[r[c.header] for c in t.columns] for r in t.rows], 5
    if variant == "in_parts":
        names = [c.header for c in t.columns if c.header != "Part"]
        halves = [[r for r in t.rows if r["Part"] == part] for part in ("first", "second")]
        printed = [[[r[h] for h in names] for r in half] for half in halves]
        for lines, half in zip(printed, halves, strict=True):
            totals = _totals(t, half)
            lines.append(["Total", *(totals.get(h) for h in names[1:])])
        blank = [None] * len(names)
        longest = max(map(len, printed))
        left, right = (lines + [blank] * (longest - len(lines)) for lines in printed)
        return [[t.title], [], [*names, None, *names],
                *([*a, None, *b] for a, b in zip(left, right, strict=True))], 3
    if variant == "year_blocks":
        grid = [[c.header for c in t.columns]]
        for i, r in enumerate(t.rows):
            grid.append([r["Year"] if i % 4 == 0 else None, *(r[c.header] for c in t.columns[1:])])
        return grid, 1
    if variant in ("years", "greek"):
        grid = [[int(c.header) if c.header.isdigit() else c.header for c in t.columns]]
        grid += [[r[c.header] for c in t.columns] for r in t.rows]
        totals = _totals(t, t.rows)
        return [*grid, ["Total"] + [totals.get(c.header) for c in t.columns[1:]]], 1
    headers = [c.header for c in t.columns]
    first = [headers, *([r[h] for h in headers] for r in t.rows)]
    staff: list[list[Any]] = [["Employee", "Hours", "Rate"]]
    staff += [[name, 30 + i, 15 + i] for i, name in enumerate(STAFF)]
    if variant == "stacked":
        return [*first, [], [], *staff], 1
    # Side by side the two are never the same length for long; the staff list ends first.
    return [left + [None] + (staff[i] if i < len(staff) else []) for i, left in enumerate(first)], 1


def _text(value: Any, european: bool) -> str:
    if value is None:
        return ""
    if isinstance(value, dt.date):
        return value.strftime("%d/%m/%Y") if european else value.isoformat()
    if isinstance(value, Decimal):
        text = f"{value:.2f}"
        return text.replace(".", ",") if european else text
    return str(value)


def write(t: Truth, variant: str, folder: Path, stem: str) -> Written:
    """Write `t` in one layout. The file type follows the layout."""
    if variant in HARD_LAYOUTS:
        amounts = [c.header for c in t.columns if c.totalled][:2]
        reshape = {"two_row": _two_periods, "wide_heads": _two_periods, "three_row": _halves, "years": _by_year,
                   "year_blocks": _by_quarter, "greek": _in_greek, "in_parts": _in_parts}
        t = reshape[variant](t) if variant in reshape else t
        grid, header_row = _hard_grid(t, variant, amounts)
        rows = t.rows
    else:
        grid, header_row, rows = _grid(t, variant)
    folder.mkdir(parents=True, exist_ok=True)
    if variant in ("plain", "european"):
        path = folder / f"{stem}.csv"
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle, delimiter=";" if variant == "european" else ",")
            for row in grid:
                writer.writerow([_text(v, variant == "european") for v in row])
    elif variant == "grouped":
        import xlwt
        path = folder / f"{stem}.xls"
        book = xlwt.Workbook()
        sheet = book.add_sheet("Report")
        date_style = xlwt.easyxf(num_format_str="DD/MM/YYYY")
        for r, row in enumerate(grid):
            for c, value in enumerate(row):
                if value is None:
                    continue
                if isinstance(value, dt.date):
                    sheet.write(r, c, value, date_style)
                elif isinstance(value, Decimal):
                    sheet.write(r, c, float(value))
                else:
                    sheet.write(r, c, value)
        book.save(str(path))
    else:
        from openpyxl import Workbook
        path = folder / f"{stem}.xlsx"
        book = Workbook()
        sheet = book.active
        sheet.title = "Report"
        for row in grid:
            sheet.append([float(v) if isinstance(v, Decimal) else v for v in row])
        if variant == "wide_heads":
            kept = sum(1 for c in t.columns if not c.totalled)
            for c in range(1, kept + 1):
                sheet.merge_cells(start_row=3, end_row=4, start_column=c, end_column=c)
            sheet.merge_cells(start_row=3, end_row=3, start_column=kept + 1, end_column=kept + 3)
        if variant == "three_row":
            kept = sum(1 for c in t.columns if not c.totalled)
            for c in range(1, kept + 1):
                sheet.merge_cells(start_row=3, end_row=5, start_column=c, end_column=c)
            for row_at, width in ((3, 4), (4, 2)):
                for c in range(kept + 1, kept + 9, width):
                    sheet.merge_cells(start_row=row_at, end_row=row_at, start_column=c, end_column=c + width - 1)
        book.save(path)
    return Written(path, variant, t, header_row, rows)


def write_all(folder: Path, seed: int = 7, per_family: int = 4,
              families: Sequence[str] | None = None) -> list[Written]:
    """Selected families (default: all), `per_family` data sets each, every layout; plus `truth.json`."""
    chosen = tuple(families) if families is not None else tuple(FAMILIES)
    unknown = [f for f in chosen if f not in FAMILIES]
    if unknown:
        valid = ", ".join(FAMILIES)
        raise ValueError(f"Unknown report family {unknown[0]!r}. Valid families: {valid}.")
    written = []
    for family in chosen:
        for k in range(per_family):
            truth = make(family, seed * 1000 + k)
            for variant in VARIANTS:
                written.append(write(truth, variant, folder, f"{family}_{k}_{variant}"))
    index = [{"file": w.path.name, "family": w.truth.family, "variant": w.variant, "header_row": w.header_row,
              "rows": len(w.rows), "columns": [{"header": c.header, "type": c.type} for c in w.truth.columns]}
             for w in written]
    (folder / "truth.json").write_text(json.dumps(index, indent=2), encoding="utf-8")
    return written


#: Layouts a sheet of a made-up workbook can take (the ones an .xlsx sheet holds).
SHEET_VARIANTS = ("plain", "preamble", "sections")


def write_workbook(truths: list[Truth], folder: Path, stem: str,
                   variants: tuple[str, ...] = SHEET_VARIANTS) -> tuple[Path, dict[str, Written]]:
    """One .xlsx holding several reports, one per sheet, in turn in each of `variants`.

    Workbooks exported for managers often keep a month's reports side by side, with a
    sheet of notes and an empty sheet left over. Both are added here, so a reader that
    takes every sheet must also know to pass over the ones that hold no table.
    """
    from openpyxl import Workbook

    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{stem}.xlsx"
    book = Workbook()
    book.remove(book.active)
    written: dict[str, Written] = {}
    for i, truth in enumerate(truths):
        variant = variants[i % len(variants)]
        grid, header_row, rows = _grid(truth, variant)
        name = truth.title[:31]
        sheet = book.create_sheet(name)
        for row in grid:
            sheet.append([float(v) if isinstance(v, Decimal) else v for v in row])
        written[name] = Written(path, variant, truth, header_row, rows)
    notes = book.create_sheet("Notes")
    notes.append(["These figures are made up for testing."])
    notes.append(["Prepared by the finance team (an invented name)."])
    book.create_sheet("Empty")
    book.save(path)
    return path, written
