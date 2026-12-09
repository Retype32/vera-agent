"""Taking a report file in: find the table, load it, profile it."""

from __future__ import annotations

import hashlib
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from vera import core
from vera import profile as profiles
from vera.profile import Profile
from vera.store import Store

#: How many values of a column may be listed in a plan's schema.
LIMITS = {"max_rows": 500, "max_steps": 6}


@dataclass
class Report:
    id: str
    table: str
    file_name: str
    layout: dict[str, Any]
    profile: Profile
    rows: int

    def schema(self) -> dict[str, Any]:
        """The report's columns as the core checks plans against them."""
        columns: list[dict[str, Any]] = [{"name": "_row", "type": "int"}]
        for column in self.profile.columns:
            entry: dict[str, Any] = {"name": column.name, "type": column.type}
            if column.type == "text" and column.values is not None:
                entry["values"] = column.values
            columns.append(entry)
        return {"table": self.table, "columns": columns}

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "file_name": self.file_name,
            "rows": self.rows,
            "layout": {k: self.layout[k] for k in
                       ("source", "title", "metadata", "header_row", "header_confidence", "row_counts")},
            "profile": self.profile.to_dict(),
        }


def report_id(content: bytes, sheet: str | None = None) -> str:
    """A report's id: its file's bytes, and the sheet when one is named. Same file, same id."""
    digest = hashlib.sha256(content)
    if sheet:
        digest.update(b"\0sheet:" + sheet.encode("utf-8"))
    return digest.hexdigest()[:10]


def ingest(store: Store, path: Path, sheet: str | None = None, use_library: bool = True,
           content: bytes | None = None) -> Report:
    """Read any report file into the store and work out what its columns are."""
    path = Path(path)
    digest = report_id(content if content is not None else path.read_bytes(), sheet)
    table = f"r_{digest}"
    with tempfile.TemporaryDirectory() as folder:
        data = Path(folder) / "data.csv"
        layout = core.layout(path, data, sheet)
        rows = store.load_csv(table, data, [(c["name"], c["type"]) for c in layout["columns"]])
    profile = profiles.build(store, table, layout)
    if use_library:
        profile = profiles.recall(profile)
    return Report(id=digest, table=table, file_name=path.name, layout=layout, profile=profile, rows=rows)
