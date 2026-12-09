"""Running a plan: the core checks and compiles it, the store executes it."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from vera import core
from vera.report import LIMITS, Report
from vera.store import Store, plain


@dataclass
class StepResult:
    id: str
    #: "rows" (rows of the report) or "summary" (grouped or measured).
    shape: str
    columns: list[dict[str, str]]
    rows: list[list[Any]]
    #: True when the result was cut at the row limit.
    truncated: bool
    sql: str
    params: list[Any]


@dataclass
class PlanRun:
    ok: bool
    errors: list[dict[str, str]] = field(default_factory=list)
    warnings: list[dict[str, str]] = field(default_factory=list)
    #: The plan as it ran, in the columns' own spelling.
    plan: dict[str, Any] | None = None
    steps: list[StepResult] = field(default_factory=list)
    answer: str | None = None

    @property
    def result(self) -> StepResult | None:
        return next((s for s in self.steps if s.id == self.answer), None)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def run_plan(store: Store, report: Report, plan: dict[str, Any]) -> PlanRun:
    """Check `plan` against the report; if it passes, run every step and return the results."""
    reply = core.compile_plan(report.schema(), plan, LIMITS)
    if not reply["ok"]:
        return PlanRun(ok=False, errors=reply["errors"], warnings=reply["warnings"])
    compiled = reply["compiled"]
    steps = []
    for step in compiled["steps"]:
        _, rows = store.query(step["sql"], step["params"])
        truncated = len(rows) > compiled["max_rows"]
        steps.append(StepResult(
            id=step["id"], shape=step["shape"], columns=step["columns"],
            rows=[[plain(v) for v in row] for row in rows[:compiled["max_rows"]]],
            truncated=truncated, sql=step["sql"], params=step["params"],
        ))
    return PlanRun(ok=True, warnings=reply["warnings"], plan=reply["plan"], steps=steps,
                   answer=compiled["answer"])
