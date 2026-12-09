"""SQL kept in files under `sql/`, with `{{name}}` slots for identifiers.

A slot is filled with a quoted column or table name, or with a list of them joined by
commas. Values never go into the text: they are named parameters (`$limit`).
"""

from __future__ import annotations

import re
from functools import cache

from vera.paths import SQL_DIR
from vera.store import quote

_SLOT = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")


@cache
def read(name: str) -> str:
    """The text of `sql/<name>.sql`, without its leading comment block."""
    return (SQL_DIR / f"{name}.sql").read_text(encoding="utf-8")


def render(name: str, **slots: str | list[str]) -> str:
    def fill(match: re.Match) -> str:
        value = slots[match.group(1)]
        if isinstance(value, str):
            return quote(value)
        return ", ".join(quote(v) for v in value)

    return _SLOT.sub(fill, read(name))


def description(name: str) -> str:
    """The comment at the top of a SQL file: what the statement is for."""
    lines = []
    for line in read(name).splitlines():
        if not line.startswith("--"):
            break
        lines.append(line[2:].strip())
    return " ".join(lines).strip()
