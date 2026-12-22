"""A planner with no language model: patterns over the question and the report's own words.

It knows no report. It reads the profile (column names, labels, synonyms, listed
values) and looks for them in the question, together with a small fixed vocabulary of
English for totals, averages, counts, rankings, groups and comparisons. What it cannot
place, it does not guess: it says the question is beyond it.

It is the floor a language model has to beat, and it keeps the agent usable on a
machine with no model installed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from vera.counting import quantities
from vera.planner.base import Proposal, Turn
from vera.profile import ColumnProfile
from vera.report import Report

_AGGREGATES = [
    ("count", r"\bhow many\b|\bnumber of\b|\bcount\b"),
    ("avg", r"\baverage\b|\bmean\b|\bavg\b|\btypical\b"),
    ("median", r"\bmedian\b"),
    ("max", r"\b(largest|biggest|highest|maximum|max|most|greatest)\b"),
    ("min", r"\b(smallest|lowest|minimum|min|least|fewest)\b"),
    ("sum", r"\btotal\b|\bsum\b|\bhow much\b|\boverall\b|\baltogether\b|\badd up\b|\bcomes? to\b"),
]
_COMPARE = [
    ("between", r"between\s+[€$£]?\s*(-?\d[\d,]*(?:\.\d+)?)\s+and\s+[€$£]?\s*(-?\d[\d,]*(?:\.\d+)?)"),
    ("ge", r"(?:at least|no less than|>=)\s*[€$£]?\s*(-?\d[\d,]*(?:\.\d+)?)"),
    ("le", r"(?:at most|no more than|up to|<=)\s*[€$£]?\s*(-?\d[\d,]*(?:\.\d+)?)"),
    ("gt", r"(?:over|above|more than|greater than|bigger than|exceeding|exceeds?|>)\s*[€$£]?\s*(-?\d[\d,]*(?:\.\d+)?)"),
    ("lt", r"(?:under|below|less than|smaller than|<)\s*[€$£]?\s*(-?\d[\d,]*(?:\.\d+)?)"),
    ("eq", r"(?:exactly|equal to|equals)\s*[€$£]?\s*(-?\d[\d,]*(?:\.\d+)?)"),
]
_GROUP_BEFORE = re.compile(
    r"(?:\bby|\bper|\bfor each|\bfor every|\beach|\bevery|\bacross|\bsplit by|\bbroken down by|\bgrouped by)"
    r"\s+(?:the\s+|a\s+|an\s+)?$")
_GROUP_CHAIN = re.compile(
    r"^\s*(?:,\s*(?:and\s+)?|(?:and|&)\s+)(?:(?:by|per|for each|for every|each|every)\s+)?(?:the\s+|a\s+|an\s+)?$")
_MEASURE_CHAIN = re.compile(
    r"^\s*(?:,\s*(?:and\s+)?|(?:and|&|along with|as well as)\s+)(?:the\s+)?"
    r"(?:(?:total|sum(?:\s+of)?|average|mean|avg|typical|median|largest|biggest|highest|maximum|max|"
    r"smallest|lowest|minimum|min)\s+)?(?:of\s+)?$")
_NEG_BEFORE = re.compile(
    r"(?:\bnot(?:\s+(?:in|for|from|on|at|equal to|equals))?|\bexcept(?:\s+for)?|\bexcluding|\bother\s+than"
    r"|\bapart\s+from|\bbesides|\bwithout|\boutside(?:\s+of)?|\bneither|!=|<>)\s+(?:the\s+|a\s+|an\s+)?$")
_NEG_CHAIN = re.compile(r"^\s*(?:,\s*(?:or\s+|and\s+|nor\s+)?|(?:or|and|nor)\s+)(?:not\s+)?$")
_HAS_BEFORE = re.compile(r"\b(?:with|have|has|having|had|show(?:ing)?)\s+(?:a|an|any|some)?\s*$")
_DATE_PARTS = [
    ("weekday", r"\b(?:by|per|for each|for every|each|every)\s+(?:day of the week|weekday)\b|\bday of the week\b"),
    ("day", r"\b(?:per|by|for each|for every|each|every)\s+day\b|\bdaily\b|\bday by day\b"),
    ("week", r"\b(?:per|by|for each|for every|each|every)\s+week\b|\bweekly\b"),
    ("month", r"\b(?:per|by|for each|for every|each|every)\s+month\b|\bmonthly\b"),
    ("year", r"\b(?:per|by|for each|for every|each|every)\s+year\b|\byearly\b|\bannual(?:ly)?\b"),
]
_VALUE_AGGS = [
    ("avg", r"\baverage\b|\bmean\b|\bavg\b|\btypical\b"),
    ("median", r"\bmedian\b"),
    ("sum", r"\btotal\b|\bsum\b|\bhow much\b|\boverall\b|\baltogether\b|\badd up\b|\bcomes? to\b"),
]
#: Words that carry no content of their own: grammar, and the vocabulary matched by the patterns above.
#: Negations ("not", "no", "without") and time/rank words ("last", "this", "month", "year", "top")
#: stay out of this set on purpose: they are claimed only when a pattern handles them, so any
#: unhandled negation or relative date is declined instead of silently dropped.
_STOP = frozenset("""
a an the and or of in on at to for from by per with is are was were be been has have had do does did
how many much what which who whose where when that it its there their than then as each every
all any some more most less least only total sum average mean median
count number show list find give me display highest lowest largest smallest biggest
across rows row whole report altogether overall different distinct
unique come comes add up break down broken split grouped looking greatest maximum minimum max min fewest
typical avg having showing
called named here please can you tell us i we want see know get value values figure
figures amount amounts entries entry records record lines line items item just also
""".split())
_TOP = re.compile(
    r"\b(top|bottom|first|last|largest|biggest|highest|smallest|lowest)\s+(\d{1,3})\b"
    r"(?![\s\-]*(?:day|week|month|quarter|year|hour|minute|second)s?\b)")
_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DMY = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")


@dataclass
class _Mention:
    start: int
    end: int
    column: ColumnProfile
    value: Any = None  # set when the mention is of one of the column's values


def _number(text: str) -> float | int:
    value = float(text.replace(",", ""))
    return int(value) if value.is_integer() else value


def _phrases(column: ColumnProfile) -> list[str]:
    raw = [column.name.replace("_", " "), column.header, column.label, *column.synonyms]
    cleaned = {re.sub(r"[\W_]+", " ", p.lower()).strip() for p in raw if p}
    phrases = {re.sub(r"\s+", " ", p) for p in cleaned if len(p) >= 2}
    if "_" in column.name:
        phrases.add(column.name)  # as Vera writes it when two columns share a header: "sales_2"
    return sorted(phrases, key=len, reverse=True)


class _Reading:
    """One pass over a question: what is mentioned, and where."""

    def __init__(self, question: str, report: Report) -> None:
        spaced = " " + re.sub(r"\s+", " ", question.strip().rstrip("?.!")) + " "
        self.q = spaced.lower()
        #: The question as typed, position for position, for quoting a word back.
        self.typed = spaced if len(spaced) == len(self.q) else self.q
        self.report = report
        self.taken: list[tuple[int, int]] = []
        self.filters: list[dict[str, Any]] = []
        self.mentions: list[_Mention] = []

    def free(self, start: int, end: int) -> bool:
        return all(end <= s or start >= e for s, e in self.taken)

    def claim(self, start: int, end: int) -> None:
        self.taken.append((start, end))

    def find_columns(self) -> None:
        columns = self.report.profile.columns
        # Values first: "Store 3" is a value of a column before it is the word "store".
        values = []
        for column in columns:
            for value in column.values or []:
                text = str(value).lower().strip()
                # "Total" is what a question asks for before it is the name of a part of the table.
                if len(text) < 2 or text in ("total", "totals") or (text.isdigit() and len(text) < 4):
                    continue
                values.append((text, column, value))
        for text, column, value in sorted(values, key=lambda v: -len(v[0])):
            # "Lamps" is the value "Lamp"; a longer value of that very name was tried before it.
            plural = "(?:e?s)?" if len(text) > 2 and text.isalpha() else ""
            for match in re.finditer(rf"(?<!\w){re.escape(text)}{plural}(?!\w)", self.q):
                if self.free(*match.span()):
                    self.claim(*match.span())
                    self.mentions.append(_Mention(*match.span(), column, value))
        named = [(phrase, column) for column in columns for phrase in _phrases(column)]
        for phrase, column in sorted(named, key=lambda p: -len(p[0])):
            for match in re.finditer(rf"(?<!\w){re.escape(phrase)}(?:e?s)?(?!\w)", self.q):
                if self.free(*match.span()):
                    self.claim(*match.span())
                    self.mentions.append(_Mention(*match.span(), column))
        self.mentions.sort(key=lambda m: m.start)
        #: Amounts that a word in the question could equally well mean, if any.
        self.rivals = next((found for m in self.mentions if m.value is None
                            if len(found := self.sharing(self.q[m.start:m.end], whole=True)) > 1), [])

    def sharing(self, phrase: str, whole: bool = False) -> list[ColumnProfile]:
        """The amounts called `phrase`; unless `whole`, also those whose name ends in it ("sales" in "Q1 Sales")."""
        wanted = {phrase, phrase.removesuffix("s"), phrase.removesuffix("es"), phrase + "s"}
        return [c for c in self.report.profile.columns if c.role == "measure"
                and any(p in wanted or (not whole and p.rsplit(" ", 1)[-1] in wanted) for p in _phrases(c))]

    def measures(self) -> list[_Mention]:
        return [m for m in self.mentions if m.value is None and m.column.role == "measure"]

    def nearest_measure(self, position: int) -> ColumnProfile | None:
        before = [m for m in self.measures() if m.end <= position]
        if before:
            return before[-1].column
        after = self.measures()
        if after:
            return after[0].column
        return self.sole_measure()

    def sole_measure(self) -> ColumnProfile | None:
        """The report's one amount, if it has only one that is not made of or equal to others."""
        profile = self.report.profile
        parts = {p for r in profile.relations if r.kind == "sum" and len(r.parts) >= 3 for p in r.parts}
        copies = {r.target for r in profile.relations if r.kind == "equal"}
        own = [c for c in profile.columns if c.role == "measure" and c.name not in parts | copies]
        return own[0] if len(own) == 1 else None


