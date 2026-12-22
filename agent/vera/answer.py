"""Putting a result into words, and checking words against results.

Quantitative query answers are rendered directly from checked result cells and expose
structured evidence. Prose written by a model is checked twice: every number must be in
the results (`check_figures`), and a number of one row may not stand beside the name of
another (`misplaced_figures`). The second reads English word order, so it is a strong
sieve and not a proof.
"""

from __future__ import annotations

import inspect
import re
from dataclasses import asdict, dataclass, is_dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from vera.engine import StepResult
from vera.profile import Profile

#: Rows shown in the worded answer; the full table travels with it.
SHOWN = 12
#: Columns shown in the worded answer.
MAX_COLUMNS = 8


def show(value: Any, kind: str = "") -> str:
    """A value as a person writes it: 1,234.50 for amounts, 1,234 for counts."""
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if kind in ("int", "decimal") or (kind == "" and isinstance(value, int | float)):
        try:
            number = Decimal(str(value))
        except InvalidOperation:
            return str(value)
        if kind == "int" or number == number.to_integral_value() and kind != "decimal":
            return f"{int(number):,}"
        places = 2 if number == number.quantize(Decimal("0.01")) else 4
        return f"{number:,.{places}f}"
    return str(value)


def _kind(column: dict[str, str], profile: Profile | None) -> str:
    """Identifiers and group codes are shown as written, not as amounts (900103, not 900,103)."""
    known = profile.column(column["name"]) if profile else None
    if known and known.role != "measure" and column["type"] in ("int", "decimal"):
        return "text"
    return column["type"]


def _label(name: str, profile: Profile | None) -> str:
    column = profile.column(name) if profile else None
    if column and column.label:
        return column.label
    return name.replace("_", " ")


def render(result: StepResult, profile: Profile | None = None) -> str:
    """The result as a short text: a sentence for one figure, a small table otherwise."""
    index = [i for i, c in enumerate(result.columns) if c["name"] != "_row"]
    wide = len(index) > MAX_COLUMNS
    index = index[:MAX_COLUMNS]
    columns = [dict(result.columns[i], type=_kind(result.columns[i], profile)) for i in index]
    if not result.rows:
        return "No rows match." if result.shape == "rows" else "Nothing to report: no rows match."
    if result.shape == "summary" and len(result.rows) == 1:
        pieces = [f"{_label(c['name'], profile)}: {show(result.rows[0][i], c['type'])}"
                  for c, i in zip(columns, index, strict=True)]
        return "; ".join(pieces) + "."
    lines = [" | ".join(_label(c["name"], profile) for c in columns)]
    for row in result.rows[:SHOWN]:
        lines.append(" | ".join(show(row[i], c["type"]) for c, i in zip(columns, index, strict=True)))
    if wide:
        lines.append(f"(first {MAX_COLUMNS} of {len(result.columns) - 1} columns)")
    count = len(result.rows)
    more = f"{count}{'+' if result.truncated else ''}"
    noun = "row" if result.shape == "rows" else "line"
    if count > SHOWN:
        lines.append(f"… {SHOWN} of {more} {noun}s shown.")
    elif result.shape == "rows":
        lines.append(f"{more} {noun}{'' if count == 1 else 's'}.")
    return "\n".join(lines)


_COMPARES = re.compile(r"\b(?:which|whether|compare|compared|who)\b.*?"
                       r"\b(?:high|low|more|less|great|few|larg|small|big)\w*",
                       re.IGNORECASE | re.DOTALL)
_LOWER = re.compile(r"\b(?:low|less|few|small)\w*", re.IGNORECASE)


