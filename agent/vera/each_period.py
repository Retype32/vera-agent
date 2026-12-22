"""A question about any single week, answered from the column for all weeks together.

A score sheet prints "Points" once for the season and again under every week. Asked how many
players passed 50 points in any single week, a small model counts on the season's column: the
figure is true and answers another question. Here the overall column may not stand in for the
columns of the single periods when the question asks about one period at a time.
"""

from __future__ import annotations

import re
from typing import Any

from vera.report import Report

_PERIOD = "week|day|month|quarter|year|season|round|game|match|term|session|period|event"
_ONE_AT_A_TIME = re.compile(rf"\b(?:(?:any|each|every|per)\s+(?:single\s+|one\s+|given\s+)?|(?:a|one)\s+single\s+)"
                            rf"({_PERIOD})\b", re.IGNORECASE)
_WORD = re.compile(r"\w+")


def whole_for_each(question: str, plan: dict[str, Any], report: Report) -> str | None:
    """What to tell the person when `plan` uses one overall column for a question about single periods."""
    asked = _ONE_AT_A_TIME.search(question)
    if not asked:
        return None
    headings = {c.name: _WORD.findall((c.header or "").lower()) for c in report.profile.columns
                if c.type in ("int", "decimal")}
    text = str(plan["steps"])
    used = {name for name in headings if f"'{name}'" in text}
    for name in used:
        mine = headings[name]
        single = [n for n, words in headings.items()
                  if mine and len(words) > len(mine) and words[-len(mine):] == mine]
        if len(single) >= 2 and not used & set(single):
            shown = ", ".join(f'"{report.profile.column(n).header}"' for n in single[:3])
            return (f"\"{report.profile.column(name).header}\" is one figure for everything, and the question is about "
                    f"any single {asked[1].lower()}. Those stand in {len(single)} columns of their own ({shown}"
                    f"{', …' if len(single) > 3 else ''}). Ask about one of them by name.")
    return None
