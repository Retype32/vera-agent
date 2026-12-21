"""Benchmark-only comparison arms for controlled ablation evaluations.

These arms exist exclusively inside `vera.evals` to compare Vera's checked plan
architecture against weaker baselines on synthetic and public test sets:

* `direct-sql`: asks the local model to emit raw DuckDB SQL directly (no plan
  language, no Rust checker, no repair loop). Only read-only SELECT/WITH queries
  are permitted against a single-table isolated in-memory copy, with external access disabled.
* `direct-answer`: passes raw table rows (up to a cap) directly in the prompt and
  lets the model answer without writing a query or running code.

Neither arm is exposed in interactive `Agent`, `Session`, `cli ask`, or the web
server, preserving Vera's production guarantee that unchecked SQL and model-written
figures never reach users.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import threading
from dataclasses import asdict, is_dataclass
from typing import Any

import duckdb

from vera.agent import Answer, Attempt
from vera.planner.llm import LLMPlanner, _calendar_context, card
from vera.report import Report
from vera.store import Store, plain, quote

ARMS = ("plan", "plan-no-repair", "direct-sql", "direct-answer")
MAX_DIRECT_ROWS = 80
MAX_SQL_INPUT_ROWS = 20_000
MAX_SQL_OUTPUT_ROWS = 200
SQL_TIMEOUT_SECONDS = 5.0

_FORBIDDEN_SQL = re.compile(
    r"\b(?:INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|ATTACH|DETACH|COPY|PRAGMA|CALL|"
    r"EXPORT|IMPORT|REPLACE|TRUNCATE|LOAD|INSTALL|VACUUM)\b",
    re.IGNORECASE,
)

_DIRECT_SQL_SYSTEM = """You turn a user question into one read-only DuckDB SQL query for the table described below.
Reply with one JSON object:
  {"action": "sql", "sql": "SELECT ..."}              when the table can answer the question
  {"action": "cannot_answer", "message": "why"}       when the question cannot be answered from the table

Rules:
- Query ONLY the DuckDB table name provided in the schema card.
- Output a single read-only SELECT or WITH ... SELECT statement (no semicolons, no DDL/DML).
- Use the exact column names listed."""

_DIRECT_SQL_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "action": {"enum": ["sql", "cannot_answer"]},
        "sql": {"type": "string"},
        "message": {"type": "string"},
    },
    "required": ["action"],
}

_DIRECT_ANSWER_SYSTEM = """You answer a question directly from the tabular data shown below.
Reply with one JSON object:
  {"action": "answer", "rows": [[...]], "text": "short summary"}   when the table answers the question
  {"action": "cannot_answer", "message": "why"}                     when the question cannot be answered

Rules:
- Put the exact answer cells in "rows" as a 2D array (e.g. [["1234.50"]] for one scalar figure,
  or [["North", "430.50"], ["South", "420.00"]] for a grouped table or ranking).
