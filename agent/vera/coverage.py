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

from vera.profile import ColumnProfile
from vera.report import Report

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
_PLAIN = frozenset("""a an and or the of in on at for to by from with without as is are was were be been do does did has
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
            if len(value) >= 4 and value.lower() not in _PLAIN and re.search(phrase, low):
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
               if n.lower() not in _PLAIN and not all(w in _PLAIN or used.word(w) for w in _words(n))]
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


def nameless_winner(plan: dict[str, Any], report: Report, columns: list[dict[str, Any]],
                    rows: list[list[Any]]) -> str | None:
    """A question to ask back when the first of a ranking is a blank cell."""
    step = next((s for s in plan["steps"] if s["id"] == plan.get("answer")), plan["steps"][-1])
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
