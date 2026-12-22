"""Where the names in a question stand in the report, found by code before a model plans.

A model is shown a report's columns and a few of their values. Asked about something it was
not shown, a small one says that the report does not hold it, or picks a column that sounds
close. On real tables that was the most common reason for a question left unanswered, and
most of the names were there: in a value too far down the list, or in a heading too long to
be shown whole. So the question is compared with every value and heading, and the model is
told where each match stands. It still has to make the plan, and the plan is still checked.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from vera.coverage import PLAIN
from vera.report import Report
from vera.store import Store, quote

#: Different values read from one column, and the longest value that can be a name.
MAX_VALUES, MAX_LENGTH = 5000, 160
#: Matches told to the model. More would bury the question.
MAX_LINKS = 10

_COMMON = frozenset("""total all other others yes no male female date year month day name number group type value
average mean and or not none unknown the of in for""".split())


@dataclass(frozen=True)
class Link:
    #: The words of the question.
    words: str
    column: str
    #: The value as the report prints it, or None when the words are in the column's heading.
    value: str | None

    def text(self) -> str:
        if self.value is None:
            return f'"{self.words}" is in the heading of column {self.column}'
        return f'"{self.value}" is a value of column {self.column}'


def _run(text: str) -> str:
    """Lower-case words with single spaces around each, so that whole words can be compared."""
    return " " + " ".join(re.findall(r"[^\W_]+", text.lower())) + " "


_QUOTED = re.compile(r"[“\"]([^“”\"]+)[”\"]|[‘']([^‘’']{2,})[’'](?!\w)")
_JOINED = r"(?:of|and|the|in|for|&|\+|-)"
_CAPITALS = re.compile(rf"(?<!^)(?<![.?!] )\b[A-Z][\w\-+&]*(?:\s+(?:{_JOINED}\s+)*[A-Z0-9][\w\-+&]*)*")


def _phrases(question: str) -> list[str]:
    """What the question gives as names: quoted phrases, and capitalised words that stand together."""
    quoted = [m.group(1) or m.group(2) for m in _QUOTED.finditer(question)]
    capitals = _CAPITALS.findall(_QUOTED.sub(" | ", question))
    found = [p.strip(" .,;:") for p in [*quoted, *capitals]]
    return [p for p in dict.fromkeys(found) if len(p) >= 2 and _run(p).strip() and _run(p).strip() not in _COMMON]


def find(question: str, report: Report, store: Store) -> list[Link]:
    """The values and headings of `report` that `question` names, surest first."""
    asked = _run(question)
    phrases = [(p, _run(p)) for p in _phrases(question)]
    whole: list[Link] = []
    part: list[Link] = []
    for column in report.profile.columns:
        if column.type == "text":
            _, rows = store.query(f"SELECT DISTINCT {quote(column.name)} FROM {quote(report.table)} "
                                  f"WHERE {quote(column.name)} IS NOT NULL LIMIT {MAX_VALUES}")
            for (value,) in rows:
                run = _run(str(value))
                bare = run.strip()
                if len(value) > MAX_LENGTH or not bare or bare in _COMMON:
                    continue
                if run in asked and (len(bare) >= 4 or any(run == r for _, r in phrases)) and not bare.isdigit():
                    whole.append(Link(str(value), column.name, str(value)))
                    continue
                inside = next((p for p, r in phrases if len(r.strip()) >= 4 and r in run), None)
                if inside:
                    part.append(Link(inside, column.name, str(value)))
        heading = _run(f"{column.header} {column.label}")
        inside = next((p for p, r in phrases if len(r.strip()) >= 3 and r in heading), None)
        if inside:
            whole.append(Link(inside, column.name, None))
    # "Total compensation" says more than "total"; and one phrase in thirty values points nowhere.
    whole.sort(key=lambda link: -len(link.words))
    counts: dict[str, int] = {}
    for link in part:
        counts[link.words] = counts.get(link.words, 0) + 1
    part = [link for link in part if counts[link.words] <= 4]
    return list(dict.fromkeys([*whole, *part]))[:MAX_LINKS]


def missing(question: str, links: list[Link]) -> bool:
    """Does the question give a name that no link accounts for?"""
    held = _run(" ".join(f"{link.words} {link.value or ''}" for link in links)).split()
    words = {w for p in _phrases(question) for w in _run(p).split() if w not in PLAIN and w not in _COMMON}
    return any(w not in held for w in words)