- Reply "cannot_answer" if the question asks for a column or entity not present in the table."""

_DIRECT_ANSWER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "action": {"enum": ["answer", "cannot_answer"]},
        "rows": {
            "type": "array",
            "items": {
                "type": "array",
                "items": {"type": ["string", "number", "boolean", "null"]},
            },
        },
        "text": {"type": "string"},
        "message": {"type": "string"},
    },
    "required": ["action"],
}


def extract_chat(planner: Any) -> Any | None:
    """Return the underlying `Chat` client from an `LLMPlanner` or `FallbackPlanner`, if any."""
    queue = [planner]
    seen: set[int] = set()
    while queue:
        node = queue.pop(0)
        if node is None or id(node) in seen:
            continue
        seen.add(id(node))
        if isinstance(node, LLMPlanner):
            return node.chat
        chat = getattr(node, "chat", None)
        if chat is not None and hasattr(chat, "chat"):
            return chat
        for attr in ("fallback", "primary"):
            child = getattr(node, attr, None)
            if child is not None:
                queue.append(child)
    return None


def model_manifest(chat: Any | None) -> dict[str, Any] | None:
    """Capture the installed model identity and generation settings for reproducibility."""
    if chat is None:
        return None
    get_info = getattr(chat, "model_info", None)
    if get_info is None:
        return None  # Test stand-ins do not claim a real model identity.
    info = get_info()
    if info is None:
        raise ValueError("The exact local model could not be identified.")
    return {
        "name": info.get("name") or info.get("model"),
        "digest": info.get("digest"),
        "num_ctx": chat.num_ctx,
        "num_predict": chat.num_predict,
        "num_thread": chat.num_thread,
        "temperature": 0,
        "seed": 0,
    }


def _capture_stats(chat: Any) -> dict[str, Any] | None:
    last = getattr(chat, "last_stats", None)
    if is_dataclass(last) and not isinstance(last, type):
        return asdict(last)
    if isinstance(last, dict):
        return dict(last)
    return None


def _validate_read_only_sql(sql: str) -> str:
    cleaned = sql.strip().rstrip(";").strip()
    if not cleaned:
        raise ValueError("Empty SQL query.")
    if ";" in cleaned:
        raise ValueError("Multiple SQL statements are not allowed.")
    upper = cleaned.lstrip().upper()
    if not (upper.startswith("SELECT") or upper.startswith("WITH")):
        raise ValueError("Only read-only SELECT or WITH queries are allowed.")
    if _FORBIDDEN_SQL.search(cleaned):
        raise ValueError("Mutating or administrative SQL keywords are not allowed.")
    return cleaned


def _isolated_eval_query(store: Store, report: Report, sql: str) -> tuple[list[str], list[tuple]]:
    """Run the intentionally weaker baseline against a bounded, single-table scratch database.

    This is defence in depth for synthetic/public evaluations, not a general untrusted SQL sandbox.
    Do not call it from an interactive path.
    """
    table = quote(report.table)
    if report.rows > MAX_SQL_INPUT_ROWS:
        raise ValueError(f"Direct SQL evaluation is limited to {MAX_SQL_INPUT_ROWS} input rows.")
    _, schema = store.query(f"DESCRIBE {table}")
    # Recreate actual storage types (including the store's DOUBLE fallback) without attaching any database.
    allowed_types = {"BIGINT", "DECIMAL(18,4)", "DOUBLE", "DATE", "TIMESTAMP", "BOOLEAN", "VARCHAR"}
    columns = []
    for name, kind, *_ in schema:
        if kind not in allowed_types:
            raise ValueError("Unsupported evaluation column type.")
        columns.append(f"{quote(name)} {kind}")
    _, rows = store.query(f"SELECT * FROM {table} LIMIT {MAX_SQL_INPUT_ROWS + 1}")
    if len(rows) > MAX_SQL_INPUT_ROWS:
        raise ValueError("Direct SQL input exceeds the evaluation row budget.")
    with duckdb.connect(":memory:", config={
        "enable_external_access": "false",
        "autoinstall_known_extensions": "false",
        "autoload_known_extensions": "false",
        "memory_limit": "128MB",
        "threads": "1",
        "max_temp_directory_size": "0B",
    }) as isolated:
        isolated.execute(f"CREATE TABLE {table} ({', '.join(columns)})")
        if rows:
            isolated.executemany(f"INSERT INTO {table} VALUES ({', '.join('?' for _ in columns)})", rows)
        statements = isolated.extract_statements(sql)
        if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
            raise ValueError("Expected exactly one SELECT statement.")
        timer = threading.Timer(SQL_TIMEOUT_SECONDS, isolated.interrupt)
        timer.start()
        try:
            cursor = isolated.execute(sql)
            names = [entry[0] for entry in cursor.description]
            return names, cursor.fetchmany(MAX_SQL_OUTPUT_ROWS + 1)
        finally:
            timer.cancel()
            timer.join()


def ask_direct_sql(
    store: Store,
    report: Report,
    question: str,
    chat: Any,
    today: dt.date | None = None,
) -> Answer:
    """Benchmark arm: ask the model for raw DuckDB SQL directly and execute without plan checking."""
    schema_card = card(report, today)
    col_names = ", ".join(c.name for c in report.profile.columns)
    messages = [
        {"role": "system", "content": _DIRECT_SQL_SYSTEM},
        {
            "role": "user",
            "content": (
                f"DuckDB table name: {quote(report.table)}\n"
                f"Exact DuckDB column names: {col_names}\n\n"
                f"{schema_card}"
            ),
        },
        {"role": "user", "content": f"Question: {question}"},
    ]
    raw = chat.chat(messages, _DIRECT_SQL_SCHEMA)
    stats = _capture_stats(chat)
    try:
        reply = json.loads(raw)
    except json.JSONDecodeError:
        return Answer(
            "cannot_answer",
            "The model did not reply with valid JSON.",
            question,
            "direct-sql",
            attempts=[Attempt("invalid", None, "Invalid JSON", raw=raw, stats=stats)],
        )
    action = reply.get("action") if isinstance(reply, dict) else None
    if action == "cannot_answer":
        msg = str(reply.get("message") or "The report does not hold that answer.").strip()
        return Answer(
            "cannot_answer",
            msg,
            question,
            "direct-sql",
            attempts=[Attempt("cannot_answer", None, msg, raw=raw, stats=stats)],
        )
    if action != "sql" or not isinstance(reply.get("sql"), str):
        return Answer(
            "cannot_answer",
            "The model did not supply an SQL query.",
            question,
            "direct-sql",
            attempts=[Attempt("invalid", None, "Missing sql", raw=raw, stats=stats)],
        )
    sql = reply["sql"]
    try:
        safe_sql = _validate_read_only_sql(sql)
        names, rows = _isolated_eval_query(store, report, safe_sql)
    except Exception as exc:  # noqa: BLE001 - benchmark records SQL failures as invalid attempts
        err = {"code": "sql_error", "message": str(exc)}
        return Answer(
            "cannot_answer",
            f"SQL failed: {exc}",
            question,
            "direct-sql",
            attempts=[Attempt("invalid", None, str(exc), errors=[err], raw=raw, stats=stats)],
        )
    plain_rows = [[plain(v) for v in row] for row in rows[:MAX_SQL_OUTPUT_ROWS]]
    columns = [{"name": n, "type": "text"} for n in names]
    text = (
        "; ".join(str(v) for v in plain_rows[0])
        if len(plain_rows) == 1
        else f"{len(plain_rows)} rows returned."
    )
    return Answer(
        "answered",
        text,
        question,
        "direct-sql",
        columns=columns,
        rows=plain_rows,
        truncated=len(rows) > MAX_SQL_OUTPUT_ROWS,
        attempts=[Attempt("sql", None, safe_sql, raw=raw, stats=stats)],
        trace=[
            {
                "id": "direct_sql",
                "shape": "sql",
                "sql": safe_sql,
                "params": [],
                "columns": columns,
                "rows": plain_rows[:50],
                "row_count": len(plain_rows),
                "truncated": len(rows) > MAX_SQL_OUTPUT_ROWS,
            }
        ],
    )


def ask_direct_answer(
    store: Store,
    report: Report,
    question: str,
    chat: Any,
    today: dt.date | None = None,
) -> Answer:
    """Benchmark arm: show table rows directly to the model and ask for the answer without SQL."""
    ref = today or dt.date.today()
    col_names = [c.name for c in report.profile.columns]
    _, rows = store.query(
        f"SELECT {', '.join(quote(c) for c in col_names)} FROM {quote(report.table)} "
        f"ORDER BY _row LIMIT {MAX_DIRECT_ROWS}"
    )
    table_lines = [" | ".join(col_names)]
    for row in rows:
        table_lines.append(" | ".join("" if v is None else str(plain(v)) for v in row))
    trunc_note = (
        f"Showing first {len(rows)} of {report.rows} rows."
        if report.rows > len(rows)
        else f"Total rows: {report.rows}."
    )
    context = (
        f"Report: {report.profile.title or report.file_name}. {trunc_note}\n"
        f"Today is {ref.isoformat()} ({_calendar_context(ref)}).\n\n"
        + "\n".join(table_lines)
    )
    messages = [
        {"role": "system", "content": _DIRECT_ANSWER_SYSTEM},
        {"role": "user", "content": context},
        {"role": "user", "content": f"Question: {question}"},
    ]
    raw = chat.chat(messages, _DIRECT_ANSWER_SCHEMA)
    stats = _capture_stats(chat)
    try:
        reply = json.loads(raw)
    except json.JSONDecodeError:
        return Answer(
            "cannot_answer",
            "The model did not reply with valid JSON.",
            question,
            "direct-answer",
            attempts=[Attempt("invalid", None, "Invalid JSON", raw=raw, stats=stats)],
        )
    action = reply.get("action") if isinstance(reply, dict) else None
    if action == "cannot_answer":
        msg = str(reply.get("message") or "Cannot answer from the table.").strip()
        return Answer(
            "cannot_answer",
            msg,
            question,
            "direct-answer",
            attempts=[Attempt("cannot_answer", None, msg, raw=raw, stats=stats)],
        )
    if action != "answer" or not isinstance(reply.get("rows"), list):
        return Answer(
            "cannot_answer",
            "The model did not return answer rows.",
            question,
            "direct-answer",
            attempts=[Attempt("invalid", None, "Missing rows", raw=raw, stats=stats)],
        )
    parsed_rows = [[plain(cell) for cell in r] for r in reply["rows"] if isinstance(r, list)]
    if not parsed_rows:
        return Answer(
            "cannot_answer",
            "No answer rows returned.",
            question,
            "direct-answer",
            attempts=[Attempt("invalid", None, "Empty rows", raw=raw, stats=stats)],
        )
    text = str(reply.get("text") or "").strip() or "; ".join(str(v) for v in parsed_rows[0])
    width = max(len(r) for r in parsed_rows)
    columns = [{"name": f"col_{i}", "type": "text"} for i in range(width)]
    return Answer(
        "answered",
        text,
        question,
        "direct-answer",
        columns=columns,
        rows=parsed_rows,
        attempts=[Attempt("answer", None, text, raw=raw, stats=stats)],
    )
