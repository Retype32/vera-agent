"""Bounded multi-step investigation loop: plan -> inspect verified result -> follow-up -> Case File.

Every step executes through Vera's checked plan compiler (`vera-core`) and parameterised
DuckDB queries. When a local model drives the investigation, any final conclusion it writes
is gated by `answer.check_figures` against the verified step results, falling back to
deterministic code synthesis if any number drifts.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import time
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from vera import answer as wording
from vera import audit as audits
from vera.agent import Agent
from vera.engine import StepResult, run_plan
from vera.planner.base import Planner
from vera.planner.llm import card
from vera.profile import ColumnProfile
from vera.report import Report
from vera.store import Store

MIN_STEPS = 1
MAX_STEPS_CAP = 6
_VARIANCE_CUE = re.compile(
    r"\b(short|shortfall|off|missing|variance|diff|difference|discrepancy|gap|drop|decline|over|anomaly|why)\b",
    re.IGNORECASE,
)
_ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DMY_DATE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")

_INVESTIGATE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "action": {"enum": ["next_step", "conclude"]},
        "hypothesis": {"type": "string"},
        "question": {"type": "string"},
        "conclusion": {"type": "string"},
    },
    "required": ["action"],
}

_INVESTIGATE_SYSTEM = """You are Vera, a methodical local data investigator. You run a bounded \
step-by-step investigation over a tabular report using ONLY verified query steps.

At each turn, inspect the report schema, audit alerts, and results of prior steps, then reply with JSON:
- {"action": "next_step", "hypothesis": "why this step matters", "question": "one concrete data question"}
- {"action": "conclude", "conclusion": "concise findings citing ONLY verified numbers from prior steps"}

