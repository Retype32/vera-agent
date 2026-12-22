"""Join the steps of a plan that each work out one figure, so that they can be combined.

A step of a plan reads the report or one earlier step, never two. A small model often works
out two figures correctly, each in its own step, and then subtracts them in a third, which
the checker refuses because the third step can see only one of them. The same meaning fits
in one step, where each figure has its own filter. This module writes it that way.

It changes the shape of a plan and nothing else: no column, value or operation is added. The
result goes through the checker like any other plan, and a plan it does not fully recognise
is left alone.
"""

from __future__ import annotations

from typing import Any


def _figures_only(step: dict[str, Any]) -> bool:
    """A step that reads the report and gives one row of figures."""
    return bool(step.get("measures")) and not any(step.get(k) for k in ("from", "group_by", "select"))


def _arithmetic_only(step: dict[str, Any]) -> bool:
    return bool(step.get("compute")) and not any(step.get(k) for k in ("measures", "group_by", "filter", "select"))


def join_steps(plan: dict[str, Any]) -> dict[str, Any] | None:
    """`plan` as one step, or None when its steps are not separate figures and arithmetic on them."""
    steps = plan.get("steps") or []
    if len(steps) < 2 or plan.get("answer") not in (None, steps[-1].get("id")) or not _arithmetic_only(steps[-1]):
        return None
    measures: list[dict[str, Any]] = []
    compute: list[dict[str, Any]] = []
    for step in steps:
        if _figures_only(step):
            for measure in step["measures"]:
                conditions = [*(step.get("filter") or []), *(measure.get("filter") or [])]
                measures.append({**measure, "filter": conditions} if conditions else measure)
        elif not _arithmetic_only(step):
            return None
        compute.extend(step.get("compute") or [])
    names = [item.get("as") for item in (*measures, *compute)]
    if None in names or len(set(names)) != len(names):
        return None
    return {"steps": [{"id": steps[-1]["id"], "measures": measures, "compute": compute}], "answer": steps[-1]["id"]}
