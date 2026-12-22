"""Does a plan use every name and number the question gives?

The core checks that a plan is valid: its columns exist and its values are in the report. A
valid plan can still answer another question. Asked about Kentucky, a small model that finds
no Kentucky adds up every state, and the figure looks as sound as any other. On real tables
that was the most common way to be wrong.

So the question is read once more, without a model. Each quoted phrase, name, code and number
in it must turn up in what the plan uses (columns, conditions, limits), in the rows of its
result, or in the report's title. One that does not is sent back to the planner by name, and
if no plan accounts for it the question is declined.
"""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any

from vera.engine import run_plan
from vera.profile import ID_WORDS, ColumnProfile
from vera.report import Report
from vera.store import Store, quote

#: Rows of a result searched for a name.
MAX_ROWS = 500

_QUOTED = re.compile(r"[“\"]([^“”\"]+)[”\"]|(?:(?<=^)|(?<=[\s(]))[‘']([^‘’']+)[’'](?=[\s,.?!;:)]|$)")
_WORD = re.compile(r"\w+")
_NUMBER = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?(?![\w])")
#: "to 2 decimal places", "the last 3 months": numbers that set no condition of their own.
_ASIDE = re.compile(r"\b\d+[\s-]*(?:decimals?|digits?|dp|d\.p\.|significant)\b"
                    r"|\b(?:last|past|next|previous|recent)\s+\d+\b", re.IGNORECASE)
_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
           "november", "december")
_QUARTER = re.compile(r"q[1-4]")
#: Words that carry no name, also when they are written with a capital or inside quotes.
PLAIN = frozenset("""a an and or the of in on at for to by from with without as is are was were be been do does did has
have had it its this that these those there their i my we our you your me if not no than then per each every any all
both what which who whom whose when where why how many much please can could would should give show tell find
identify calculate compute compare determine provide list state answer table report data dataset sheet file column
columns row rows value values type types category categories number total sum average mean count highest lowest most
least more less final specific check rank name""".split())


def _words(text: Any) -> set[str]:
    """Lower-case words and numbers of a text, numbers without leading zeros ("03" is 3)."""
    found = (w for part in _WORD.findall(str(text).lower()) for w in part.split("_") if w)
    return {w.lstrip("0") or "0" if w.isdigit() else w for w in found}


def _leaves(node: Any) -> list[Any]:
    if isinstance(node, dict):
        return [leaf for key, value in node.items() if key not in ("as", "id", "from") for leaf in _leaves(value)]
    if isinstance(node, list):
        return [leaf for value in node for leaf in _leaves(value)]
    return [node]


def _month_or_quarter(word: str) -> bool:
    return bool(_QUARTER.fullmatch(word)) or any(m.startswith(word) for m in _MONTHS if len(word) >= 3)


class _Used:
    """Everything a plan refers to, as words and as numbers."""

    def __init__(self, plan: dict[str, Any], report: Report, rows: list[list[Any]]) -> None:
        leaves = _leaves(plan["steps"])
        used = {str(leaf) for leaf in leaves if isinstance(leaf, str)}
        texts: list[Any] = [*leaves, report.file_name, report.profile.title or "", report.profile.row_label,
                            report.layout.get("metadata") or ""]
        for column in report.profile.columns:
            if column.name in used:
                texts += [column.name, column.header, column.label, *column.synonyms]
            if column.distinct == 1 and column.non_null == report.rows:
                # Every row says 2016, so a question about 2016 needs no condition.
                texts += column.samples[:1]
        texts += [cell for row in rows[:MAX_ROWS] for cell in row if isinstance(cell, str)]
        self.words = set().union(*(_words(t) for t in texts))
        self.dated = any(re.search(r"\d{4}-\d{2}", str(leaf)) for leaf in leaves) or "part" in str(plan["steps"])
        numbers = {n.replace(",", "") for t in texts for n in re.findall(r"\d[\d,]*(?:\.\d+)?", str(t))}
        self.numbers = {_significant(Decimal(n)) for n in numbers if n}

    def word(self, word: str) -> bool:
        if word in self.words:
            return True
        if _month_or_quarter(word):
            return self.dated or any(w.startswith(word[:3]) for w in self.words if len(w) >= 3)
        if word.isdigit():
            return False
        if len(word) < 4:
            # "DF" is the column "DF1".
            return any(w.startswith(word) and w[len(word):].isdigit() for w in self.words)
        # "Officers" and "officer", "Kentucky's" and "Kentucky".
        stem = word[:max(4, len(word) - 2)]
        return any(w.startswith(stem) or (len(w) >= 4 and word.startswith(w)) for w in self.words)

    def number(self, text: str) -> bool:
        return _significant(Decimal(text)) in self.numbers