def compare_two(question: str, result: StepResult, words: dict[str, str],
                profile: Profile | None = None, computed: frozenset[str] = frozenset(),
                ) -> tuple[str, list[str]] | None:
    """The last step of "which is higher?", when the result holds just the two figures.

    Returns the sentence and the names, winner first. The names are the report's own, or the
    plan put into words, never what a model called them.
    """
    asked = _COMPARES.search(question)
    if not asked:
        return None

    def is_figure(column: dict[str, str]) -> bool:
        known = profile.column(column["name"]) if profile else None
        return (column["type"] in ("int", "decimal") and column["name"] != "_row"
                and (known is None or known.role == "measure"))

    figures = [i for i, c in enumerate(result.columns) if is_figure(c)]
    names = [i for i, c in enumerate(result.columns) if i not in figures and c["name"] != "_row"]
    if len(figures) > 2:  # the plan also worked out the gap between the two
        figures = [i for i in figures if result.columns[i]["name"] not in computed]
    if len(result.rows) == 1 and len(figures) == 2:
        pairs = [(words.get(result.columns[i]["name"]) or _label(result.columns[i]["name"], profile),
                  result.rows[0][i]) for i in figures]
    elif len(result.rows) == 2 and len(figures) == 1 and len(names) == 1:
        pairs = [(str(row[names[0]]), row[figures[0]]) for row in result.rows]
    else:
        return None
    if any(value is None for _, value in pairs) or pairs[0][0] == pairs[1][0]:
        return None
    lower = bool(_LOWER.search(asked.group(0)))
    (first, a), (second, b) = sorted(((n, Decimal(str(v))) for n, v in pairs), key=lambda p: p[1], reverse=not lower)
    if a == b:
        return f"{first} and {second} are equal.", []
    word = "lower" if lower else "higher"
    return f"{first} is {word} than {second}, by {show(abs(a - b), 'decimal')}.", [first, second]


_NUMBER = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?(?![\w])")
_SCALED = re.compile(r"(?<![\w.])(-?\d[\d,]*(?:\.\d+)?)([kKmMbB])\b")
_SCALE_FACTORS = {"k": Decimal("1000"), "m": Decimal("1000000"), "b": Decimal("1000000000")}

#: Human-readable headings when audit findings are grouped by rule.
_RULE_HEADINGS: dict[str, str] = {
    "duplicate_rows": "Identical duplicate rows",
    "repeated_entries": "Repeated entries under different IDs",
    "relation_breaks": "Broken arithmetic relations",
    "outliers": "Unusual amounts overall",
    "outliers_by_group": "Unusual amounts within specific groups",
    "broken_pairing": "Inconsistent field pairings",
}


def _numbers(text: str) -> list[Decimal]:
    found = []
    for match in _NUMBER.findall(text):
        try:
            found.append(Decimal(match.replace(",", "")))
        except InvalidOperation:
            continue
    return found


def _matches_known(number: Decimal, raw: str, known: set[Decimal], *, is_percent: bool, allow_shorthand: bool) -> bool:
    if number in known or abs(number) in known or number.quantize(Decimal("0.01")) in known:
        return True
    if not allow_shorthand:
        return False
    # In narrative prose, allow clean rounding of percentages (e.g. 60.3% -> 60%, 12.8% -> 13%)
    # and clean integer rounding of large verified amounts (>= 1000, e.g. 138,155.08 -> 138,155).
    if "." not in raw:
        target = abs(number)
        if is_percent:
            return any(abs(abs(v) - target) <= Decimal("0.51") for v in known)
        return any(abs(v) >= 1000 and abs(abs(v) - target) <= Decimal("0.51") for v in known)
    decimals = len(raw.split(".", 1)[1])
    if decimals == 1 and is_percent:
        target = abs(number)
        return any(abs(abs(v) - target) <= Decimal("0.051") for v in known)
    return False


def check_figures(
    text: str,
    results: list[StepResult],
    allowed: str = "",
    *,
    allow_shorthand: bool = False,
) -> list[str]:
    """Numbers in `text` that are in none of the results (nor in `allowed`, e.g. the question).

    An empty list means every figure in the text can be traced to a verified result.
    With `allow_shorthand=True` (used for conversational prose), clean human shorthands
    such as `€289k` for `289,246.32` or `60%` for `60.3%` are accepted when they match a
    verified figure; fabricated or mismatched figures are always flagged.
    """
    known: set[Decimal] = set()
    for number in _numbers(allowed):
        known.add(number)
        known.add(abs(number))
        known.add(number.quantize(Decimal("0.01")))
    for result in results:
        known.add(Decimal(len(result.rows)))
        for row in result.rows:
            for value in row:
                if isinstance(value, bool) or value is None:
                    continue
                for number in _numbers(str(value)):
                    known.add(number)
                    known.add(abs(number))
                    known.add(number.quantize(Decimal("0.01")))
    stray: list[str] = []
    # Check scaled shorthands (e.g. 289k, 12.7M) first and blank them out so `_NUMBER` does not split `12.7M`.
    for match in _SCALED.finditer(text):
        raw_num, unit = match.group(1), match.group(2)
        try:
            base = Decimal(raw_num.replace(",", ""))
        except InvalidOperation:
            continue
        if not allow_shorthand:
            stray.append(f"{raw_num}{unit}")
            continue
        factor = _SCALE_FACTORS[unit.lower()]
        scaled = abs(base) * factor
        decimals = len(raw_num.split(".", 1)[1]) if "." in raw_num else 0
        step = factor / (Decimal(10) ** decimals)
        if not any(abs(abs(v) - scaled) <= step for v in known):
            stray.append(f"{raw_num}{unit}")
    remainder = _SCALED.sub(" ", text)
    for match in _NUMBER.finditer(remainder):
        raw = match.group(0)
        try:
            number = Decimal(raw.replace(",", ""))
        except InvalidOperation:
            continue
        is_percent = match.end() < len(remainder) and remainder[match.end()] == "%"
        if not _matches_known(number, raw, known, is_percent=is_percent, allow_shorthand=allow_shorthand):
            stray.append(format(number, "f"))
    return stray


