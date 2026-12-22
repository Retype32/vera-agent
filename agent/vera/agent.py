"""The agent: a question in, a checked answer out, with everything it did on show.

    question → planner proposes a plan → core checks it → (errors go back to the planner)
             → store runs it → answer worded from the result

Nothing the planner proposes runs unchecked. Query answers are rendered from checked
result cells; planning can still misunderstand a question. Optional conversational
prose uses weaker figure checks and is not equivalent to verified query results.

A manager's question ("how are we doing?", "what needs attention?") is not a request
for one figure; it is answered from the brief (`vera.insights`), a fixed set of queries
whose results are worded by code. Questions that name a figure still go to the planner.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any

from vera import answer as wording
from vera import audit as audits
from vera import insights, links
from vera.blocks import Block, blocks, one_block, set_against
from vera.counting import rows_or_things
from vera.coverage import (
    added_instead_of_compared,
    counted_for_read,
    invented,
    left_apart,
    look_alike_columns,
    look_alikes,
    nameless_winner,
    not_averaged,
    not_offered,
    over_no_rows,
    overlooked,
    ranked_amounts,
    spread_condition,
    too_fine,
    with_names,
)
from vera.cuts import Cut, cuts, one_cut
from vera.engine import PlanRun, run_plan
from vera.join import join_steps
from vera.levels import cross_totals, one_level
from vera.limits import more_than_all, overlapping
from vera.llm.ollama import ModelError
from vera.planner.base import Planner, Turn
from vera.report import Report
from vera.restate import measure_words, plural, restate
from vera.store import Store
from vera.totals import InnerTotal, inner_totals, keep_apart, whole_among

#: Times the planner may correct a plan the checker refused.
MAX_REPAIRS = 2
_RECONSIDER = ("Every name in the question is in the report, as listed under \"Found in the report\". If one reading "
               "is clearly the likeliest, reply with its plan: the person is shown how the question was read. If the "
               "report lacks what is asked for, reply the same again.")


@dataclass
class Attempt:
    """One proposal and what the checker made of it."""

    action: str
    plan: dict[str, Any] | None
    message: str
    errors: list[dict[str, str]] = field(default_factory=list)
    raw: str | None = None
    stats: dict[str, Any] | None = None


@dataclass
class Answer:
    #: "answered", "cannot_answer", "clarify" or "error".
    status: str
    text: str
    question: str
    planner: str
    #: The final result table, when answered.
    columns: list[dict[str, str]] = field(default_factory=list)
    rows: list[list[Any]] = field(default_factory=list)
    truncated: bool = False
    #: File rows behind the answer, when it lists rows of the report.
    source_rows: list[int] = field(default_factory=list)
    plan: dict[str, Any] | None = None
    #: Every step's SQL and result, for showing the work.
    trace: list[dict[str, Any]] = field(default_factory=list)
    attempts: list[Attempt] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    #: What was computed, in words, so that a misread question can be seen.
    read_as: str = ""
    #: Visible numeric summary cells bound to the corresponding checked result row and SQL step.
    claims: list[wording.CellClaim] = field(default_factory=list)
    #: For "which is higher?" over two figures: their names, winner first.
    compared: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


#: Gives the brief of a report, narrowed to a measure and groups when a question names them.
BriefSource = Callable[[Report, "str | None", "list[str]"], insights.Brief]


#: Pure conversational follow-ups in an active thread go straight to the verified analyst voice.
_CONVERSATIONAL_FOLLOWUP = re.compile(
    r"^(?:"
    r"(?:can you |could you |please )?(?:explain|elaborate|clarify|expand|break (?:it|that|this) down)"
    r"(?: (?:it|that|this|on (?:it|that|this)))?"
    r"(?: (?:a bit |some )?more| further| in (?:more )?detail| simply| plainly)?\??"
    r"|(?:tell me |say |give me )(?:a bit )?more(?: about (?:it|that|this|those|them))?\??"
    r"|(?:go on|continue|keep going)\??"
    r"|what does (?:that|this|it) mean\??"
    r"|why(?: (?:does (?:that|this|it) matter|"
    r"is (?:that|this|it)(?: (?:important|bad|flagged|an issue|a problem))?))?\??"
    r"|is (?:that|this|it) (?:bad|serious|normal|a problem|concerning|something to worry about)\??"
    r"|where should i start\??"
    r"|what should i (?:check|look at|do) first\??"
    r"|(?:thanks|thank you|thx|got it|makes sense|ok|okay|great|awesome|cool|nice)[!.,\s]*"
    r")$",
    re.IGNORECASE,
)


class Agent:
    def __init__(self, store: Store, planner: Planner, briefs: BriefSource | None = None,
                 managerial: bool = True, wording_chat: Any | None = None,
                 max_repairs: int = MAX_REPAIRS) -> None:
        self.store = store
        self.planner = planner
        self.briefs = briefs or (lambda report, measure, groups: insights.build(
            store, report, measure, groups or None))
        #: Answer managerial questions from the brief. Off, every question goes to the planner.
        self.managerial = managerial
        #: Optional local model used for briefing and conversational follow-ups (gated by check_figures).
        self.wording_chat = wording_chat
        self.max_repairs = max(0, int(max_repairs))
        self._findings_cache: dict[str, list[audits.Finding]] = {}
        self._totals_cache: dict[str, list[InnerTotal]] = {}
        self._blocks_cache: dict[str, list[list[Block]]] = {}
        self._cuts_cache: dict[str, list[Cut]] = {}
        self._levels_cache: dict[str, dict[int, InnerTotal]] = {}

    def _totals_in(self, report: Report) -> list[InnerTotal]:
        if report.id not in self._totals_cache:
            self._totals_cache[report.id] = inner_totals(self.store, report)
        return self._totals_cache[report.id]

    def _blocks_in(self, report: Report) -> list[list[Block]]:
        if report.id not in self._blocks_cache:
            self._blocks_cache[report.id] = blocks(self.store, report)
        return self._blocks_cache[report.id]

    def _cuts_in(self, report: Report) -> list[Cut]:
        if report.id not in self._cuts_cache:
            self._cuts_cache[report.id] = cuts(self.store, report, self._totals_in(report))
        return self._cuts_cache[report.id]

    def _levels_in(self, report: Report) -> dict[int, InnerTotal]:
        if report.id not in self._levels_cache:
            self._levels_cache[report.id] = cross_totals(self.store, report)
        return self._levels_cache[report.id]

    def _findings_for(self, report: Report) -> list[audits.Finding]:
        if report.id not in self._findings_cache:
            self._findings_cache[report.id] = audits.run(self.store, report)
        return self._findings_cache[report.id]

    def _history_allowed(self, report: Report, question: str, history: list[Turn] | None) -> str:
        """All verified metadata and prior verified replies that a conversational turn may cite."""
        parts = [
            question,
            report.file_name,
            report.profile.title or "",
            str(report.rows),
            str(len(report.profile.columns)),
            " ".join(c.label or c.name for c in report.profile.columns),
        ]
        for turn in (history or [])[-8:]:
            parts.append(turn.question)
            if turn.reply:
                parts.append(turn.reply)
        return "\n".join(parts)

    def _converse(self, report: Report, question: str, history: list[Turn] | None,
                  prior_attempts: list[Attempt] | None = None) -> Answer | None:
        """Respond in the conversational analyst voice, grounded in the report's verified brief, audit and history."""
        if self.wording_chat is None:
            return None
        brief = self.briefs(report, None, [])
        findings = self._findings_for(report)
        spoken, records = wording.converse_with_model(
            self.wording_chat, question, report, brief.facts, findings, history
        )
        attempts = list(prior_attempts or []) + [
            Attempt("chat", None, "", errors=r["errors"], raw=r["raw"], stats=r["stats"]) for r in records
        ]
        if spoken:
            return Answer("chat", spoken, question, self.planner.name, attempts=attempts)
        return None

    def ask(self, report: Report, question: str, history: list[Turn] | None = None) -> Answer:
        question = question.strip()
        attempts: list[Attempt] = []
        feedback: list[dict[str, str]] | None = None
        run: PlanRun | None = None
        if not question:
            return Answer("clarify", "What would you like to know about this report?", question, self.planner.name)
        if history and self.wording_chat is not None and _CONVERSATIONAL_FOLLOWUP.match(question):
            replied = self._converse(report, question, history)
            if replied is not None:
                return replied
        wanted = insights.intent(question) if self.managerial else None
        if wanted is not None:
            return self._from_brief(report, question, *wanted, history=history)
        found = links.find(question, report, self.store) if getattr(self.planner, "takes_links", False) else []
        reconsidered = False
        for _ in range(1 + self.max_repairs):
            try:
                proposal = (self.planner.propose(question, report, history, feedback, found) if found
                            else self.planner.propose(question, report, history, feedback))
            except ModelError as exc:
                return Answer("cannot_answer", "The local language model did not answer, so this question was not "
                              f"worked out ({exc}). Check that Ollama is running and ask again.", question,
                              self.planner.name, attempts=attempts)
            if proposal.action != "plan" or proposal.plan is None:
                if feedback and any(e["code"] == "unknown_value" for e in feedback):
                    return self._refused(question, attempts)
                attempts.append(Attempt(proposal.action, None, proposal.message,
                                        raw=proposal.raw, stats=proposal.stats))
                if found and not reconsidered and self.max_repairs and proposal.raw is not None \
                        and proposal.action in ("cannot_answer", "clarify") and not links.missing(question, found):
                    # The model gave up although every name in the question is in the report.
                    reconsidered = True
                    feedback = [{"code": "reconsider", "at": "question", "message": _RECONSIDER}]
                    continue
                if proposal.action == "chat":
                    allowed = self._history_allowed(report, question, history)
                    stray = wording.check_figures(proposal.message, [], allowed=allowed, allow_shorthand=True)
                    # When we have the conversational analyst voice, enrich multi-turn discussion or repair stray chat.
                    if self.wording_chat is not None and (history or stray):
                        replied = self._converse(report, question, history, prior_attempts=attempts)
                        if replied is not None:
                            return replied
                    if stray:
                        return Answer(
                            "cannot_answer",
                            "I want to make sure every number I share comes straight from the report — "
                            "ask me for a specific total, breakdown, or finding and I'll check it directly.",
                            question, self.planner.name, attempts=attempts,
                        )
                    return Answer("chat", proposal.message, question, self.planner.name, attempts=attempts)
                status = proposal.action if proposal.action in ("cannot_answer", "clarify") else "cannot_answer"
                return Answer(status, proposal.message, question, self.planner.name, attempts=attempts)
            run = run_plan(self.store, report, proposal.plan)
            joined = None if run.ok else join_steps(proposal.plan)
            if joined:
                again = run_plan(self.store, report, joined)
                run = again if again.ok else run
            if run.ok and run.plan:
                named = with_names(question, run.plan, report, self.store)
                if named is not run.plan:
                    run = run_plan(self.store, report, named)
            asked, kept_apart, mixed, several, heads = run.plan, None, None, None, []
            if run.ok:
                several = set_against(question, run.plan, report, self.store, self._blocks_in(report))
                grouped, group_note, heads = one_block(self.store, report, question, self._blocks_in(report), run.plan)
                single, one_way, mixed = one_cut(self.store, report, question, self._cuts_in(report), grouped,
                                                 ranking=False)
                apart, kept_apart = single, None
                if not mixed:
                    apart, kept_apart, mixed = keep_apart(self.store, report, self._totals_in(report), single)
                if not kept_apart and not mixed:
                    apart, kept_apart = whole_among(self.store, report, single)
                if not mixed:
                    apart, once = one_level(self.store, report, self._levels_in(report), apart)
                    apart, ranked, mixed = one_cut(self.store, report, question, self._cuts_in(report), apart,
                                                   ranking=True)
                    kept_apart = " ".join(filter(None, (group_note, one_way, kept_apart, once, ranked))) or None
                if kept_apart:
                    run = run_plan(self.store, report, apart)
            attempts.append(Attempt("plan", proposal.plan, proposal.message, run.errors,
                                    raw=proposal.raw, stats=proposal.stats))
            if run.ok:
                doubts = self._doubts(question, report, run, " ".join(t.question for t in history or []), heads)
                if not doubts:
                    break
                attempts[-1].errors = doubts
                run = None
            feedback = attempts[-1].errors
        if run is None or not run.ok:
            return self._refused(question, attempts)
        result = run.result
        assert result is not None
        which = (rows_or_things(question, run.plan or {}, report) or several or mixed
                 or (overlapping(run.plan, report, self.store) if run.plan else None)
                 or (look_alikes(question, run.plan, report, self.store) if run.plan else None)
                 or (look_alike_columns(question, run.plan, report) if run.plan else None)
                 or nameless_winner(run.plan or {}, report, result.columns, result.rows))
        if which:
            return Answer("clarify", which, question, self.planner.name, plan=asked, attempts=attempts)
        read_as = restate(asked, report.profile) if asked else ""
        if not result.rows and result.shape == "summary":
            # "No rows match" is no figure: more often the question was misread than answered.
            return Answer("cannot_answer", f"No row of the report fits that. I looked for: {read_as}.", question,
                          self.planner.name, plan=asked, attempts=attempts, read_as=read_as)
        if result.shape == "summary" and len(result.rows) == 1 and all(c in (None, "") for c in result.rows[0]):
            return Answer("cannot_answer", f"The report holds no figure for that. I looked for: {read_as}.", question,
                          self.planner.name, plan=asked, attempts=attempts, read_as=read_as)
        source_rows: list[int] = []
        if result.shape == "rows" and result.columns and result.columns[0]["name"] == "_row":
            source_rows = [row[0] for row in result.rows]
        for column in result.columns:
            known = report.profile.column(column["name"])
            column["label"] = known.label if known and known.label else column["name"].replace("_", " ")
            column["role"] = known.role if known else ("id" if column["name"] == "_row" else "measure")
        notes = [w["message"] for w in run.warnings] + ([kept_apart] if kept_apart else [])
        set_apart = wording.compare_two(question, result, measure_words(run.plan or {"steps": []}, report.profile),
                                        report.profile,
                                        frozenset(c["as"] for s in (run.plan or {"steps": []})["steps"]
                                                  for c in s.get("compute") or []))
        if set_apart:
            notes.insert(0, set_apart[0])
        unsound = insights.failed_checks(report)
        if unsound:
            notes.append(unsound)
        tie = self._tie_note(report, run, result)
        if tie:
            notes.append(tie)
        context = insights.context_note(run.plan or {}, result.columns, result.rows, result.truncated)
        if context:
            notes.append(context)
        if result.truncated:
            notes.append(f"Only the first {len(result.rows)} rows are shown.")
        # Do not let generated prose mix a verified number with the wrong entity, date or metric.
        # Render the result directly and expose row-bound evidence for the displayed summary cells.
        return Answer(
            "answered", wording.render(result, report.profile), question, self.planner.name,
            columns=result.columns, rows=result.rows, truncated=result.truncated, source_rows=source_rows,
            plan=run.plan, attempts=attempts, notes=notes,
            read_as=read_as,
            claims=wording.summary_claims(result, report.profile), compared=set_apart[1] if set_apart else [],
            trace=[{"id": s.id, "shape": s.shape, "sql": s.sql, "params": s.params,
                    "columns": s.columns, "rows": s.rows[:50], "row_count": len(s.rows),
                    "truncated": s.truncated} for s in run.steps],
        )

    def _tie_note(self, report: Report, run: PlanRun, result: wording.StepResult) -> str | None:
        """When a ranked step stops at `limit` and more rows tie at the cutoff figure, say so."""
        if not run.plan or not result.rows:
            return None
        steps = run.plan.get("steps") or []
        last_step = next((s for s in steps if s.get("id") == run.answer), None)
        if not last_step:
            return None
        orders = last_step.get("order_by") or []
        limit = last_step.get("limit")
        if not orders or not limit or len(result.rows) < limit or len(steps) >= 6:
            return None
        col_index = {c["name"]: i for i, c in enumerate(result.columns)}
        last_row = result.rows[-1]
        if any(o["by"] not in col_index or last_row[col_index[o["by"]]] is None for o in orders):
            return None
        shown_tied = sum(
            1 for row in result.rows
            if all(row[col_index[o["by"]]] == last_row[col_index[o["by"]]] for o in orders)
        )
        unbounded = {k: v for k, v in last_step.items() if k not in ("limit", "order_by")}
        taken_ids = {s.get("id") for s in steps}
        tie_id = "_ties" if "_ties" not in taken_ids else "_ties_check"
        prefix = [unbounded if s.get("id") == run.answer else s for s in steps]
        check_plan = {
            "steps": [*prefix, {
                "id": tie_id,
                "from": unbounded["id"],
                "filter": [{"col": o["by"], "op": "eq", "value": last_row[col_index[o["by"]]]} for o in orders],
                "measures": [{"fn": "count", "as": "n"}],
            }],
            "answer": tie_id,
        }
        tie_run = run_plan(self.store, report, check_plan)
        if not tie_run.ok or not tie_run.result or not tie_run.result.rows:
            return None
        total_tied = int(tie_run.result.rows[0][0])
        extra = total_tied - shown_tied
        if extra <= 0:
            return None
        by_col = orders[0]["by"]
        by_meta = result.columns[col_index[by_col]]
        by_label = by_meta.get("label") or by_col.replace("_", " ")
        shown_val = wording.show(last_row[col_index[by_col]], wording._kind(by_meta, report.profile))
        if result.shape == "rows":
            singular = report.profile.row_label or "row"
        else:
            groups = last_step.get("group_by") or []
            if len(groups) == 1 and isinstance(groups[0], str):
                col_prof = report.profile.column(groups[0])
                singular = (col_prof.label if col_prof and col_prof.label else groups[0].replace("_", " ")).lower()
            else:
                singular = "group"
        noun = plural(singular, extra)
        verb = "ties" if extra == 1 else "tie"
        if limit == 1:
            return (f"{extra} other {noun} {verb} at {by_label} = {shown_val} ({total_tied} in all); "
                    "only the first is shown.")
        return (f"{extra} more {noun} {verb} at {by_label} = {shown_val} ({total_tied} at that figure); "
                f"only the first {limit} are shown.")

    def _from_brief(self, report: Report, question: str, intent: str, kinds: set[str],
                    history: list[Turn] | None = None) -> Answer:
        """A manager's question, answered from the facts of the brief that bear on it."""
        measure, groups = insights.mentioned(question, report)
        brief = self.briefs(report, measure, groups)
        if groups:
            # A question that names a group wants that group ranked, whatever else it asks.
            kinds = kinds | {"breakdown"}
        facts = [f for f in brief.facts if f.kind in kinds]
        if groups:
            facts = [f for f in facts if f.kind != "breakdown" or f.about[0] in groups]
        if not facts:
            return Answer("cannot_answer", "This report has nothing to say on that: it has no amounts to rank "
                          "or follow over time.", question, "briefing")
        findings = self._findings_for(report) if "exceptions" in kinds else None
        if intent == "attention":
            table = next((f for f in facts if f.kind == "exceptions" and f.rows), facts[0])
        else:
            table = next((f for f in facts if f.kind in ("breakdown", "trend")), facts[0])
        columns = []
        for column in table.columns:
            known = report.profile.column(column["name"])
            columns.append(dict(column, label=(known.label if known and known.label
                                               else column["name"].replace("_", " ")),
                                role=known.role if known else ("measure" if column["type"] in ("int", "decimal")
                                                               else "dimension")))
        fallback = wording.render_brief_explanation(facts, findings)
        spoken: str | None = None
        attempts: list[Attempt] = []
        if self.wording_chat is not None:
            spoken, records = wording.explain_brief_with_model(
                self.wording_chat, question, report, facts, findings, intent, history=history
            )
            attempts = [
                Attempt("brief", None, "", errors=r["errors"], raw=r["raw"], stats=r["stats"]) for r in records
            ]
        note = (
            f"A manager's question ({intent}): explained from the report's verified brief and audit rules; "
            "every figure was checked against the results."
            if spoken
            else f"A manager's question ({intent}): answered from the report's brief, fixed queries worded by code."
        )
        return Answer(
            "answered", spoken or fallback, question, "briefing", columns=columns,
            rows=table.rows, attempts=attempts, notes=[note],
            trace=[{"id": f.kind, "shape": "summary", "sql": f.sql, "params": f.params, "columns": f.columns,
                    "rows": f.rows[:50], "row_count": len(f.rows), "truncated": False} for f in facts])

    def _doubts(self, question: str, report: Report, run: PlanRun, earlier: str = "",
                heads: list[str] | None = None) -> list[dict[str, str]]:
        """Why a plan that ran may still answer another question than the one asked."""
        if not run.plan or run.result is None:
            return []
        doubts = [w for w in run.warnings if w["code"] == "unused_step"]
        for found in (ranked_amounts(run.plan, report), counted_for_read(question, run.plan, report),
                      added_instead_of_compared(question, run.plan, report),
                      not_averaged(question, run.plan, report),
                      too_fine(question, run.plan, report),
                      not_offered(question, run.plan, report),
                      spread_condition(run.plan, report),
                      invented(f"{question} {earlier}", run.plan, report),
                      over_no_rows(run.plan, report, self.store),
                      more_than_all(run.plan, report, self.store),
                      left_apart(question, run.plan, report, run.result.rows),
                      overlooked(question, run.plan, report, [*run.result.rows, heads or []])):
            if found:
                doubts.append(found)
        return doubts

    def _refused(self, question: str, attempts: list[Attempt]) -> Answer:
        """No valid plan after every try: say what stood in the way, in the checker's words."""
        errors = attempts[-1].errors if attempts else []
        unknown = [e for e in errors if e["code"] == "unknown_value"]
        if unknown:
            # The question names something the report does not hold: ask, do not guess.
            return Answer("clarify", unknown[0]["message"] + " Which did you mean?", question,
                          self.planner.name, attempts=attempts)
        overlooked_names = next((e for e in errors if e["code"] == "overlooked"), None)
        if overlooked_names:
            named = overlooked_names["message"].removeprefix("The question names ").partition(", and the plan")[0]
            return Answer("cannot_answer", f"I could not find a place in this report for {named}, so I have not "
                          "answered. Please check the name, or ask with the report's own words.", question,
                          self.planner.name, attempts=attempts)
        if any(e["code"] == "no_rows" for e in errors):
            return Answer("cannot_answer", "No row of the report fits that, so there is no figure to give.", question,
                          self.planner.name, attempts=attempts)
        detail = errors[0]["message"] if errors else "no plan was proposed"
        return Answer("cannot_answer", f"I could not form a valid query for that ({detail})", question,
                      self.planner.name, attempts=attempts)
