"""A manager's brief of a report: the figures that matter, worked out by code.

A manager rarely asks for one cell. They ask how things are going, who carries the
result, where it is heading and what needs a look. This module answers those with a
fixed set of facts, each one a query over the report and a sentence worded from its
result:

* **headline**: how many rows, over what dates, and the totals of the main amounts;
* **breakdown**: the main amount by each main group, ranked, with each member's share
  and an A/B/C class (A: the few that make 80% of the total; C: the long tail);
* **trend**: the main amount per month (or per day), first against last and best against worst;
* **exceptions**: what the audit rules found, by severity;
* **checks**: whether the report's own totals agree with its rows;
* **attention**: the points above that a manager should look at first.

The queries are fixed in this module; their identifiers are the report's own column
names, quoted, and every value is a parameter. No model writes any of it and no figure
comes from anywhere but a query result.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from vera import audit as audits
from vera.answer import show
from vera.categorize import Categories, categorize
from vera.profile import ColumnProfile
from vera.report import Report
from vera.store import Store, plain, quote

#: Shares at which a member stops being class A, then class B.
CLASS_A, CLASS_B = Decimal("0.80"), Decimal("0.95")
#: Groups with more members than this are not broken down in the brief (ask about them directly).
MAX_MEMBERS = 60
#: Members shown in a breakdown's sentence.
NAMED = 3
#: A member with more than this share of the total is a dependency worth naming.
DEPENDENCY = Decimal("0.5")
#: Category order: the groups a manager most often thinks in come first.
_GROUP_ORDER = ("place", "person", "product", "party", "account", "group", "other")


@dataclass
class Fact:
    #: "headline", "breakdown", "trend", "exceptions", "checks" or "attention".
    kind: str
    title: str
    text: str
    columns: list[dict[str, str]] = field(default_factory=list)
    rows: list[list[Any]] = field(default_factory=list)
    #: The columns of the report this fact is about.
    about: list[str] = field(default_factory=list)
    sql: str = ""
    params: list[Any] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Brief:
    report_id: str
    measure: str | None
    facts: list[Fact]

    def text(self, kinds: set[str] | None = None) -> str:
        return "\n".join(f.text for f in self.facts if kinds is None or f.kind in kinds)

    def to_dict(self) -> dict[str, Any]:
        return {"report_id": self.report_id, "measure": self.measure, "facts": [f.to_dict() for f in self.facts]}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Brief:
        return cls(data["report_id"], data["measure"], [Fact(**f) for f in data["facts"]])


def _d(value: Any) -> Decimal:
    try:
        return Decimal(str(value)) if value is not None else Decimal(0)
    except InvalidOperation:
        return Decimal(0)


def _pct(part: Decimal, whole: Decimal) -> str:
    if whole == 0:
        return "—"
    return f"{(part / whole * 100).quantize(Decimal('0.1'))}%"


def _label(column: ColumnProfile) -> str:
    return column.label or column.name.replace("_", " ")


def _amount(value: Any, column: ColumnProfile | None = None) -> str:
    return show(plain(value), column.type if column else "decimal")


def main_measures(report: Report, categories: Categories) -> list[ColumnProfile]:
    """The amounts a manager reads first: printed totals first, then money, then the largest."""
    totalled = {name for total in report.layout.get("totals", []) for name in total["values"]}
    equal = {r.target for r in report.profile.relations if r.kind == "equal"}
    measures = [c for c in report.profile.columns
                if c.role == "measure" and c.distinct > 1 and c.name not in equal]
    # Prices, rates and percentages mean nothing added up; a manager reads them per row.
    additive = [c for c in measures if categories.of(c.name) not in ("rate", "percent")]
    measures = additive or measures
    return sorted(measures, key=lambda c: (c.name not in totalled, categories.of(c.name) != "money",
                                           -abs(_d(c.total))))


def main_groups(report: Report, categories: Categories) -> list[ColumnProfile]:
    groups = [c for c in report.profile.columns
              if c.role == "dimension" and 2 <= c.distinct <= MAX_MEMBERS]
    rank = {kind: i for i, kind in enumerate(_GROUP_ORDER)}
    return sorted(groups, key=lambda c: (rank.get(categories.of(c.name) or "other", len(rank)), c.distinct))


def date_column(report: Report) -> ColumnProfile | None:
    return next((c for c in report.profile.columns if c.role == "date" and c.non_null), None)


def headline(store: Store, report: Report, measures: list[ColumnProfile]) -> Fact:
    when = date_column(report)
    # A difference the report computes (counted − declared) is what a manager asks about first.
    differences = [report.profile.column(r.target) for r in report.profile.relations if r.kind == "difference"]
    wanted = [m for m in differences if m is not None and m.role == "measure"][:2]
    shown = [m for m in measures if m not in wanted][:4 - len(wanted)] + wanted
    parts = ["count(*)"]
    if when:
        parts += [f"min({quote(when.name)})", f"max({quote(when.name)})"]
    parts += [f"coalesce(sum({quote(m.name)}), 0)" for m in shown]
    sql = f"SELECT {', '.join(parts)} FROM {quote(report.table)}"
    row = store.query(sql)[1][0]
    count = row[0]
    noun = report.profile.row_label or "row"
    text = f"{count:,} {noun}{'' if count == 1 else 's'}"
    if when and row[1] is not None:
        text += f" dated {plain(row[1])} to {plain(row[2])}"
    sums = row[3:] if when else row[1:]
    if shown:
        named = [(_label(m).lower() if _label(m).lower().startswith("total") else f"total {_label(m).lower()}", m, v)
                 for m, v in zip(shown, sums, strict=True)]
        text += ". " + "; ".join(f"{label} {_amount(v, m)}" for label, m, v in named)
    columns = [{"name": "rows", "type": "int"}]
    if when:
        columns += [{"name": "first_date", "type": "date"}, {"name": "last_date", "type": "date"}]
    columns += [{"name": m.name, "type": m.type} for m in shown]
    return Fact("headline", "Headline figures", text + ".", columns, [[plain(v) for v in row]],
                [m.name for m in shown] + ([when.name] if when else []), sql)


def breakdown(store: Store, report: Report, group: ColumnProfile, measure: ColumnProfile) -> Fact:
    """`measure` by each member of `group`, ranked, with shares and A/B/C classes."""
    g, m = quote(group.name), quote(measure.name)
    sql = (f"SELECT CAST({g} AS VARCHAR) AS member, coalesce(sum({m}), 0) AS total, count(*) AS n "
           f"FROM {quote(report.table)} WHERE {g} IS NOT NULL GROUP BY 1 ORDER BY 2 DESC, 1")
    rows = store.query(sql)[1]
    whole = sum((_d(r[1]) for r in rows), Decimal(0))
    positive = whole > 0 and all(_d(r[1]) >= 0 for r in rows)
    out: list[list[Any]] = []
    running = Decimal(0)
    a_count = 0
    for member, total, n in rows:
        before = running
        running += _d(total)
        if not positive:
            klass = ""
        elif before < whole * CLASS_A:
            klass, a_count = "A", a_count + 1
        elif before < whole * CLASS_B:
            klass = "B"
        else:
            klass = "C"
        share = (_d(total) / whole * 100).quantize(Decimal("0.1")) if positive else None
        out.append([member, plain(total), n, plain(share) if share is not None else None, klass])
    gl, ml = _label(group).lower(), _label(measure).lower()
    text = f"{_label(measure)} by {gl}: "
    if not rows:
        text += "no rows."
    elif positive:
        top = rows[0]
        text += (f"{top[0]} leads with {_amount(top[1], measure)} ({_pct(_d(top[1]), whole)} of "
                 f"{_amount(whole, measure)})")
        if len(rows) > 1:
            text += f", then {', '.join(f'{r[0]} {_amount(r[1], measure)}' for r in rows[1:NAMED])}"
            text += (f". {a_count} of {len(rows)} {gl} values make 80% of the total (class A)"
                     if a_count < len(rows) else "")
            low = rows[-1]
            if len(rows) > NAMED:
                text += f". Lowest: {low[0]} with {_amount(low[1], measure)} ({_pct(_d(low[1]), whole)})"
        text += "."
    else:
        text += (f"highest {rows[0][0]} ({_amount(rows[0][1], measure)}), lowest {rows[-1][0]} "
                 f"({_amount(rows[-1][1], measure)}); the {ml} values are not all positive, so no shares.")
    columns = [{"name": group.name, "type": "text"}, {"name": measure.name, "type": measure.type},
               {"name": "rows", "type": "int"}, {"name": "share_pct", "type": "decimal"},
               {"name": "class", "type": "text"}]
    return Fact("breakdown", f"{_label(measure)} by {gl}", text, columns, out, [group.name, measure.name], sql)


def trend(store: Store, report: Report, measure: ColumnProfile, when: ColumnProfile) -> Fact | None:
    """`measure` per month (per day when the report covers one month), compared on whole periods only.

    A month the data starts late in or stops early in is a part month: its total is low
    because it is short, not because things got worse. Such months are shown but left
    out of every comparison. "Late" and "early" allow a week, for weekly reports.
    """
    d, m, table = quote(when.name), quote(measure.name), quote(report.table)
    months, first_day, last_day = store.query(
        f"SELECT count(DISTINCT date_trunc('month', {d})), CAST(min({d}) AS DATE), CAST(max({d}) AS DATE) "
        f"FROM {table}")[1][0]
    grain = "month" if months >= 2 else "day"
    sql = (f"SELECT CAST(date_trunc('{grain}', {d}) AS DATE) AS period, coalesce(sum({m}), 0) AS total, "
           f"count(*) AS n FROM {table} WHERE {d} IS NOT NULL GROUP BY 1 ORDER BY 1")
    rows = store.query(sql)[1]
    if len(rows) < 2:
        return None

    def name(period: Any) -> str:
        text = plain(period)
        return text[:7] if grain == "month" else text[:10]

    def whole(index: int) -> bool:
        if grain != "month":
            return True
        start = rows[index][0]
        if index == 0 and (first_day - start).days > 6:
            return False
        if index == len(rows) - 1:
            following = (start.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
            return (following - last_day).days <= 7
        return True

    complete = [r for i, r in enumerate(rows) if whole(i)]
    partial = [name(r[0]) for i, r in enumerate(rows) if not whole(i)]

    def change(new: Any, old: Any) -> str:
        new, old = _d(new), _d(old)
        if old == 0:
            return "from zero"
        sign = "+" if new >= old else "−"
        return f"{sign}{abs((new - old) / abs(old) * 100).quantize(Decimal('0.1'))}%"

    label = _label(measure)
    if len(complete) >= 2:
        first, last, previous = complete[0], complete[-1], complete[-2]
        best = max(complete, key=lambda r: _d(r[1]))
        worst = min(complete, key=lambda r: _d(r[1]))
        text = (f"{label} by {grain}: {name(first[0])} {_amount(first[1], measure)} → {name(last[0])} "
                f"{_amount(last[1], measure)} ({change(last[1], first[1])} over {len(complete)} whole {grain}s); "
                f"latest whole {grain} {change(last[1], previous[1])} on the one before. "
                f"Best {grain} {name(best[0])} ({_amount(best[1], measure)}), weakest {name(worst[0])} "
                f"({_amount(worst[1], measure)}).")
    else:
        text = (f"{label} by {grain}: " + ", ".join(f"{name(r[0])} {_amount(r[1], measure)}" for r in rows)
                + f". Too few whole {grain}s to compare.")
    if partial:
        text += (f" {' and '.join(partial)} {'is a part month' if len(partial) == 1 else 'are part months'} "
                 f"(data from {plain(first_day)} to {plain(last_day)}), left out of the comparisons.")
    columns = [{"name": grain, "type": "date"}, {"name": measure.name, "type": measure.type},
               {"name": "rows", "type": "int"}, {"name": "whole_period", "type": "bool"}]
    out = [[name(r[0]), plain(r[1]), r[2], whole(i)] for i, r in enumerate(rows)]
    return Fact("trend", f"{label.capitalize()} over time", text, columns, out, [when.name, measure.name], sql)


def exceptions(store: Store, report: Report) -> Fact:
    findings = audits.run(store, report)
    if not findings:
        return Fact("exceptions", "Exceptions", "The audit rules found nothing that stands out.",
                    [{"name": "severity", "type": "text"}, {"name": "finding", "type": "text"},
                     {"name": "rows", "type": "int"}], [])
    order = {"high": 0, "medium": 1, "low": 2}
    findings.sort(key=lambda f: order.get(f.severity, 3))
    counts = {s: sum(1 for f in findings if f.severity == s) for s in order}
    summary = ", ".join(f"{n} {s}" for s, n in counts.items() if n)
    text = (f"{len(findings)} thing{'' if len(findings) == 1 else 's'} worth a look ({summary}): "
            + "; ".join(f.title for f in findings[:3]) + ("; …" if len(findings) > 3 else "") + ".")
    rows = [[f.severity, f.title, len(f.rows)] for f in findings]
    return Fact("exceptions", "Exceptions", text,
                [{"name": "severity", "type": "text"}, {"name": "finding", "type": "text"},
                 {"name": "rows", "type": "int"}], rows, sorted({c for f in findings for c in f.columns}))


def failed_checks(report: Report) -> str | None:
    """Beside an answer: the report's printed totals disagree with its rows, and where. Without
    this, a figure from a report that contradicts itself looks as sound as any other."""
    failed = [c for c in report.profile.checks if not c.ok]
    if not failed:
        return None
    more = f", and {len(failed) - 2} more" if len(failed) > 2 else ""
    return ("The report's own totals do not add up, so treat its figures with care: "
            + "; ".join(f"{c.subject}, {c.detail}" for c in failed[:2]) + more + ".")


def checks(report: Report) -> Fact:
    found = report.profile.checks
    if not found:
        text = "The report prints no totals to check the reading against."
    elif all(c.ok for c in found):
        text = (f"The report's own totals and relations agree with its rows "
                f"({len(found)} check{'' if len(found) == 1 else 's'}).")
    else:
        failed = [c for c in found if not c.ok]
        text = (f"{len(failed)} of {len(found)} checks fail, so treat the figures with care: "
                + "; ".join(f"{c.subject}: {c.detail}" for c in failed[:2]) + ".")
    return Fact("checks", "Can the figures be trusted?", text,
                [{"name": "check", "type": "text"}, {"name": "ok", "type": "bool"},
                 {"name": "detail", "type": "text"}],
                [[f"{c.kind}: {c.subject}", c.ok, c.detail] for c in found])


def attention(facts: list[Fact]) -> Fact:
    """The points a manager should look at first, picked by fixed rules from the other facts."""
    points: list[str] = []
    for fact in facts:
        if fact.kind == "breakdown" and fact.rows and fact.rows[0][3] is not None:
            share = _d(fact.rows[0][3])
            if share / 100 > DEPENDENCY and len(fact.rows) > 2:
                points.append(f"dependency: {fact.rows[0][0]} alone is {fact.rows[0][3]}% of "
                              f"{fact.title.lower()}")
            tail = [r for r in fact.rows if r[4] == "C"]
            if len(tail) >= 3:
                points.append(f"long tail: {len(tail)} {fact.about[0].replace('_', ' ')} values share the last 5% "
                              f"of {fact.title.lower()}")
        whole = [r for r in fact.rows if r[3]] if fact.kind == "trend" else []
        if len(whole) >= 2:
            last, before = _d(whole[-1][1]), _d(whole[-2][1])
            if before > 0 and last < before:
                points.append(f"decline: the latest whole period ({whole[-1][0]}) is "
                              f"{((before - last) / before * 100).quantize(Decimal('0.1'))}% below the one before")
        if fact.kind == "exceptions":
            high = [r for r in fact.rows if r[0] == "high"]
            if high:
                points.append(f"exceptions: {len(high)} high-severity finding{'' if len(high) == 1 else 's'} "
                              f"({high[0][1]})")
        if fact.kind == "checks" and fact.rows and not all(r[1] for r in fact.rows):
            points.append("reliability: some of the report's own totals do not agree with its rows")
    text = ("Needs attention: " + "; ".join(points) + ".") if points else "Nothing in the brief needs urgent attention."
    return Fact("attention", "Needs attention", text, [{"name": "point", "type": "text"}], [[p] for p in points])


def build(store: Store, report: Report, measure: str | None = None, groups: list[str] | None = None,
          categories: Categories | None = None) -> Brief:
    """The brief of a report. `measure` and `groups` narrow it to columns a question named."""
    categories = categories or categorize(report.profile, report.file_name)
    measures = main_measures(report, categories)
    chosen = report.profile.column(measure) if measure else (measures[0] if measures else None)
    if chosen is not None and chosen in measures:
        measures = [chosen, *(m for m in measures if m is not chosen)]
    facts = [headline(store, report, measures)]
    if chosen is not None:
        wanted = [report.profile.column(g) for g in groups] if groups else main_groups(report, categories)[:3]
        facts += [breakdown(store, report, g, chosen) for g in wanted if g is not None]
        when = date_column(report)
        if when is not None:
            moving = trend(store, report, chosen, when)
            if moving:
                facts.append(moving)
    facts += [exceptions(store, report), checks(report)]
    facts.append(attention(facts))
    return Brief(report.id, chosen.name if chosen else None, facts)


# ------------------------------------------------------------ questions --

#: Managerial questions, and the facts that answer them. Narrow on purpose: a question that
#: names a figure ("total sales by store") goes to the planner, which answers exactly that.
INTENTS: list[tuple[str, set[str], re.Pattern[str]]] = [
    ("overview", {"headline", "breakdown", "trend", "exceptions", "checks", "attention"}, re.compile(
        r"\b(summar(y|ise|ize)|overview|brief(ing)?|how (are|is|did|were) (we|things|it|the \w+) (doing|going)|"
        r"key (figures|numbers|points|facts)|highlights|big picture|executive|at a glance|"
        r"tell me about (this|that|the) report|what does (this|that|the) report (say|show|contain|tell)|"
        r"what do you see|what am i (looking at|seeing)|walk me through|explain (this|that|the) report|"
        r"what('s| is) (going on|happening) (in|on|with) (this|that|the) report)\b")),
    ("attention", {"attention", "exceptions", "checks"}, re.compile(
        r"\b(attention|concern(s|ed|ing)?|worr(y|ied|ies)|red flags?|risks?|problems?|issues?|anomal\w*|"
        r"unusual|stand(s)? out|look into|focus on|priorit\w*|what should (i|we)|recommend\w*|action\w*|"
        r"worth a look|worth looking|audit (findings?|results?|checks?)|"
        r"explain (the )?(findings?|exceptions?|worth a look)|"
        r"what('s| is) (wrong|weird|strange|odd|suspicious|fishy))\b")),
    ("trend", {"trend", "headline"}, re.compile(
        r"\b(trends?|trending|over time|growing|growth|declin\w*|shrink\w*|month on month|"
        r"(month|week|year) over (month|week|year)|trajectory|momentum|improv\w*|getting (better|worse))\b")),
    ("breakdown", {"breakdown", "attention"}, re.compile(
        r"\b(performers?|perform\w*|underperform\w*|laggards?|concentrat\w*|depend\w*|pareto|80/20|abc|"
        r"contribut\w*|who drives|what drives|driv(es|ing) the|categor(y|ies|ise|ize)\b.*\b(rank|class)|"
        r"classif\w*|segment\w*|tiers?|mix|share of)\b")),
    ("trust", {"checks"}, re.compile(
        r"\b(trust|reliab\w*|reconcil\w*|accura\w*|can (i|we) rely|is (this|the) (report|data) (right|correct))\b")),
]


def intent(question: str) -> tuple[str, set[str]] | None:
    """The managerial intent of a question, if it has one, and the kinds of fact that answer it."""
    text = question.lower()
    for name, kinds, pattern in INTENTS:
        if pattern.search(text):
            return name, kinds
    return None


def _phrases(column: ColumnProfile) -> list[str]:
    raw = [column.name.replace("_", " "), column.header, column.label, *column.synonyms]
    return sorted({re.sub(r"\s+", " ", re.sub(r"[\W_]+", " ", p.lower())).strip() for p in raw if p},
                  key=len, reverse=True)


def mentioned(question: str, report: Report) -> tuple[str | None, list[str]]:
    """The measure and the groups a question names, by the columns' own words."""
    text = " " + re.sub(r"[\W_]+", " ", question.lower()) + " "
    measure, groups = None, []
    for column in report.profile.columns:
        if any(len(p) >= 3 and re.search(rf"(?<!\w){re.escape(p)}s?(?!\w)", text)
               for p in _phrases(column)):
            if column.role == "measure" and measure is None:
                measure = column.name
            elif column.role in ("dimension", "id") and column.name not in groups:
                groups.append(column.name)
    return measure, groups