def _significant(value: Decimal) -> str:
    """The digits alone, so that 20% is also 0.2 and 5 thousand is also 5,000."""
    return "".join(map(str, value.normalize().as_tuple().digits))


def _named(question: str, report: Report) -> tuple[list[str], list[str]]:
    """The names and the numbers a question gives, as typed."""
    text = _ASIDE.sub(" ", question)
    names: list[str] = []
    for match in _QUOTED.finditer(text):
        names += _WORD.findall(match.group(1) or match.group(2))
    words = list(re.finditer(r"[^\W_][\w'’]*", text))
    capitals = [w for w in words if w.group(0)[0].isupper()]
    if len(capitals) * 2 <= len(words):
        # The first word of a sentence has a capital whatever it is.
        starts = {m.end() for m in re.finditer(r"^\W*|[.?!:]\s+\W*", text)}
        names += [re.sub(r"['’]s?$", "", w.group(0)) for w in capitals if w.start() not in starts]
    names += [w.group(0) for w in words
              if re.search(r"\d", w.group(0)) and re.search(r"[^\W\d_]", w.group(0))
              and not re.fullmatch(r"\d+(?:st|nd|rd|th|s|k|m|bn)", w.group(0), re.IGNORECASE)]
    low = f" {text.lower()} "
    for column in report.profile.columns:
        for value in column.values or []:
            phrase = rf"(?<!\w){re.escape(value.lower())}(?!\w)"
            if len(value) >= 4 and value.lower() not in PLAIN and re.search(phrase, low):
                names += _WORD.findall(value)
    numbers = [n.replace(",", "") for n in _NUMBER.findall(text)]
    return list(dict.fromkeys(names)), list(dict.fromkeys(numbers))


def _issue(code: str, message: str) -> dict[str, str]:
    return {"code": code, "at": "question", "message": message}


def overlooked(question: str, plan: dict[str, Any], report: Report, rows: list[list[Any]]) -> dict[str, str] | None:
    """The names and numbers of the question that the plan has no place for."""
    names, numbers = _named(question, report)
    used = _Used(plan, report, rows)
    missing = [n for n in names
               if n.lower() not in PLAIN and not all(w in PLAIN or used.word(w) for w in _words(n))]
    missing += [n for n in numbers if not used.number(n)]
    if not missing:
        return None
    once = {m.lower(): m for m in reversed(missing)}
    listed = ", ".join(f'"{m}"' for m in list(reversed(once.values()))[:4])
    return _issue("overlooked", f"The question names {listed}, and the plan does not use it. Use it in the plan, or "
                                "reply cannot_answer if the report does not hold it.")


def _years(column: ColumnProfile) -> bool:
    """Whole numbers that are all years name a row well, whatever the column is called."""
    return (column.type == "int" and column.min is not None and column.max is not None
            and Decimal(column.min) >= 1800 and Decimal(column.max) <= 2200)


_AGAINST = re.compile(r"\b(?:compare|compared|comparison|difference between|versus|vs\.?|which)\b", re.IGNORECASE)