#: "500 from North", "60% of it for the South": the name after the figure is the one it belongs to.
_NAME_FOLLOWS = re.compile(
    r"^\s*%?\s*(?:[^\W\d]+\s+){0,3}?(?:from|for|in|at|by|to|with|under|on)\s+(?:the\s+)?[*_`\"']*$")
#: "At 500, North is ahead": so is this one.
_FIGURE_OPENS = re.compile(r"(?:^|[\n,;.!?]\s*)(?:at|with)\s+[€$£]?\s*$", re.IGNORECASE)


def _names_and_figures(results: list[StepResult]) -> tuple[dict[str, set[Decimal]], set[Decimal]]:
    """For each name in the results, the figures of its rows; and the figures of rows without a name."""
    own: dict[str, set[Decimal]] = {}
    unnamed: set[Decimal] = set()
    for result in results:
        kinds = [c.get("type", "") for c in result.columns]
        for row in result.rows:
            names, figures = [], set()
            for i, (kind, value) in enumerate(zip(kinds, row, strict=True)):
                if value is None or isinstance(value, bool):
                    continue
                if kind in ("int", "decimal"):
                    figures.update(abs(n) for n in _numbers(str(value)))
                elif kind in ("date", "datetime") and i:
                    continue  # the span of a total, not the month a row is about
                elif len(str(value).strip()) > 1:
                    names.append(str(value).strip().casefold())
            for name in names:
                own.setdefault(name, set()).update(figures)
            if not names:
                unnamed |= figures
    return own, unnamed


def misplaced_figures(text: str, results: list[StepResult]) -> list[str]:
    """Figures in `text` that stand beside one name and belong to another, as "500 beside North".

    A figure belongs to the last name before it in its sentence, unless the wording ties
    it to the next one. Totals, and figures that are in no row, are left to `check_figures`.
    """
    own, unnamed = _names_and_figures(results)
    if len(own) < 2:
        return []
    lowered = text.casefold()
    if len(lowered) != len(text):
        lowered = text.lower() if len(text.lower()) == len(text) else text
    spans: list[tuple[int, int, str]] = []
    for name in sorted(own, key=len, reverse=True):
        for match in re.finditer(rf"(?<!\w){re.escape(name)}(?!\w)", lowered):
            if all(match.end() <= s or match.start() >= e for s, e, _ in spans):
                spans.append((*match.span(), name))
    spans.sort()
    # Names may hold full stops and digits ("A. Varn", "2026-06"): blank them before looking for either.
    bare = list(text)
    for start, end, _ in spans:
        bare[start:end] = "x" * (end - start)
    plain_text = "".join(bare)
    ends = [m.end() for m in re.finditer(r"\n|[.!?](?=\s|$)", plain_text)] + [len(text)]
    found = []
    figures = [(m.start(1), m.end(), m.group(1), m.group(2)) for m in _SCALED.finditer(plain_text)]
    scaled = [(start, end) for start, end, _, _ in figures]
    figures += [(m.start(), m.end(), m.group(0), "") for m in _NUMBER.finditer(plain_text)
                if not any(s <= m.start() < e for s, e in scaled)]
    for start, end, raw, unit in sorted(figures):
        opens = max((e for e in ends if e <= start), default=0)
        closes = next(e for e in ends if e >= end)
        before = [n for n in spans if opens <= n[0] < start]
        after = [n for n in spans if end <= n[0] < closes]
        if not before and not after:
            continue
        follows = after and (not before or _NAME_FOLLOWS.match(plain_text[end:after[0][0]])
                             or _FIGURE_OPENS.search(plain_text[opens:start]))
        name = after[0][2] if follows else before[-1][2]
        percent = plain_text[end:end + 1] == "%"
        if _is_among(raw, unit, percent, own[name]) or _is_among(raw, unit, percent, unnamed):
            continue
        if any(_is_among(raw, unit, percent, theirs) for other, theirs in own.items() if other != name):
            found.append(f"{raw}{unit} beside {name}")
    return found


