"""Calling the Rust core. One process per call, JSON in and out."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from vera.paths import core_binary

#: Seconds one call may take. Reading the largest file the page accepts takes a few; a call
#: that runs this long will not come back, and whoever asked is waiting.
TIME_LIMIT = 120


class CoreError(RuntimeError):
    """The core could not serve the request at all (a missing file, an unreadable workbook)."""


class SeveralTables(CoreError):
    """The sheet holds more than one table, so one of them has to be chosen.

    `tables` lists them in reading order, each with its number, title, header row, count
    of rows and column headings.
    """

    def __init__(self, message: str, tables: list[dict[str, Any]]) -> None:
        super().__init__(message)
        self.tables = tables


def _run(args: list[str], payload: dict | None = None) -> dict[str, Any]:
    try:
        result = subprocess.run(
            [str(core_binary()), *args],
            input=json.dumps(payload) if payload is not None else None,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=TIME_LIMIT,
        )
    except subprocess.TimeoutExpired as exc:
        raise CoreError(f"this took longer than {TIME_LIMIT} seconds, so it was stopped") from exc
    try:
        reply = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise CoreError(f"the core gave no answer ({result.stderr.strip() or exc})") from exc
    if result.returncode != 0:
        if reply.get("tables"):
            raise SeveralTables(reply["error"], reply["tables"])
        raise CoreError(reply.get("error", "the core failed"))
    return reply


def layout(file: Path, out_csv: Path, sheet: str | None = None, table: int | None = None) -> dict[str, Any]:
    """Find the table in a report file; its data rows are written to `out_csv`.

    A sheet that holds several tables raises `SeveralTables` until `table` says which one.
    """
    args = ["layout", str(file), "--out", str(out_csv)]
    if sheet:
        args += ["--sheet", sheet]
    if table:
        args += ["--table", str(table)]
    return _run(args)


def sheets(file: Path) -> list[dict[str, Any]]:
    """The sheets of a workbook (one unnamed sheet for a CSV), each with its count of filled cells."""
    return _run(["sheets", str(file)])["sheets"]


def compile_plan(schema: dict, plan: dict, limits: dict | None = None) -> dict[str, Any]:
    """Check a plan against a report's columns and, if it passes, compile it to SQL."""
    return _run(["compile"], {"schema": schema, "plan": plan, "limits": limits or {}})


def plan_schema(schema: dict, limits: dict | None = None) -> dict[str, Any]:
    """The JSON Schema of plans over this report, for constrained decoding."""
    return _run(["plan-schema"], {"schema": schema, "limits": limits or {}})["schema"]


def solve(items: list[dict], target: str, tolerance: str | None = None, max_items: int = 3,
          max_solutions: int = 50) -> dict[str, Any]:
    """Which rows' amounts add up to `target`?"""
    payload = {"items": items, "target": target, "max_items": max_items, "max_solutions": max_solutions}
    if tolerance is not None:
        payload["tolerance"] = tolerance
    return _run(["solve"], payload)