def added_instead_of_compared(question: str, plan: dict[str, Any], report: Report) -> dict[str, str] | None:
    """One figure for two names that the question sets against each other."""
    step = _final(plan)
    if not _AGAINST.search(question) or step.get("group_by") or step.get("compute") or not step.get("measures"):
        return None
    for condition in step.get("filter") or []:
        values = condition.get("value")
        column = report.profile.column(condition["col"])
        if condition["op"] == "in" and len(values) == 2 and column is not None and column.type == "text" \
                and all(_words(v) & _words(question) for v in values):
            return _issue("added", f"The question sets \"{values[0]}\" against \"{values[1]}\", and the plan adds them "
                                   f"together. Group by {condition['col']} so that each has its own figure.")
    return None


_MEAN = re.compile(r"\b(?:average|mean|μέσ\w+)\b", re.IGNORECASE)


def not_averaged(question: str, plan: dict[str, Any], report: Report) -> dict[str, str] | None:
    """A total given where the question asks for an average, and the report prints none."""
    if not _MEAN.search(question):
        return None
    used = {str(leaf) for leaf in _leaves(plan["steps"]) if isinstance(leaf, str)}
    if used & {"avg", "median"} or any(s.get("compute") for s in plan["steps"]) \
            or any(_MEAN.search(leaf) for leaf in used) \
            or any(_MEAN.search(f"{c.header} {c.label} {c.name}".replace("_", " ")) for c in report.profile.columns) \
            or not used & {"sum"}:
        return None
    return _issue("not_averaged", "The question asks for an average, and the plan gives a total. Use \"avg\", or "
                                  "divide with \"compute\".")


_PERIOD = re.compile(r"\b(?:per|by|each|every|which|what) (month|year|week|weekday)\b|\b(month|year|week)ly\b",
                     re.IGNORECASE)


def too_fine(question: str, plan: dict[str, Any], report: Report) -> dict[str, str] | None:
    """Days given where the question asks for months, weeks or years."""
    asked = _PERIOD.search(question)
    if not asked or any(isinstance(g, dict) for s in plan["steps"] for g in s.get("group_by") or []):
        return None
    part = (asked.group(1) or asked.group(2)).lower()
    for group in _final(plan).get("group_by") or []:
        column = report.profile.column(group)
        if column is not None and column.type in ("date", "datetime"):
            return _issue("too_fine", f"The question asks by {part}, and the plan groups by the full date. Group by "
                                      f"{{\"col\": \"{group}\", \"part\": \"{part}\"}}.")
    return None


_ADDED = re.compile(r"\b(?:sum|total|combined total) of\b.+\band\b", re.IGNORECASE)
_SUBTRACTED = re.compile(r"\bdifference (?:between|in)\b.+\b(?:and|between)\b", re.IGNORECASE)


def left_apart(question: str, plan: dict[str, Any], report: Report,
               rows: list[list[Any]]) -> dict[str, str] | None:
    """Two figures given where the question asks for their sum, their difference or their ratio."""
    step = _final(plan)
    if re.search(r"\bratio\b", question, re.IGNORECASE) and not any(s.get("compute") for s in plan["steps"]) \
            and not any(re.search(r"ratio\b", f"{c.header} {c.label}", re.IGNORECASE) for c in report.profile.columns):
        return _issue("left_apart", "The question asks for a ratio, and the plan gives no division. Give each side its "
                                    "own measure with its own \"filter\", then use \"compute\" with op \"div\".")
    if len(rows) != 1 or step.get("group_by") or len(step.get("measures") or []) != 2 \
            or any(s.get("compute") for s in plan["steps"]):
        return None
    if _SUBTRACTED.search(question):
        word, op = "difference", "sub"
    elif _ADDED.search(question):
        word, op = "sum", "add"
    else:
        return None
    return _issue("left_apart", f"The question asks for one figure, the {word}, and the plan gives its two parts. "
                                f"Finish it with \"compute\" and op \"{op}\".")