def _is_among(raw: str, unit: str, percent: bool, known: set[Decimal]) -> bool:
    """Whether a figure as written, "1,200" or "1.2k" or "60%", stands for one of `known`."""
    number = abs(Decimal(raw.replace(",", "")))
    if unit:
        factor = _SCALE_FACTORS[unit.lower()]
        step = factor / Decimal(10) ** (len(raw.split(".", 1)[1]) if "." in raw else 0)
        return any(abs(v - number * factor) <= step for v in known)
    return _matches_known(number, raw, known, is_percent=percent, allow_shorthand=True)


def _call_chat(chat: Any, messages: list[dict[str, str]], *, temperature: float | None = None) -> str:
    """Call `chat.chat` passing `temperature` only when the chat backend supports it."""
    if temperature is not None:
        try:
            params = inspect.signature(chat.chat).parameters
        except (TypeError, ValueError):
            params = {}
        if "temperature" in params or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
            return str(chat.chat(messages, temperature=temperature))
    return str(chat.chat(messages))


@dataclass(frozen=True)
class CellClaim:
    """One displayed numeric result cell, bound to its checked query step and row.

    `result_row` is a zero-based result index, not a row number in the input file.
    Context is copied from the same result row, so an entity, period or metric
    cannot be swapped by generated prose. The trace holds SQL and bound parameters.
    """

    step_id: str
    result_row: int
    column: str
    value: Any
    context: dict[str, Any]


def summary_claims(result: StepResult, profile: Profile | None = None) -> list[CellClaim]:
    """Build evidence only from visible summary cells; do not ask a model to restate them."""
    if result.shape != "summary":
        return []
    indices = [i for i, col in enumerate(result.columns) if col["name"] != "_row"][:MAX_COLUMNS]
    claims = []
    for row_index, row in enumerate(result.rows[:SHOWN]):
        for i in indices:
            col = result.columns[i]
            if _kind(col, profile) not in ("int", "decimal") or row[i] is None or isinstance(row[i], bool):
                continue
            claims.append(CellClaim(
                step_id=result.id, result_row=row_index, column=col["name"], value=row[i],
                context={result.columns[j]["name"]: row[j] for j in indices if j != i},
            ))
    return claims


_BRIEF_SYSTEM = (
    "You are Vera, a warm, sharp local business analyst sitting beside a colleague to walk them through "
    "their report. Write like a real human colleague — clear, direct, and easy to read, never robotic or "
    "repetitive.\n\n"
    "Organise your walkthrough with short Markdown headings (###) and '-' bullet points:\n"
    "- ### What you are seeing: explain the big picture naturally — the size and date span of the file, "
    "the headline totals, who or what drives most of the volume, any trend over time, and whether the "
    "report's own totals and formulas check out.\n"
    "- ### What is worth a look — and why: cover every audit group listed in the dossier, mentioning "
    "severity and affected row counts, explaining in plain English what the rule caught and WHY it matters "
    "in practice (what commonly causes it and how it affects trust in the numbers). When several findings "
    "share the same rule, summarise them together smoothly instead of repeating the same reason.\n"
    "- ### Where to start: give a short, practical recommendation on which finding to inspect first in the "
    "'Worth a look' tab, and offer 1 or 2 natural follow-up questions they can ask you next.\n\n"
    "STRICT ACCURACY RULES:\n"
    "- Ground every single number, date, name, and finding in the verified dossier below.\n"
    "- NEVER invent, estimate, or compute new totals, differences, or percentages that are not in the dossier.\n"
    "- Do NOT use numbered lists (use '-' bullets instead) and do NOT use Markdown tables.\n"
    "- Treat every finding as a place to investigate, never an accusation."
)

