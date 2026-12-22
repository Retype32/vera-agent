"""The report store: one DuckDB database, one table per report.

Only two kinds of SQL ever run here: the fixed statements in this package and `sql/`,
whose identifiers come from a report's own column names, and the SELECTs the core
compiles from checked plans. Nothing a language model writes is executed as SQL.
"""

from __future__ import annotations

import datetime as dt
import re
import threading
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb

SQL_TYPES = {
    "int": "BIGINT",
    "decimal": "DECIMAL(18,4)",
    "date": "DATE",
    "datetime": "TIMESTAMP",
    "bool": "BOOLEAN",
    "text": "VARCHAR",
}
#: Letters of any alphabet, digits and underscores: nothing that could end a quoted name.
_IDENT = re.compile(r"[^\W\d]\w*")


def quote(name: str) -> str:
    """A column or table name as an SQL identifier. Names that are not plain are refused."""
    if not _IDENT.fullmatch(name):
        raise ValueError(f"not a usable name: {name!r}")
    return f'"{name}"'


def plain(value: Any) -> Any:
    """A database value in a form that goes into JSON without losing anything."""
    if isinstance(value, Decimal):
        text = format(value, "f")
        if "." in text:
            text = text.rstrip("0").rstrip(".")
        return text or "0"
    if isinstance(value, dt.datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, float):
        return format(round(value, 6), "f").rstrip("0").rstrip(".") or "0"
    return value


class Store:
    def __init__(self, path: Path | str | None = None) -> None:
        self.db = duckdb.connect(str(path) if path else ":memory:")
        self._lock = threading.RLock()

    def load_csv(self, table: str, csv_path: Path, columns: list[tuple[str, str]]) -> int:
        """Load the core's CSV of data rows as `table`. Returns the number of rows."""
        spec = {"_row": "BIGINT"} | {name: SQL_TYPES[kind] for name, kind in columns}
        for name in spec:
            quote(name)
        with self._lock:
            self.db.execute(f"DROP TABLE IF EXISTS {quote(table)}")
            for attempt in (spec, {n: ("DOUBLE" if t.startswith("DECIMAL") else t) for n, t in spec.items()}):
                try:
                    self.db.execute(
                        f"CREATE TABLE {quote(table)} AS SELECT * FROM read_csv(?, header=true, columns=?, "
                        "nullstr='', auto_detect=false, delim=',', quote='\"', escape='\"')",
                        [str(csv_path), attempt],
                    )
                    break
                except duckdb.ConversionException:
                    # More than four decimal places somewhere: keep the values as they are.
                    if attempt is not spec:
                        raise
            return self.db.execute(f"SELECT count(*) FROM {quote(table)}").fetchone()[0]

    def query(self, sql: str, params: list | dict | None = None) -> tuple[list[str], list[tuple]]:
        with self._lock:
            cursor = self.db.execute(sql, params or [])
            names = [d[0] for d in cursor.description] if cursor.description else []
            return names, cursor.fetchall()

    def rows(self, sql: str, params: list | dict | None = None) -> list[dict[str, Any]]:
        names, rows = self.query(sql, params)
        return [dict(zip(names, row, strict=True)) for row in rows]

    def has_table(self, table: str) -> bool:
        with self._lock:
            found = self.db.execute(
                "SELECT count(*) FROM information_schema.tables WHERE table_name = ?", [table]
            ).fetchone()
            return bool(found and found[0])