_NUMBER_WORD = re.compile(r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|dozen|twenty|thirty|"
                          r"forty|fifty|sixty|seventy|eighty|ninety|hundreds?|thousands?|millions?|half|quarter)\b",
                          re.IGNORECASE)
_SAME = ({"women", "woman", "female", "females", "girl", "girls"}, {"men", "man", "male", "males", "boy", "boys"})


def _conditions(plan: dict[str, Any]) -> list[dict[str, Any]]:
    """Every condition of a plan, those of single figures included."""
    return [f for s in plan["steps"] for f in [*(s.get("filter") or []),
                                               *(f for m in s.get("measures") or [] for f in m.get("filter") or [])]]


def invented(question: str, plan: dict[str, Any], report: Report) -> dict[str, str] | None:
    """A condition on a name that the question does not give.

    A small model that cannot find what was asked for sometimes takes a neighbour that is there.
    Only names spelled out in letters are judged, and a short code or another script is let through.
    """
    if not question.isascii() and re.search(r"[^\W\d_a-zA-Z]", question):
        return None
    asked = _words(question)
    for group in _SAME:
        asked |= group if asked & group else set()
    figures = {_significant(Decimal(n.replace(",", ""))) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", question)}
    for condition in _conditions(plan):
        column = report.profile.column(condition["col"])
        if column is not None and column.role == "measure" and not _years(column) and not _NUMBER_WORD.search(question):
            for value in condition["value"] if isinstance(condition.get("value"), list) else [condition.get("value")]:
                number = re.fullmatch(r"-?\d+(?:\.\d+)?", str(value))
                if number and Decimal(str(value)) != 0 and _significant(abs(Decimal(str(value)))) not in figures:
                    return _issue("invented", f"The plan looks only at rows where {condition['col']} is compared with "
                                              f"{value}, a number the question does not give. Leave it out.")
        if condition["op"] not in ("eq", "in") or column is None or column.type != "text":
            continue
        for value in condition["value"] if isinstance(condition["value"], list) else [condition["value"]]:
            words = {w for w in _words(value) - PLAIN if len(w) > 3 and w.isalpha()}
            initials = "".join(w[0] for w in _WORD.findall(str(value).lower()))
            if not words or any(a[:4] == w[:4] or (len(a) == 3 and w.startswith(a)) for w in words for a in asked) \
                    or (len(initials) > 1 and initials in asked):
                continue
            return _issue("invented", f"The plan looks only at rows where {condition['col']} is \"{value}\", and the "
                                      "question does not say so. Use the names the question gives, or reply "
                                      "cannot_answer if the report does not hold them.")
    return None


def spread_condition(plan: dict[str, Any], report: Report) -> dict[str, str] | None:
    """One limit set on many columns at once, and the rows that pass them all counted."""
    step = _final(plan)
    if step.get("from") or [m["fn"] for m in step.get("measures") or []] != ["count"]:
        return None
    limits: dict[tuple[str, str], set[str]] = {}
    for f in step.get("filter") or []:
        if f["op"] in ("gt", "ge", "lt", "le", "gte", "lte"):
            limits.setdefault((f["op"], str(f["value"])), set()).add(f["col"])
    if not any(len(cols) >= 3 for cols in limits.values()):
        return None
    return _issue("spread", "The plan counts rows that pass the same limit in every one of several columns. Counting "
                            "across columns is not something a plan can do; reply cannot_answer if that was asked.")


_NOT_OFFERED = re.compile(r"\b(?:standard deviation|std\.? ?dev\w*|variance|correlation|percentile|quartile)\b",
                          re.IGNORECASE)


def not_offered(question: str, plan: dict[str, Any], report: Report) -> dict[str, str] | None:
    """A statistic Vera does not work out, answered with another one."""
    asked = _NOT_OFFERED.search(question)
    if not asked or any(s.get("compute") for s in plan["steps"]):
        return None  # "The variance between counted and declared" is a difference, worked out as one.
    # The report may print it: a column "Std dev", or a row of that name that the plan reads.
    wanted = {"std", "stdv", "stdev", "sd", "deviation", "variance", "var", "correlation", "percentile", "quartile"}
    used = [f["value"] for f in _conditions(plan)]
    for name in (leaf for leaf in _leaves(plan["steps"]) if isinstance(leaf, str)):
        column = report.profile.column(name)
        if column is not None:
            used += [column.header, column.name.replace("_", " ")]
    if any(_words(u) & wanted for u in used):
        return None
    return _issue("not_offered", f"The question asks for the {asked.group(0).lower()}, which a plan cannot work out, "
                                 "and the plan gives another figure. Reply cannot_answer unless the report prints it.")


def over_no_rows(plan: dict[str, Any], report: Report, store: Store) -> dict[str, str] | None:
    """A sum of nothing. It comes out as 0, which reads like a finding."""
    for step in plan["steps"]:
        sums = [m for m in step.get("measures") or [] if m["fn"] == "sum"]
        if step.get("from") or step.get("group_by") or not sums:
            continue
        counts = [{"fn": "count", "as": f"n{i}", "filter": m.get("filter") or []} for i, m in enumerate(sums)]
        probe = {"id": "rows", "filter": step.get("filter") or [], "measures": counts}
        run = run_plan(store, report, {"steps": [probe]})
        if run.ok and run.result and any(n == 0 for n in run.result.rows[0]):
            return _issue("no_rows", "No row of the report fits the conditions of the plan, so there is nothing to add "
                                     "up. Check the names and values against the report, or reply cannot_answer.")
    return None


def ranked_amounts(plan: dict[str, Any], report: Report) -> dict[str, str] | None:
    """A ranking whose "names" are themselves amounts."""
    for step in plan["steps"]:
        if step.get("from") or not (step.get("limit") and step.get("order_by") and step.get("measures")):
            continue
        for group in step.get("group_by") or []:
            column = report.profile.column(group) if isinstance(group, str) else None
            if column is not None and column.role == "measure" and not _years(column):
                label = column.label or column.header or column.name
                return _issue("ranked_amounts", f"{label} holds amounts, so it cannot name the winner of a ranking. "
                                                "Group by a column of names or dates.")
    return None


_COUNTS = re.compile(r"\b(?:how many|number of|count|counts|different|distinct|unique|πόσ\w+|αριθμ\w+)\b",
                     re.IGNORECASE)
_HOW_MANY = re.compile(r"\b(?:how many|(?:the |total )?number of)\s+(.+)", re.IGNORECASE)


_DISTINCT = re.compile(r"\b(?:different|distinct|unique)\b", re.IGNORECASE)


def counted_for_read(question: str, plan: dict[str, Any], report: Report) -> dict[str, str] | None:
    """A plan that counts rows where the report prints the number, or where nothing was to be counted.

    "How many urban households are of size 3?" asks for the figure in the column "Urban
    households". The number of rows of size 3 is one, and looks like an answer.
    """
    step = _final(plan)
    measures = step.get("measures") or []
    if not measures or any(m["fn"] not in ("count", "count_distinct") for m in measures):
        return None
    if not _COUNTS.search(question):
        return _issue("counted", "The question asks for a value in the report, not for a count of rows. Use \"select\" "
                                 "or \"sum\" on the column that holds it.")
    for measure in measures:
        column = report.profile.column(measure.get("col") or "")
        if measure["fn"] != "count_distinct" or column is None or _DISTINCT.search(question):
            continue
        if re.match(r"\W*(?:number|no\.?) of\b", (column.header or column.name.replace("_", " ")).lower()):
            return _issue("counted", f"The column {column.name} already holds a number. Use \"select\" or \"sum\" on "
                                     "it instead of counting its different values.")
    asked = _HOW_MANY.search(question)
    if not asked or step.get("compute"):
        return None
    counted = " ".join(w for w in re.findall(r"[^\W_]+", asked.group(1).lower()) if w not in ("the", "of")) + " "
    for column in report.profile.columns:
        heading = " ".join(re.findall(r"[^\W_]+", (column.header or column.name).lower().replace("_", " ")))
        if column.role == "measure" and " " in heading and counted.startswith(heading + " "):
            return _issue("counted", f"The report prints this number in the column {column.name}. Use \"sum\" on that "
                                     "column instead of counting rows.")
    return None


_WHOLE = re.compile(r"\b(?:total|totals|sum|combined|altogether|overall|all|average|mean|together|σύνολο|συνολικ\w+)\b",
                    re.IGNORECASE)


def look_alikes(question: str, plan: dict[str, Any], report: Report, store: Store) -> str | None:
    """A question to ask back when a figure adds up rows of one name from different parts of a table.

    A published table repeats "Part time" under each group of people. Nothing in the rows
    themselves says which group, so adding them up mixes the whole with its parts.
    """
    step = _final(plan)
    measures = step.get("measures") or []
    if step.get("from") or step.get("group_by") or not measures or _WHOLE.search(question) \
            or not any(m["fn"] in ("sum", "avg") for m in measures):
        return None
    for conditions in ([*(step.get("filter") or []), *(m.get("filter") or [])] for m in measures):
        found = _repeated(conditions, report, store)
        if found:
            return found
    return None


def _repeated(conditions: list[dict[str, Any]], report: Report, store: Store) -> str | None:
    """The question to ask when these conditions fit rows of one name in several parts of the table."""
    named_by = [f for f in conditions if f["op"] == "eq" and isinstance(f.get("value"), str)]
    texts = [c.name for c in report.profile.columns if c.role != "measure"]
    if not named_by or len(named_by) != len(conditions) or any(f["col"] not in texts for f in named_by):
        return None
    chosen = ", ".join(quote(n) for n in texts)
    _, rows = store.query(f"SELECT _row, {chosen} FROM {quote(report.table)} ORDER BY _row")
    at = {name: i + 1 for i, name in enumerate(texts)}
    hits = [i for i, row in enumerate(rows) if all(str(row[at[f["col"]]]) == f["value"] for f in named_by)]
    own = [at[t] for t in texts if t not in report.part_columns()]
    if not 2 <= len(hits) <= 20 or len({tuple(rows[i][k] for k in own) for i in hits}) != 1:
        return None
    if len(own) < len(texts) and any(b - a == 1 for a, b in zip(hits, hits[1:], strict=False)):
        return None  # Under sections, one name twice in a row is a list of events.
    # In a list of sales any row may follow any other. In a table with parts the same names follow.
    label = at[named_by[-1]["col"]]
    for way in (-1, 1):
        beside = [rows[i + way][label] for i in hits if 0 <= i + way < len(rows)]
        if any(b is not None and b != named_by[-1]["value"] and beside.count(b) >= 2 for b in beside):
            break
    else:
        return None
    where = ", ".join(str(rows[i][0]) for i in hits[:6]) + (", …" if len(hits) > 6 else "")
    return (f"The report has {len(hits)} rows called \"{named_by[-1]['value']}\" (rows {where}), under different parts "
            "of the table, and the question does not say which is meant. Adding them up would mix them. "
            "Which part do you mean?")


def look_alike_columns(question: str, plan: dict[str, Any], report: Report) -> str | None:
    """A question to ask back when several headings end alike and the question fits them all.

    "Decisions made" may stand under "Low", "Medium" and "High". A plan has to pick one, and
    the question did not. A column for the whole is taken to be meant when nothing is said.
    """
    asked = _words(question)
    headings = {c.name: _WORD.findall((c.header or "").lower()) for c in report.profile.columns if c.role == "measure"}
    step = _final(plan)
    used = {leaf for leaf in _leaves(plan["steps"]) if isinstance(leaf, str)}
    for measure in [*(step.get("measures") or []), *(step.get("filter") or [])]:
        mine = headings.get(measure.get("col") or "")
        if not mine:
            continue
        twins = [name for name, words in headings.items() if words == mine]
        if len(twins) > 1 and not used & set(twins) - {measure["col"]} and not _numbered(measure["col"], question) \
                and not _one_side(step, report):
            return (f"{len(twins)} columns are headed \"{report.profile.column(twins[0]).header}\", and nothing says "
                    "which one the question is about. Ask by the name of the column: " + ", ".join(twins[:5]) + ".")
        for cut in range(1, len(mine) - 1):
            before, shared = mine[:cut], mine[cut:]
            if not set(shared) - PLAIN <= asked or not set(shared) - PLAIN:
                continue
            if set(before) & asked or set(before) & {"total", "all", "overall", "both"}:
                break
            others = [name for name, words in headings.items() if words != mine and words[-len(shared):] == shared
                      and len(words) == len(mine) and not set(words[:cut]) & asked]
            if others and not used & set(others):
                listed = [report.profile.column(n).header for n in (measure["col"], *others)][:5]
                return ("Several columns fit the question: " + ", ".join(f'"{h}"' for h in listed)
                        + ". Which one do you mean?")
    return None


def _numbered(name: str, question: str) -> bool:
    """Does the question use the column's own numbered name, "sales_2"?"""
    return bool(re.search(r"_\d+$", name)) and name in question.lower()


def _one_side(step: dict[str, Any], report: Report) -> bool:
    """Of two tables printed side by side, does a name in the conditions stand in one only?"""
    for condition in step.get("filter") or []:
        here = report.profile.column(condition["col"])
        if here is None or here.type != "text" or condition["op"] != "eq":
            continue
        beside = [c for c in report.profile.columns
                  if c.name != here.name and c.type == "text" and c.header == here.header]
        if beside and all(c.values is not None and condition["value"] not in c.values for c in beside):
            return True
    return False


def _final(plan: dict[str, Any]) -> dict[str, Any]:
    return next((s for s in plan["steps"] if s["id"] == plan.get("answer")), plan["steps"][-1])


def with_names(question: str, plan: dict[str, Any], report: Report, store: Store) -> dict[str, Any]:
    """`plan` with the name beside the number, when a ranking of "which employee?" is by employee number."""
    if not re.search(r"\b(?:which|who|whose)\b", question, re.IGNORECASE) or len(plan["steps"]) != 1:
        return plan
    step = plan["steps"][0]
    groups = step.get("group_by") or []
    if not step.get("limit") or len(groups) != 1 or not isinstance(groups[0], str):
        return plan
    known = report.profile.column(groups[0])
    if known is None or not _words(f"{known.header} {known.name}") & ID_WORDS and not known.name.endswith("id"):
        return plan
    for column in report.profile.columns:
        if column.type == "text" and column.name != known.name \
                and "name" in _words(f"{column.header} {column.name}"):
            _, rows = store.query(f"SELECT count(DISTINCT {quote(column.name)}) FROM {quote(report.table)} "
                                  f"GROUP BY {quote(known.name)} ORDER BY 1 DESC LIMIT 1")
            if rows and rows[0][0] == 1:
                return {**plan, "steps": [{**step, "group_by": [known.name, column.name]}]}
    return plan


def nameless_winner(plan: dict[str, Any], report: Report, columns: list[dict[str, Any]],
                    rows: list[list[Any]]) -> str | None:
    """A question to ask back when the first of a ranking is a blank cell."""
    step = _final(plan)
    groups = [g for g in step.get("group_by") or [] if isinstance(g, str)]
    if step.get("limit") != 1 or len(rows) != 1 or not groups:
        return None
    for column, cell in zip(columns, rows[0], strict=True):
        if column["name"] in groups and cell in (None, ""):
            known = report.profile.column(column["name"])
            label = (known.label or known.header if known else "") or column["name"]
            return (f"The first in that ranking is made of rows whose {label} is blank, so I cannot name it. "
                    "Should I leave those rows out?")
    return None