Rules:
- Ask concrete, answerable data questions (totals, breakdowns, filters, top items, or row listings).
- Do NOT repeat a question already asked.
- Only cite numbers that appeared verbatim in prior verified step outputs or the schema card."""


@dataclass
class InvestigationStep:
    step: int
    hypothesis: str
    question: str
    status: str
    summary: str
    columns: list[dict[str, str]] = field(default_factory=list)
    rows: list[list[Any]] = field(default_factory=list)
    plan: dict[str, Any] | None = None
    trace: list[dict[str, Any]] = field(default_factory=list)
    source_rows: list[int] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CaseFile:
    question: str
    report_id: str
    file_name: str
    planner: str
    status: str
    conclusion: str
    steps: list[InvestigationStep] = field(default_factory=list)
    source_rows: list[int] = field(default_factory=list)
    findings: list[dict[str, Any]] = field(default_factory=list)
    budget_used: int = 0
    budget_max: int = 4
    seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def render_text(self, show_work: bool = False) -> str:
        lines = [
            f"Investigation: {self.question}",
            f"Report: {self.file_name} ({self.status}, {self.budget_used}/{self.budget_max} steps, "
            f"{self.seconds:.2f}s)",
            "",
            self.conclusion,
        ]
        if self.steps:
            lines.append("")
            lines.append("Steps:")
            for s in self.steps:
                lines.append(f"  {s.step}. [{s.status}] {s.hypothesis}")
                lines.append(f"     Query: {s.question}")
                lines.append(f"     Result: {s.summary.splitlines()[0] if s.summary else '—'}")
                if show_work and s.trace:
                    for t in s.trace:
                        lines.append(f"     SQL ({t['id']}): {t['sql']} params={t['params']}")
        if self.source_rows:
            shown = ", ".join(str(r) for r in self.source_rows[:20])
            lines.append(f"\n[evidence file rows: {shown}{', …' if len(self.source_rows) > 20 else ''}]")
        return "\n".join(lines)


def _to_decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value).replace(",", ""))
    except InvalidOperation:
        return None


def _named_measure(report: Report, question: str) -> ColumnProfile | None:
    """The amount the question names, by its column name, heading, label or a synonym."""
    q = question.lower()
    measures = [c for c in report.profile.columns if c.role == "measure"]
    for m in sorted(measures, key=lambda c: -len(c.label or c.name)):
        phrases = [m.name.replace("_", " "), m.header.lower(), m.label.lower(), *(s.lower() for s in m.synonyms)]
        if any(p and re.search(rf"\b{re.escape(p)}\b", q) for p in phrases):
            return m
    return None


def _pick_target_measure(report: Report, question: str) -> ColumnProfile | None:
    q = question.lower()
    measures = [c for c in report.profile.columns if c.role == "measure"]
    if not measures:
        return None
    # 1. Exact mention of column name, label, or synonym in question.
    if (named := _named_measure(report, question)) is not None:
        return named
    # 2. Variance / discrepancy cue -> prefer difference relation target or variance-like column.
    if _VARIANCE_CUE.search(q):
        diff_rel = next((r for r in report.profile.relations if r.kind == "difference"), None)
        if diff_rel:
            col = report.profile.column(diff_rel.target)
            if col and col.role == "measure":
                return col
        for m in measures:
            low = f"{m.name} {m.label}".lower()
            if any(k in low for k in ("diff", "variance", "short", "refund", "discount", "cancel")):
                return m
    # 3. Primary non-part, non-copy measure with non-zero total.
    parts = {p for r in report.profile.relations if r.kind == "sum" and len(r.parts) >= 3 for p in r.parts}
    copies = {r.target for r in report.profile.relations if r.kind == "equal"}
    for m in measures:
        if m.name not in parts | copies and m.total not in (None, "0", "0.00"):
            return m
    return measures[0]


def _extract_scope_filters(report: Report, question: str) -> tuple[list[dict[str, Any]], str]:
    filters: list[dict[str, Any]] = []
    notes: list[str] = []
    q = question.lower()

    date_col = next((c for c in report.profile.columns if c.role == "date"), None)
    if date_col is not None:
        m_iso = _ISO_DATE.search(question)
        m_dmy = _DMY_DATE.search(question)
        if m_iso:
            d_str = f"{int(m_iso.group(1)):04d}-{int(m_iso.group(2)):02d}-{int(m_iso.group(3)):02d}"
            filters.append({"col": date_col.name, "op": "eq", "value": d_str})
            notes.append(f"{date_col.label or date_col.name} = {d_str}")
        elif m_dmy:
            y, mo, day = int(m_dmy.group(3)), int(m_dmy.group(2)), int(m_dmy.group(1))
            d_str = f"{y:04d}-{mo:02d}-{day:02d}"
            filters.append({"col": date_col.name, "op": "eq", "value": d_str})
            notes.append(f"{date_col.label or date_col.name} = {d_str}")

    for c in report.profile.columns:
        if c.role not in ("dimension", "id") or not c.values:
            continue
        for val in sorted(c.values, key=lambda v: -len(str(v))):
            s = str(val).strip()
            if len(s) >= 2 and re.search(rf"(?<!\w){re.escape(s.lower())}(?!\w)", q):
                filters.append({"col": c.name, "op": "eq", "value": int(val) if c.type == "int" else val})
                notes.append(f"{c.label or c.name} = {val}")
                break

    return filters, ", ".join(notes)


def _enrich_columns(report: Report, cols: list[dict[str, str]]) -> list[dict[str, str]]:
    out = []
    for col in cols:
        known = report.profile.column(col["name"])
        out.append(
            dict(
                col,
                label=known.label if known and known.label else col["name"].replace("_", " "),
                role=known.role if known else ("id" if col["name"] == "_row" else "measure"),
            )
        )
    return out


def _run_checked_plan(
    store: Store,
    report: Report,
    step_num: int,
    hypothesis: str,
    question: str,
    plan: dict[str, Any],
) -> tuple[InvestigationStep, StepResult | None]:
    run = run_plan(store, report, plan)
    if not run.ok or run.result is None:
        msg = run.errors[0]["message"] if run.errors else "Plan check failed."
        return (
            InvestigationStep(
                step=step_num, hypothesis=hypothesis, question=question, status="cannot_answer",
                summary=msg, plan=plan,
            ),
            None,
        )
    res = run.result
    cols = _enrich_columns(report, res.columns)
    source_rows: list[int] = []
    if res.shape == "rows" and cols and cols[0]["name"] == "_row":
        source_rows = [int(r[0]) for r in res.rows if r and r[0] is not None]
    enriched = StepResult(res.id, res.shape, cols, res.rows, res.truncated, res.sql, res.params)
    summary = wording.render(enriched, report.profile)
    trace = [
        {
            "id": s.id,
            "shape": s.shape,
            "sql": s.sql,
            "params": s.params,
            "columns": s.columns,
            "rows": s.rows[:50],
            "row_count": len(s.rows),
            "truncated": s.truncated,
        }
        for s in run.steps
    ]
    return (
        InvestigationStep(
            step=step_num, hypothesis=hypothesis, question=question, status="answered",
            summary=summary, columns=cols, rows=res.rows[:50], plan=run.plan,
            trace=trace, source_rows=source_rows,
        ),
        enriched,
    )


def _leader(step: InvestigationStep) -> str | None:
    """Who leads a step's result and with what figure, or None when it has no amount to lead by.

    The figure is the one the step was ordered by. Taking the last column instead would put
    another column's amount under this one's name.
    """
    last = (step.plan or {}).get("steps", [{}])[-1]
    order = (last.get("order_by") or [{}])[0]
    names = [c["name"] for c in step.columns]
    amounts = [c["name"] for c in step.columns if c.get("role") == "measure" and c.get("type") in ("int", "decimal")]
    ranked = order.get("by") if order.get("by") in amounts else None
    metric = ranked or (amounts[-1] if amounts else None)
    if metric is None:
        return None
    at = names.index(metric)
    rows = [r for r in step.rows if _to_decimal(r[at]) is not None]
    if not rows:
        return None
    # An unordered result has no leader on its first line, so look for the largest.
    top = rows[0] if ranked else max(rows, key=lambda r: _to_decimal(r[at]))
    column = step.columns[at]
    figure = f"{column.get('label') or metric.replace('_', ' ')} {wording.show(top[at], column['type'])}"
    if names[0] == "_row":
        side = "lowest" if order.get("dir") == "asc" else "highest"
        return f"{len(step.rows)} rows listed; the {side} is file row {top[0]}, with {figure}."
    who = ", ".join(str(top[i]) for i, name in enumerate(names) if name not in amounts and name != "_row")
    return f"{who} leads with {figure}." if who else None


def _synthesize_conclusion(
    question: str,
    report: Report,
    steps: list[InvestigationStep],
    findings: list[audits.Finding],
) -> str:
    answered = [s for s in steps if s.status == "answered"]
    if not answered:
        return "This investigation could not compute verified evidence from the report."
    bullets: list[str] = ["### Investigation summary"]
    for s in answered:
        first = s.summary.splitlines()[0] if s.summary else ""
        leader = _leader(s) if len(s.rows) > 1 and len(s.columns) >= 2 else None
        if leader:
            bullets.append(f"- **{s.hypothesis}**: {leader}")
        elif first:
            bullets.append(f"- **{s.hypothesis}**: {first}")
    if findings:
        bullets.append(
            f"- **Automated audit checks**: {len(findings)} finding"
            f"{'' if len(findings) == 1 else 's'} flagged in Worth a look "
            f"(top: {findings[0].title})."
        )
    all_rows = sorted({r for s in answered for r in s.source_rows})
    if all_rows:
        sample = ", ".join(str(r) for r in all_rows[:8])
        more = f" (+{len(all_rows) - 8} more)" if len(all_rows) > 8 else ""
        bullets.append(f"- **Evidence rows**: file lines {sample}{more}.")
    return "\n".join(bullets)


def _deterministic_steps(
    store: Store,
    report: Report,
    question: str,
    budget: int,
    start_step: int = 1,
) -> tuple[list[InvestigationStep], list[StepResult]]:
    steps: list[InvestigationStep] = []
    results: list[StepResult] = []
    measure = _pick_target_measure(report, question)
    if measure is None:
        return steps, results

    scope_filters, scope_label = _extract_scope_filters(report, question)
    filtered_cols = {f["col"] for f in scope_filters}
    dims = [
        c for c in report.profile.columns
        if c.role == "dimension" and 2 <= c.distinct <= 50 and c.name not in filtered_cols
    ]
    date_col = next((c for c in report.profile.columns if c.role == "date" and c.name not in filtered_cols), None)
    m_label = measure.label or measure.name

    # Step 1: Overall or scoped headline total & count.
    step_num = start_step
    if len(steps) < budget:
        headline_plan: dict[str, Any] = {
            "steps": [{
                "id": "scope",
                **({"filter": scope_filters} if scope_filters else {}),
                "measures": [
                    {"fn": "count", "as": "row_count"},
                    {"fn": "sum", "col": measure.name, "as": f"total_{measure.name}"[:32]},
                ],
            }]
        }
        hyp = f"Measure overall {m_label}" + (f" ({scope_label})" if scope_label else "")
        q_text = f"What are the count and total {m_label}" + (f" for {scope_label}?" if scope_label else "?")
        st, res = _run_checked_plan(store, report, step_num, hyp, q_text, headline_plan)
        steps.append(st)
        if res is not None:
            results.append(res)
        step_num += 1

    # Determine direction (worst negative shortfall vs highest positive amount).
    sort_dir = "desc"
    if steps and steps[-1].rows:
        total_val = _to_decimal(steps[-1].rows[0][-1])
        if total_val is not None and total_val < 0:
            sort_dir = "asc"

    # Step 2: Primary group breakdown.
    top_group_val: Any = None
    primary_dim: ColumnProfile | None = dims[0] if dims else None
    if len(steps) < budget and (primary_dim is not None or date_col is not None):
        group_key: Any = primary_dim.name if primary_dim is not None else {"col": date_col.name, "part": "month"}
        g_label = (primary_dim.label or primary_dim.name) if primary_dim is not None else "month"
        alias = f"total_{measure.name}"[:32]
        breakdown_plan: dict[str, Any] = {
            "steps": [{
                "id": "breakdown",
                **({"filter": scope_filters} if scope_filters else {}),
                "group_by": [group_key],
                "measures": [
                    {"fn": "count", "as": "rows"},
                    {"fn": "sum", "col": measure.name, "as": alias},
                ],
                "order_by": [{"by": alias, "dir": sort_dir}],
                "limit": 10,
            }]
        }
        hyp = f"Identify which {g_label} drives {m_label}"
        q_text = f"Total {m_label} by {g_label}"
        st, res = _run_checked_plan(store, report, step_num, hyp, q_text, breakdown_plan)
        steps.append(st)
        if res is not None:
            results.append(res)
            if st.rows and primary_dim is not None:
                top_group_val = st.rows[0][0]
        step_num += 1

    # Step 3: Drill down into top group contributor by secondary dimension or month.
    if len(steps) < budget and primary_dim is not None and top_group_val is not None:
        secondary_dim = dims[1] if len(dims) > 1 else None
        if secondary_dim is not None or date_col is not None:
            drill_key: Any = (
                secondary_dim.name if secondary_dim is not None else {"col": date_col.name, "part": "month"}
            )
            d_label = (secondary_dim.label or secondary_dim.name) if secondary_dim is not None else "month"
            alias = f"total_{measure.name}"[:32]
            drill_filters = [
                *scope_filters,
                {"col": primary_dim.name, "op": "eq",
                 "value": int(top_group_val) if primary_dim.type == "int" else top_group_val},
            ]
            drill_plan: dict[str, Any] = {
                "steps": [{
                    "id": "drilldown",
                    "filter": drill_filters,
                    "group_by": [drill_key],
                    "measures": [
                        {"fn": "count", "as": "rows"},
                        {"fn": "sum", "col": measure.name, "as": alias},
                    ],
                    "order_by": [{"by": alias, "dir": sort_dir}],
                    "limit": 10,
                }]
            }
            hyp = f"Drill into {top_group_val} by {d_label}"
            q_text = f"Total {m_label} by {d_label} for {top_group_val}"
            st, res = _run_checked_plan(store, report, step_num, hyp, q_text, drill_plan)
            steps.append(st)
            if res is not None:
                results.append(res)
            step_num += 1

    # Step 4: Inspect top contributing / exception source rows with _row traceability.
    if len(steps) < budget:
        row_filters = list(scope_filters)
        if primary_dim is not None and top_group_val is not None:
            row_filters.append({
                "col": primary_dim.name,
                "op": "eq",
                "value": int(top_group_val) if primary_dim.type == "int" else top_group_val,
            })
        is_variance = any(r.kind == "difference" and r.target == measure.name for r in report.profile.relations)
        if is_variance:
            row_filters.append({"col": measure.name, "op": "ne", "value": 0})
        select_cols = [c.name for c in report.profile.columns[:8]]
        if measure.name not in select_cols:
            select_cols[-1] = measure.name
        rows_plan: dict[str, Any] = {
            "steps": [{
                "id": "evidence_rows",
                **({"filter": row_filters} if row_filters else {}),
                "select": select_cols,
                "order_by": [{"by": measure.name, "dir": sort_dir}],
                "limit": 8,
            }]
        }
        hyp = f"Inspect top file rows contributing to {m_label}"
        q_text = f"List top rows by {m_label}" + (f" in {top_group_val}" if top_group_val else "")
        st, res = _run_checked_plan(store, report, step_num, hyp, q_text, rows_plan)
        if st.status != "answered" and row_filters:
            # Retry without strict filter if e.g. zero non-zero diff rows in top group.
            rows_plan["steps"][0].pop("filter", None)
            if scope_filters:
                rows_plan["steps"][0]["filter"] = scope_filters
            st, res = _run_checked_plan(store, report, step_num, hyp, q_text, rows_plan)
        steps.append(st)
        if res is not None:
            results.append(res)

    return steps, results


def investigate(
    store: Store,
    report: Report,
    question: str,
    planner: Planner,
    *,
    max_steps: int = 4,
    wording_chat: Any | None = None,
    today: dt.date | None = None,
) -> CaseFile:
    """Run a bounded multi-step investigation and return an auditable CaseFile."""
    started = time.perf_counter()
    budget = max(MIN_STEPS, min(int(max_steps), MAX_STEPS_CAP))
    q_clean = question.strip()
    if not q_clean:
        return CaseFile(
            question=question, report_id=report.id, file_name=report.file_name,
            planner=planner.name, status="cannot_answer",
            conclusion="Give a diagnostic question or hypothesis to investigate.",
            budget_used=0, budget_max=budget, seconds=round(time.perf_counter() - started, 4),
        )

    findings = audits.run(store, report)
    findings_dicts = [f.to_dict() for f in findings]
    chat = wording_chat or getattr(planner, "chat", None)
    steps: list[InvestigationStep] = []
    results: list[StepResult] = []
    conclusion: str | None = None

    if chat is not None:
        agent = Agent(store, planner, managerial=False)
        schema_card = card(report, today)
        finding_lines = "\n".join(f"- [{f.severity}] {f.title}: {f.detail}" for f in findings[:6]) or "- None"
        prior_notes: list[str] = []

        for step_idx in range(1, budget + 1):
            history_block = "\n\n".join(prior_notes) if prior_notes else "None yet."
            messages = [
                {"role": "system", "content": _INVESTIGATE_SYSTEM},
                {
                    "role": "user",
                    "content": (
                        f"{schema_card}\n\n"
                        f"Audit findings:\n{finding_lines}\n\n"
                        f"Original question: {q_clean}\n"
                        f"Step budget: {step_idx - 1}/{budget} used.\n\n"
                        f"Prior verified steps:\n{history_block}"
                    ),
                },
            ]
            try:
                try:
                    raw = chat.chat(messages, _INVESTIGATE_SCHEMA)
                except TypeError:
                    raw = chat.chat(messages)
                reply = json.loads(raw)
            except Exception:  # noqa: BLE001 - fall back to deterministic playbook on model failure
                break

            action = reply.get("action") if isinstance(reply, dict) else None
            if action == "conclude":
                candidate = str(reply.get("conclusion") or "").strip()
                if candidate and results:
                    allowed = "\n".join([q_clean, schema_card, finding_lines, *prior_notes])
                    if not wording.check_figures(candidate, results, allowed=allowed, allow_shorthand=True) \
                            and not wording.misplaced_figures(candidate, results):
                        conclusion = candidate
                break
            if action != "next_step":
                break
            next_q = str(reply.get("question") or "").strip()
            hyp = str(reply.get("hypothesis") or f"Step {step_idx}").strip()
            if not next_q:
                break
            ans = agent.ask(report, next_q)
            if ans.status != "answered":
                steps.append(
                    InvestigationStep(
                        step=step_idx, hypothesis=hyp, question=next_q,
                        status=ans.status, summary=ans.text, plan=ans.plan, trace=ans.trace,
                    )
                )
                break
            res_obj = StepResult(
                ans.trace[-1]["id"] if ans.trace else f"step_{step_idx}",
                ans.trace[-1]["shape"] if ans.trace else "summary",
                ans.columns, ans.rows, ans.truncated,
                ans.trace[-1]["sql"] if ans.trace else "",
                ans.trace[-1]["params"] if ans.trace else [],
            )
            results.append(res_obj)
            steps.append(
                InvestigationStep(
                    step=step_idx, hypothesis=hyp, question=next_q, status="answered",
                    summary=ans.text, columns=ans.columns, rows=ans.rows[:50],
                    plan=ans.plan, trace=ans.trace, source_rows=ans.source_rows,
                )
            )
            prior_notes.append(f"Step {step_idx} ({hyp}): Q={next_q}\nA={ans.text}")

    # If no LLM drove the loop (or if the first LLM step failed), execute deterministic checked steps.
    answered_count = sum(1 for s in steps if s.status == "answered")
    by_rules = answered_count == 0
    if by_rules:
        steps, results = _deterministic_steps(store, report, q_clean, budget, start_step=1)
        answered_count = sum(1 for s in steps if s.status == "answered")

    all_source_rows = sorted({r for s in steps for r in s.source_rows})
    if conclusion is None:
        conclusion = _synthesize_conclusion(q_clean, report, steps, findings)
        chosen = _pick_target_measure(report, q_clean)
        if by_rules and chosen is not None and _named_measure(report, q_clean) is None:
            # The playbook always has something to run. Say what it ran on when nobody asked for it.
            conclusion = (f"Your question names no amount in this report, so I looked at "
                          f"{chosen.label or chosen.name}. Name another amount to look into that instead.\n\n"
                          f"{conclusion}")

    status = "completed" if answered_count >= min(2, budget) else ("partial" if answered_count > 0 else "cannot_answer")
    return CaseFile(
        question=q_clean,
        report_id=report.id,
        file_name=report.file_name,
        planner=planner.name,
        status=status,
        conclusion=conclusion,
        steps=steps,
        source_rows=all_source_rows,
        findings=findings_dicts,
        budget_used=len(steps),
        budget_max=budget,
        seconds=round(time.perf_counter() - started, 4),
    )