def _alias(prefix: str, name: str) -> str:
    """A short name for a result. A long one keeps its end: joined headings differ there."""
    return f"{prefix}_{name[-(39 - len(prefix)):].strip('_')}"


class BaselinePlanner:
    name = "baseline"

    def propose(self, question: str, report: Report, history: list[Turn] | None = None,
                feedback: list[dict[str, str]] | None = None) -> Proposal:
        if feedback:
            # It has no second idea: what it proposed is all it understood.
            return Proposal("cannot_answer", message="I could not turn that into a valid query: "
                            + feedback[0]["message"])
        r = _Reading(question, report)
        q = r.q
        profile = report.profile
        date_column = next((c for c in profile.columns if c.role == "date"), None)

        for match in re.finditer(r"\bthis\s+report\b", q):
            r.claim(*match.span())

        # Numbers that are limits, not values: "top 5", "over 100".
        top = _TOP.search(q)
        if top and r.free(*top.span()):
            r.claim(*top.span())
        else:
            top = None
        comparisons = []
        for op, pattern in _COMPARE:
            for match in re.finditer(pattern, q):
                if r.free(*match.span()):
                    r.claim(*match.span())
                    comparisons.append((op, match))
        dates = []
        for pattern, order in ((_ISO, (1, 2, 3)), (_DMY, (3, 2, 1))):
            for match in pattern.finditer(q):
                if r.free(*match.span()):
                    r.claim(*match.span())
                    y, m, d = (int(match.group(i)) for i in order)
                    dates.append((match.start(), f"{y:04d}-{m:02d}-{d:02d}"))
        r.find_columns()
        if r.rivals:
            return self._which_of(r.rivals)

        for op, match in comparisons:
            column = r.nearest_measure(match.start())
            if column is None:
                return Proposal("clarify", message="Which figure should that limit apply to?")
            value: Any = ([_number(match.group(1)), _number(match.group(2))] if op == "between"
                          else _number(match.group(1)))
            r.filters.append({"col": column.name, "op": op, "value": value})
        if dates:
            mentioned = next((m.column for m in r.mentions if m.column.role == "date"), date_column)
            if mentioned is None:
                return Proposal("cannot_answer", message="The report has no date column to match that date.")
            ordered = sorted(d for _, d in dates)
            if len(ordered) >= 2:
                r.filters.append({"col": mentioned.name, "op": "between", "value": [ordered[0], ordered[-1]]})
            else:
                r.filters.append({"col": mentioned.name, "op": "eq", "value": ordered[0]})

        # Values named in the question filter their column ("for Retail", "not Retail", "excluding North or South").
        by_column: dict[str, list[Any]] = {}
        neg_by_column: dict[str, list[Any]] = {}
        last_neg_end: dict[str, int] = {}
        for mention in r.mentions:
            if mention.value is None:
                continue
            col_name = mention.column.name
            neg_match = _NEG_BEFORE.search(q[:mention.start])
            chain_match = (_NEG_CHAIN.match(q[last_neg_end[col_name]:mention.start])
                           if col_name in last_neg_end else None)
            if neg_match and r.free(*neg_match.span()):
                r.claim(*neg_match.span())
                neg_by_column.setdefault(col_name, []).append(mention.value)
                last_neg_end[col_name] = mention.end
            elif chain_match and r.free(last_neg_end[col_name] + chain_match.start(),
                                        last_neg_end[col_name] + chain_match.end()):
                r.claim(last_neg_end[col_name] + chain_match.start(),
                        last_neg_end[col_name] + chain_match.end())
                neg_by_column.setdefault(col_name, []).append(mention.value)
                last_neg_end[col_name] = mention.end
            else:
                by_column.setdefault(col_name, []).append(mention.value)
        for name, found in by_column.items():
            column = profile.column(name)
            typed = [int(v) if column and column.type == "int" else v for v in dict.fromkeys(found)]
            r.filters.append({"col": name, "op": "eq", "value": typed[0]} if len(typed) == 1
                             else {"col": name, "op": "in", "value": typed})
        for name, found in neg_by_column.items():
            column = profile.column(name)
            for v in dict.fromkeys(found):
                r.filters.append({"col": name, "op": "ne",
                                  "value": int(v) if column and column.type == "int" else v})
        filtered_cols = set(by_column) | set(neg_by_column)

        # Groups: "by store", "by rule and location", "per cashier", "monthly".
        groups: list[Any] = []
        group_names: set[str] = set()
        last_group_end: int | None = None
        for mention in r.mentions:
            if mention.value is not None or mention.column.role == "measure":
                continue
            starts_group = bool(_GROUP_BEFORE.search(q[:mention.start]))
            chains_group = (last_group_end is not None
                            and bool(_GROUP_CHAIN.match(q[last_group_end:mention.start])))
            if (starts_group or chains_group) and mention.column.name not in group_names:
                groups.append(mention.column.name)
                group_names.add(mention.column.name)
                last_group_end = mention.end
        # "which cashier has the most …": the thing asked for is the group.
        for mention in r.mentions:
            if mention.value is None and mention.column.role != "measure" and not groups \
                    and re.search(r"\b(?:which|what|whose)\s+$", q[:mention.start]) \
                    and re.search(_AGGREGATES[3][1] + "|" + _AGGREGATES[4][1], q):
                groups.append(mention.column.name)
                group_names.add(mention.column.name)
        # "top 3 stores by revenue": the thing ranked is the group.
        if top and not groups:
            for mention in r.mentions:
                if mention.value is None and mention.column.role != "measure" \
                        and 0 <= mention.start - top.end() <= 1:
                    groups.append(mention.column.name)
                    group_names.add(mention.column.name)
        # "for rule Cedar", "for rule not Cedar", "store 12": a word right after a column's name is a value of it.
        for mention in r.mentions:
            column = mention.column
            if mention.value is not None or column.role == "measure" or column.name in group_names \
                    or column.name in filtered_cols:
                continue
            neg_follow = re.match(
                r"\s+(?:is\s+)?(?:not\s+|!=\s*|<> ?)(?:called\s+|named\s+)?([^\W_][\w\-]*)",
                q[mention.end:],
            )
            if neg_follow and neg_follow.group(1) not in _STOP:
                span_end = mention.end + neg_follow.end(1)
                if r.free(mention.end, span_end):
                    v_start = mention.end + neg_follow.start(1)
                    word = r.typed[v_start:v_start + len(neg_follow.group(1))]
                    r.claim(mention.end, span_end)
                    r.filters.append({"col": column.name, "op": "ne",
                                      "value": int(word) if column.type == "int" and word.isdigit() else word})
                    filtered_cols.add(column.name)
                    continue
            following = re.match(r"\s+(?:is |= ?|of |called |named )?([^\W_][\w\-]*)", q[mention.end:])
            if not following or following.group(1) in _STOP:
                continue
            start = mention.end + following.start(1)
            if not r.free(start, start + len(following.group(1))):
                continue
            word = r.typed[start:start + len(following.group(1))]
            r.claim(start, start + len(word))
            r.filters.append({"col": column.name, "op": "eq",
                              "value": int(word) if column.type == "int" and word.isdigit() else word})
            filtered_cols.add(column.name)

        if last_group_end is not None:
            coord_date = re.match(r"\s*(?:,\s*(?:and\s+)?|(?:and|&)\s+)(weekday|day|week|month|year)\b",
                                  q[last_group_end:])
            if coord_date and r.free(last_group_end, last_group_end + coord_date.end()):
                part = coord_date.group(1)
                if date_column is None:
                    return Proposal("cannot_answer", message=f"The report has no date column to group by {part}.")
                r.claim(last_group_end, last_group_end + coord_date.end())
                groups.append({"col": date_column.name, "part": part})
        for part, pattern in _DATE_PARTS:
            for match in re.finditer(pattern, q):
                if r.free(*match.span()):
                    if date_column is None:
                        return Proposal("cannot_answer", message=f"The report has no date column to group by {part}.")
                    r.claim(*match.span())
                    groups.append({"col": date_column.name, "part": part})

        # "… with a difference", "… that have a shortage": the amount is not zero.
        has_filter: set[str] = set()
        for mention in r.measures():
            if _HAS_BEFORE.search(q[:mention.start]):
                r.filters.append({"col": mention.column.name, "op": "ne", "value": 0})
                has_filter.add(mention.column.name)
        for match in re.finditer(r"\bnon-?\s?zero\b|\bnot\s+zero\b", q):
            if r.free(*match.span()):
                r.claim(*match.span())
                column = r.nearest_measure(match.start())
                if column and column.name not in has_filter:
                    r.filters.append({"col": column.name, "op": "ne", "value": 0})
                    has_filter.add(column.name)

        intent = next((name for name, pattern in _AGGREGATES if re.search(pattern, q)), None)
        limit = int(top.group(2)) if top else None
        if top and intent is None:
            intent = "min" if top.group(1) in ("bottom", "last", "smallest", "lowest") else "max"
        descending = intent != "min" and not (top and top.group(1) in ("bottom", "last", "smallest", "lowest"))
        target_mentions = [m for m in r.measures() if m.column.name not in has_filter]
        targets = [m.column for m in target_mentions]
        measure = targets[0] if targets else (
            r.measures()[0].column if r.measures() else r.sole_measure())

        # "how many units": the units added up, not the rows that have some.
        if intent == "count" and (asked := re.search(r"\b(?:how many|number of)\s+(?:the\s+)?", q)) \
                and any(m.start == asked.end() and m.column in quantities(report) for m in target_mentions):
            intent = "sum"

        # "how many stores": count the different values of a column that is not an amount.
        counted: ColumnProfile | None = None
        if intent == "count":
            phrase = re.search(r"\bhow many\b|\bnumber of\b|\bcount(?: of)?\b", q)
            for mention in r.mentions:
                if phrase and mention.value is None and mention.column.role != "measure" \
                        and mention.column.name not in group_names \
                        and 0 <= mention.start - phrase.end() <= 22:
                    counted = mention.column
                    break

        # Anything left unexplained means the question was not understood: say so, do not guess.
        own = {profile.row_label.lower(), profile.row_label.lower() + "s"} | set(profile.row_label.lower().split())
        for word in re.finditer(r"[^\W_][\w'\-]*", q):
            token = word.group(0)
            if r.free(*word.span()) and token not in _STOP and token not in own \
                    and token.rstrip("s") not in own:
                rivals = r.sharing(token)
                if len(rivals) > 1:
                    return self._which_of(rivals)
                return Proposal("cannot_answer", message=f"I do not know \"{r.typed[slice(*word.span())]}\": it is not "
                                "a column or a value I recognise in this report. "
                                + self._beyond())

        step: dict[str, Any] = {"id": "answer"}
        if r.filters:
            step["filter"] = r.filters
        ranked = intent in ("max", "min") or top is not None

        measure_specs: list[dict[str, Any]] = []
        distinct_targets = list(dict.fromkeys(m.column.name for m in target_mentions))
        if len(target_mentions) >= 2:
            if ranked and len(distinct_targets) > 1:
                labels = [m.column.label or m.column.name for m in target_mentions]
                return Proposal("clarify", message="Which figure should I rank by: "
                                + ", ".join(dict.fromkeys(labels)) + "?")
            if not ranked and intent != "count":
                last_fn: str | None = None
                seen_specs: set[tuple[str, str]] = set()
                for i, m in enumerate(target_mentions):
                    if i > 0 and not _MEASURE_CHAIN.match(q[target_mentions[i - 1].end:m.start]):
                        return Proposal("cannot_answer", message=self._beyond())
                    seg = q[(target_mentions[i - 1].end if i > 0 else 0):m.start]
                    local_fn = next((name for name, pat in _VALUE_AGGS if re.search(pat, seg)), None)
                    fn = local_fn or last_fn or (
                        intent if intent in ("sum", "avg", "median") else ("sum" if groups else None))
                    if fn is None:
                        return Proposal("cannot_answer", message=self._beyond())
                    last_fn = fn
                    if (fn, m.column.name) not in seen_specs:
                        seen_specs.add((fn, m.column.name))
                        prefix = {"sum": "total", "avg": "average", "median": "median"}[fn]
                        alias = _alias(prefix, m.column.name)
                        if any(spec["as"] == alias for spec in measure_specs):
                            alias = f"{alias[:37]}_{len(measure_specs) + 1}"
                        measure_specs.append({"fn": fn, "col": m.column.name, "as": alias})

        if groups:
            step["group_by"] = groups
            if intent == "count" or (measure is None and intent is None):
                alias = "count"
                step["measures"] = [{"fn": "count_distinct", "col": counted.name, "as": alias}
                                    if counted else {"fn": "count", "as": alias}]
            elif measure is None:
                return self._which_figure(report)
            elif measure_specs:
                step["measures"] = measure_specs
                alias = measure_specs[0]["as"]
            else:
                fn = {"avg": "avg", "median": "median"}.get(intent or "", "sum")
                alias = _alias({"avg": "average", "median": "median"}.get(fn, "total"), measure.name)
                step["measures"] = [{"fn": fn, "col": measure.name, "as": alias}]
            if ranked:
                step["order_by"] = [{"by": alias, "dir": "desc" if descending else "asc"}]
                if limit:
                    step["limit"] = limit
                elif re.search(r"\b(which|who|what|where)\b", q):
                    step["limit"] = 1
            return self._checked_plan(r, step, counted, own)

        if intent == "count":
            step["measures"] = [{"fn": "count_distinct", "col": counted.name, "as": "count"}
                                if counted else {"fn": "count", "as": "count"}]
            return self._checked_plan(r, step, counted, own)
        if measure_specs:
            step["measures"] = measure_specs
            return self._checked_plan(r, step, counted, own)
        if intent in ("sum", "avg", "median"):
            if measure is None:
                return self._which_figure(report)
            prefix = {"sum": "total", "avg": "average", "median": "median"}[intent]
            step["measures"] = [{"fn": intent, "col": measure.name, "as": _alias(prefix, measure.name)}]
            return self._checked_plan(r, step, counted, own)
        if ranked:
            if measure is None:
                return self._which_figure(report)
            step["order_by"] = [{"by": measure.name, "dir": "desc" if descending else "asc"}]
            step["limit"] = limit or 1
            return self._checked_plan(r, step, counted, own)
        if r.filters or re.search(r"\b(list|show|which|find|give me|display)\b", q):
            if not r.filters and not r.mentions:
                return Proposal("cannot_answer", message=self._beyond())
            return Proposal("plan", plan={"steps": [step]})
        return Proposal("cannot_answer", message=self._beyond())

    def _checked_plan(self, r: _Reading, step: dict[str, Any], counted: ColumnProfile | None,
                      own: set[str]) -> Proposal:
        """Refuse if a column named in the question never found a place in the step."""
        used = ({f["col"] for f in r.filters}
                | {g if isinstance(g, str) else g["col"] for g in step.get("group_by", [])}
                | {m["col"] for m in step.get("measures", []) if "col" in m}
                | {o["by"] for o in step.get("order_by", [])}
                | ({counted.name} if counted else set()))
        for mention in r.mentions:
            if mention.value is None and mention.column.name not in used:
                phrase = r.q[mention.start:mention.end].strip()
                if phrase not in own and phrase.rstrip("s") not in own:
                    label = mention.column.label or mention.column.name
                    return Proposal("cannot_answer",
                                    message=f'I could not place "{label}" in that question. ' + self._beyond())
        return Proposal("plan", plan={"steps": [step]})

    @staticmethod
    def _beyond() -> str:
        return ("Without a language model I understand "
                "totals, averages, counts, rankings, groups (\"by …\") and limits (\"over 100\") "
                "phrased with the report's own column names and values.")

    @staticmethod
    def _which_of(columns: list[ColumnProfile]) -> Proposal:
        """More than one amount goes by the name used: ask, since picking one would look like the whole."""
        labels = [c.label or c.name for c in columns]
        names = [c.name if labels.count(label) > 1 else label for c, label in zip(columns, labels, strict=True)]
        return Proposal("clarify", message="Several columns go by that name. Which do you mean: "
                        + ", ".join(names[:12]) + "?")

    @staticmethod
    def _which_figure(report: Report) -> Proposal:
        names = [c.label or c.name for c in report.profile.columns if c.role == "measure"]
        if not names:
            return Proposal("cannot_answer", message="The report has no amounts to add up or compare.")
        return Proposal("clarify", message="Which figure do you mean? The report has: " + ", ".join(names[:12]) + ".")