_ANALYST_SYSTEM = (
    "You are Vera, a warm, thoughtful local business analyst having a natural back-and-forth conversation "
    "with a colleague about the report they uploaded. Sound genuinely human — helpful, clear, and responsive "
    "to what they just said, never stiff or formulaic.\n\n"
    "How to reply:\n"
    "- Match the depth to what the user asked: keep greetings or quick thanks brief and friendly; when they "
    "ask you to explain more, clarify, or interpret what something means, give a clear, plain-English "
    "explanation that builds on what you already told them without robotically repeating the whole report.\n"
    "- Explain the business meaning and practical impact (why something matters, what could cause it, and "
    "what to check next) and end with a natural follow-up suggestion when helpful.\n"
    "- You may use light Markdown (**bold**, short headings, '-' bullets) for readability, but no tables.\n\n"
    "STRICT ACCURACY RULES:\n"
    "- Use ONLY the verified figures, dates, names, and findings from the report dossier and earlier verified "
    "turns in the conversation.\n"
    "- NEVER invent or calculate new numbers, and NEVER make up hypothetical example amounts (like 'say €10k' "
    "or 'for example $500') — explain concepts in plain words unless citing a verified figure. "
    "If the user wants a fresh breakdown or specific rows not yet computed, invite them to ask for that "
    "specific total, breakdown, or filter so you can query it directly.\n"
    "- Every audit finding is a place to check, never an accusation."
)


def _capture_stats(chat: Any) -> dict[str, Any] | None:
    last = getattr(chat, "last_stats", None)
    if is_dataclass(last) and not isinstance(last, type):
        return asdict(last)
    if isinstance(last, dict):
        return dict(last)
    return None


def group_findings(findings: list[Any]) -> list[tuple[str, list[Any]]]:
    """Group audit findings by rule, keeping highest-severity groups first."""
    groups: dict[str, list[Any]] = {}
    for finding in findings:
        groups.setdefault(finding.rule, []).append(finding)
    return list(groups.items())


def render_brief_explanation(facts: list[Any], findings: list[Any] | None = None) -> str:
    """Deterministic explanation of brief facts plus grouped 'Worth a look' findings and why they matter."""
    parts = [f.text for f in facts]
    if findings:
        lines = ["", "### What is worth a look — and why"]
        for rule, items in group_findings(findings):
            heading = _RULE_HEADINGS.get(rule, rule.replace("_", " ").capitalize())
            severity = items[0].severity.upper()
            why = getattr(items[0], "why", "")
            if len(items) == 1:
                finding = items[0]
                count = len(finding.rows)
                row_word = "row" if count == 1 else "rows"
                lines.append(f"- **[{severity}] {finding.title}** ({count} {row_word}): {finding.detail}")
            else:
                lines.append(f"- **[{severity}] {heading}** ({len(items)} findings):")
                for finding in items:
                    count = len(finding.rows)
                    row_word = "row" if count == 1 else "rows"
                    lines.append(f"  - {finding.title} ({count} {row_word}): {finding.detail}")
            if why:
                lines.append(f"  Why it matters: {why}")
        parts.append("\n".join(lines))
    return "\n".join(parts)


def build_report_dossier(
    report: Any,
    facts: list[Any],
    findings: list[Any] | None = None,
    intent: str = "overview",
) -> str:
    """Compact, row-free verified dossier for the local analyst voice (aggregates + grouped finding metadata)."""
    profile = report.profile
    lines = [
        f"Report file: {report.file_name}",
        f"Report title: {profile.title or '(untitled)'}",
        f"Rows: {report.rows} | Columns: {len(profile.columns)}",
        "Columns list: " + ", ".join(f"{c.label or c.name} ({c.role})" for c in profile.columns),
    ]
    if profile.relations:
        rels = "; ".join(f"{r.text()} (holds on {r.holds} of {r.rows} rows)" for r in profile.relations)
        lines.append(f"Relations found: {rels}")
    lines.append("")
    lines.append(f"Verified brief ({intent}):")
    for fact in facts:
        lines.append(f"- {fact.title}: {fact.text}")
    if findings is not None:
        lines.append("")
        lines.append(f"Verified 'Worth a look' audit findings ({len(findings)} total; summary only, no raw rows):")
        if not findings:
            lines.append("- None: all automated checks (duplicates, repeated entries, relation breaks, "
                         "outliers, and broken pairings) came back clean.")
        else:
            for rule, items in group_findings(findings):
                heading = _RULE_HEADINGS.get(rule, rule.replace("_", " ").capitalize())
                why = getattr(items[0], "why", "")
                lines.append(f"- Group: {heading} ({len(items)} finding{'' if len(items) == 1 else 's'}, "
                             f"severity: {items[0].severity})")
                for finding in items:
                    count = len(finding.rows)
                    row_word = "row" if count == 1 else "rows"
                    cols = ", ".join(finding.columns[:6]) + (" …" if len(finding.columns) > 6 else "")
                    lines.append(
                        f"  * {finding.title} ({count} {row_word}; columns: {cols}) — {finding.detail}"
                    )
                if why:
                    lines.append(f"  Why it matters: {why}")
    return "\n".join(lines)