def _parts_of_a_whole(plan: dict[str, Any]) -> bool:
    """Do the plan's rows add up to something? Totals and counts of every group do. Averages do
    not, and the first few of a ranking are not the whole."""
    if not plan.get("steps") or any(step.get("limit") for step in plan["steps"]):
        return False
    answer = next((s for s in plan["steps"] if s["id"] == plan.get("answer")), plan["steps"][-1])
    measures = answer.get("measures") or []
    return bool(measures) and not answer.get("compute") and all(m["fn"] in ("sum", "count") for m in measures)


def context_note(plan: dict[str, Any], columns: list[dict[str, Any]], rows: list[list[Any]],
                 truncated: bool) -> str | None:
    """For a grouped result: what share the leader and the top three hold. Worked out from the rows."""
    if truncated or len(rows) < 2 or len(columns) < 2 or not _parts_of_a_whole(plan):
        return None
    group_idx = [i for i, c in enumerate(columns) if c.get("role") in ("dimension", "date", "id")]
    measure_idx = [i for i, c in enumerate(columns)
                   if c.get("role") in (None, "measure") and c.get("type") in ("int", "decimal")]
    if not group_idx or len(measure_idx) != 1 or len(group_idx) + len(measure_idx) != len(columns):
        return None
    m_i = measure_idx[0]
    values = [_d(r[m_i]) for r in rows]
    whole = sum(values, Decimal(0))
    if whole <= 0 or any(v < 0 for v in values):
        return None
    keys = (" / ".join(str(r[i]) for i in group_idx) for r in rows)
    ranked = sorted(zip(values, keys, strict=True), key=lambda p: -p[0])
    top = ranked[0]
    note = f"{top[1]} is {_pct(top[0], whole)} of the total shown"
    if len(ranked) > 3:
        note += f"; the top 3 of {len(ranked)} make {_pct(sum(v for v, _ in ranked[:3]), whole)}"
    return note + "."
