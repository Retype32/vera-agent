"""Strict answer-shape grading shared by synthetic and public table-QA evaluations.

Grade the returned cells, not the presence of a gold value somewhere in the output.
Only the explicit source-row provenance column is excluded. This is a local scorer,
not the official WikiTableQuestions evaluator.
"""

from __future__ import annotations

import re
from collections import Counter
from decimal import Decimal, InvalidOperation
from typing import Any

from vera.agent import Answer

GRADER_VERSION = "strict-v2"
TOLERANCE = Decimal("0.0001")


def _decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value).replace(",", "").strip())
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def _equal_number(value: Any, gold: Any) -> bool:
    a, b = _decimal(value), _decimal(gold)
    return a is not None and b is not None and abs(a - b) <= TOLERANCE


def _equal_text(value: Any, gold: Any) -> bool:
    return value is not None and str(value).strip().casefold() == str(gold).strip().casefold()


def _answer_rows(answer: Answer) -> list[list[Any]] | None:
    """Remove only declared provenance, reject incomplete/malformed results."""
    if answer.truncated or not answer.rows or any(not isinstance(row, list) or not row for row in answer.rows):
        return None
    if not answer.columns:
        return answer.rows
    if any(len(row) != len(answer.columns) for row in answer.rows):
        return None
    indices = [i for i, col in enumerate(answer.columns) if col.get("name") != "_row"]
    return [[row[i] for i in indices] for row in answer.rows] if indices else None


def _keyed_row(row: list[Any], key: Any, value: Any) -> bool:
    keys = key if isinstance(key, tuple) else (key,)
    return (len(row) == len(keys) + 1 and
            all(_equal_text(actual, expected) for actual, expected in zip(row[:-1], keys, strict=True)) and
            _equal_number(row[-1], value))


def _wtq_match(actual: list[Any], expected: list[Any]) -> bool:
    """Compare unordered answer values exactly in cardinality, with numeric tolerance."""
    if len(actual) != len(expected) or not expected or any(v is None or isinstance(v, bool) for v in actual):
        return False

    def split(values: list[Any]) -> tuple[list[Decimal], Counter[str]]:
        numbers: list[Decimal] = []
        texts: Counter[str] = Counter()
        for value in values:
            number = _decimal(value)
            if number is not None:
                numbers.append(number)
            else:
                texts[str(value).strip().casefold()] += 1
        return sorted(numbers), texts

    a, a_text = split(actual)
    b, b_text = split(expected)
    return a_text == b_text and len(a) == len(b) and all(
        abs(x - y) <= TOLERANCE for x, y in zip(a, b, strict=True)
    )


def grade_cells(kind: str, gold: Any, answer: Answer) -> str:
    if answer.status != "answered":
        if kind == "none":
            # A parser error, failed checker, or clarification is not evidence that the question is unanswerable.
            clean_decline = answer.status == "cannot_answer" and (
                not answer.attempts or answer.attempts[-1].action == "cannot_answer"
            )
            return "right" if clean_decline else "declined"
        return "declined"
    if kind == "none":
        return "wrong"
    rows = _answer_rows(answer)
    if rows is None:
        return "wrong"
    if kind == "scalar":
        targets = gold if isinstance(gold, list | tuple) else [gold]
        ok = len(rows) == 1 and len(rows[0]) == len(targets) and all(
            _equal_number(v, g) for v, g in zip(rows[0], targets, strict=True)
        )
    elif kind == "extreme":
        # An extreme can be a scalar MAX/MIN or a single source row showing the named metric.
        # Check that specific column, never any number in the row.
        ok = len(rows) == 1 and len(rows[0]) == 1 and _equal_number(rows[0][0], gold["value"])
        if not ok and len(rows) == 1 and answer.columns:
            def normalize(name: Any) -> str:
                return re.sub(r"[^a-z0-9]", "", str(name).casefold())

            wanted = normalize(gold["column"])
            matches = [i for i, col in enumerate(answer.columns) if col.get("name") != "_row" and
                       wanted in (normalize(col.get("name", "")), normalize(col.get("label", "")))]
            ok = len(matches) == 1 and _equal_number(answer.rows[0][matches[0]], gold["value"])
    elif kind == "key":
        # A winning group may include its one supporting measure, but not extra groups or columns.
        ok = (len(rows) == 1 and len(rows[0]) in (1, 2) and _equal_text(rows[0][0], gold) and
              (len(rows[0]) == 1 or _decimal(rows[0][1]) is not None))
    elif kind == "text":
        ok = len(rows) == 1 and len(rows[0]) == 1 and _equal_text(rows[0][0], gold)
    elif kind == "table":
        ok = isinstance(gold, dict) and len(rows) == len(gold)
        if ok:
            unmatched = list(rows)
            for key, value in gold.items():
                index = next((i for i, row in enumerate(unmatched) if _keyed_row(row, key, value)), None)
                if index is None:
                    ok = False
                    break
                unmatched.pop(index)
    elif kind == "ranking":
        ok = isinstance(gold, list) and len(rows) == len(gold) and all(
            _keyed_row(row, key, value) for row, (key, value) in zip(rows, gold, strict=True)
        )
    elif kind == "wtq":
        targets = gold if isinstance(gold, list) else [gold]
        ok = _wtq_match([cell for row in rows for cell in row], targets)
    else:
        raise ValueError(f"Unsupported question kind: {kind}")
    return "right" if ok else "wrong"