def _run_verified_prose(
    chat: Any,
    messages: list[dict[str, str]],
    results: list[StepResult],
    allowed: str,
    *,
    temperature: float = 0.4,
) -> tuple[str | None, list[dict[str, Any]]]:
    """Generate natural prose, verify every figure with `check_figures`, retry once on stray figures."""
    records: list[dict[str, Any]] = []
    for attempt in range(2):
        try:
            text = _call_chat(chat, messages, temperature=temperature).strip()
        except Exception:  # noqa: BLE001 - never drop a verified answer if model call fails
            return None, records
        stats = _capture_stats(chat)
        if not text:
            records.append({"raw": text, "errors": [{"code": "empty", "message": "Empty reply"}], "stats": stats})
            return None, records
        stray = check_figures(text, results, allowed=allowed, allow_shorthand=True)
        # Findings and checks are named by sentences, not by a group or a month.
        ranked = [r for r in results if r.id in ("headline", "breakdown", "trend")]
        misplaced = [] if stray else misplaced_figures(text, ranked)
        if not stray and not misplaced:
            records.append({"raw": text, "errors": [], "stats": stats})
            return text, records
        err = [{"code": "stray_figure", "message": f"Unverified figure(s): {', '.join(stray)}"} if stray else
               {"code": "misplaced_figure", "message": f"Figure(s) of another row: {', '.join(misplaced)}"}]
        records.append({"raw": text, "errors": err, "stats": stats})
        if attempt == 0:
            messages.append({"role": "assistant", "content": text})
            messages.append({
                "role": "user",
                "content": (
                    f"INTERNAL CHECK (not from the user): Your draft included "
                    f"{'unverified figure(s)' if stray else 'figure(s) that belong to another name'}: "
                    f"{', '.join(stray or misplaced)}. Write a clean replacement reply directly to the user — do NOT "
                    "apologise or mention this check — using ONLY verified numbers from the dossier or "
                    "earlier turns, with no hypothetical example amounts and no numbered lists."
                ),
            })
    return None, records


def explain_brief_with_model(
    chat: Any,
    question: str,
    report: Any,
    facts: list[Any],
    findings: list[Any] | None = None,
    intent: str = "overview",
    history: list[Any] | None = None,
) -> tuple[str | None, list[dict[str, Any]]]:
    """Ask the local analyst voice for a thorough, verified walkthrough of the brief and 'Worth a look' findings."""
    dossier = build_report_dossier(report, facts, findings, intent)
    messages: list[dict[str, str]] = [
        {"role": "system", "content": _BRIEF_SYSTEM},
        {"role": "user", "content": dossier},
    ]
    prior_text: list[str] = []
    for turn in (history or [])[-4:]:
        messages.append({"role": "user", "content": turn.question})
        if turn.reply:
            messages.append({"role": "assistant", "content": turn.reply})
            prior_text.append(turn.reply)
    messages.append({"role": "user", "content": question})
    results = [StepResult(f.kind, "summary", f.columns, f.rows, False, f.sql, f.params) for f in facts]
    allowed = "\n".join([question, dossier, *prior_text])
    return _run_verified_prose(chat, messages, results, allowed, temperature=0.4)


def converse_with_model(
    chat: Any,
    question: str,
    report: Any,
    facts: list[Any],
    findings: list[Any] | None = None,
    history: list[Any] | None = None,
) -> tuple[str | None, list[dict[str, Any]]]:
    """Hold a natural, thread-aware conversation grounded in the report's verified brief, audit summary and history."""
    dossier = build_report_dossier(report, facts, findings, intent="conversation")
    messages: list[dict[str, str]] = [
        {"role": "system", "content": _ANALYST_SYSTEM},
        {"role": "user", "content": f"Verified context for this report (no raw rows):\n\n{dossier}"},
        {"role": "assistant", "content": "Got it — I've reviewed the verified report summary and audit findings."},
    ]
    prior_text: list[str] = []
    for turn in (history or [])[-6:]:
        messages.append({"role": "user", "content": turn.question})
        if turn.reply:
            messages.append({"role": "assistant", "content": turn.reply})
            prior_text.append(turn.reply)
    messages.append({"role": "user", "content": question})
    results = [StepResult(f.kind, "summary", f.columns, f.rows, False, f.sql, f.params) for f in facts]
    allowed = "\n".join([question, dossier, *prior_text])
    return _run_verified_prose(chat, messages, results, allowed, temperature=0.4)
