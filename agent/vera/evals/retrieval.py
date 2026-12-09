"""Benchmark lexical, dense embedding, and hybrid RRF retrieval across multi-sheet workbooks."""

from __future__ import annotations

import statistics
import tempfile
import time
from collections import defaultdict
from pathlib import Path

from vera import synth
from vera.memory import Memory
from vera.retrieve import Embedder, choose_embedder

#: Category tag produced by `vera.categorize` for each synthetic family.
_FAMILY_TO_CATEGORY = {
    "deposits": "cash",
    "sales": "sales",
    "timesheets": "workforce",
    "stock": "inventory",
    "ledger": "finance",
    "expenses": "expenses",
}

#: Schema-level queries per category spanning exact terms, typos, and morphological/paraphrase forms.
_SCHEMA_QUERIES: dict[str, list[tuple[str, str]]] = {
    "deposits": [
        ("exact", "total counted vs declared cash deposits"),
        ("exact", "deposit detail by rule location and seal"),
        ("typo", "deposets counted by casher"),
        ("typo", "declard seal difrence"),
        ("morphological", "cashiering banknotes counting sealed deposits"),
        ("morphological", "declared takings and sealing discrepancies"),
        ("compound", "cashbox sealing discrepancies"),
        ("compound", "banknote counts vs declared takings"),
    ],
    "sales": [
        ("exact", "total revenue and discount by store"),
        ("exact", "units sold by product and unit price"),
        ("typo", "revenew by stor and prodcut"),
        ("typo", "unit price discnt per sale"),
        ("morphological", "merchandised storekeeper selling prices"),
        ("morphological", "discounted retailing revenues across stores"),
        ("compound", "retailing merchandise turnover"),
        ("compound", "shopfront discounting and unit pricing"),
    ],
    "timesheets": [
        ("exact", "gross pay and overtime hours by department"),
        ("exact", "regular hours and hourly rate per employee"),
        ("typo", "grospay overtim by departmnt"),
        ("typo", "employe hourly rat timeshet"),
        ("morphological", "departmentalized staffing payrolls and overtime"),
        ("morphological", "compensated employees working extra hours"),
        ("compound", "overpayments and hourly paychecks"),
        ("compound", "staffing payrates and weekly shifts"),
    ],
    "stock": [
        ("exact", "stock value and closing qty by warehouse"),
        ("exact", "opening qty received issued and unit cost per sku"),
        ("typo", "warehose stck valeu by sku"),
        ("typo", "openng closng quantty unit cst"),
        ("morphological", "inventoried warehousing valuations and issuances"),
        ("morphological", "stocked items receiving and closing quantities"),
        ("compound", "restocking warehouse valuations"),
        ("compound", "storeroom goods and unit costing"),
    ],
    "ledger": [
        ("exact", "transaction ledger amount fee charged by account"),
        ("exact", "posted teller entries and reference"),
        ("typo", "accont ledger tellr chrgd"),
        ("typo", "transction refrence postd fee"),
        ("morphological", "accounting ledgers crediting and charging tellers"),
        ("morphological", "transactional postings with banking fees"),
        ("compound", "bankbook journal charges"),
        ("compound", "teller debiting and account fees"),
    ],
    "expenses": [
        ("exact", "expense claims gross vat and net by claimant"),
        ("exact", "submitted claim no by cost centre and category"),
        ("typo", "expnse cliamant cost cntre"),
        ("typo", "submtted claim gross vat"),
        ("morphological", "claimants submitting expensed vat claims"),
        ("morphological", "costing centres claiming net and gross"),
        ("compound", "receipt reimbursement claims"),
        ("compound", "claimant spending and tax totals"),
    ],
}


def _ranked_reports(memory: Memory, query: str, mode: str) -> list[str]:
    scores: dict[str, float] = {}
    for hit in memory.search(query, limit=60, mode=mode):
        scores[hit.report_id] = scores.get(hit.report_id, 0.0) + hit.score
    return [rid for rid, _ in sorted(scores.items(), key=lambda kv: -kv[1])]


def _pct(part: int, whole: int) -> str:
    return f"{100 * part / whole:.1f}%" if whole else "—"


def run_retrieval_eval(
    embedder: Embedder | None = None,
    *,
    embedder_mode: str = "hash",
    seed: int = 7,
) -> str:
    """Ingest 4 multi-sheet workbooks (24 data sheets + notes/empty) and benchmark retrieval modes."""
    chosen_embedder = embedder or choose_embedder(embedder_mode)
    if chosen_embedder is None:
        raise ValueError("Retrieval evaluation requires an active embedder (hash, ollama, or auto).")

    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        memory = Memory(base / "retrieval_eval.duckdb", embedder=chosen_embedder)
        try:
            by_cat: dict[str, set[str]] = defaultdict(set)
            # Build 4 workbooks, each containing all 6 families plus Notes & Empty sheets.
            # Extract sheet-unique text values where available for fine-grained single-sheet routing queries.
            queries: list[tuple[str, str, set[str]]] = []
            sheet_values: list[tuple[str, str, str]] = []  # (report_id, category, unique_hint)

            for wb_idx in range(4):
                truths = [synth.make(family, seed * 100 + wb_idx * 10 + j)
                          for j, family in enumerate(synth.FAMILIES)]
                wb_path, written = synth.write_workbook(truths, base, f"pack_{wb_idx}")
                remembered = memory.remember(wb_path)
                for item in remembered:
                    if item.status != "new" or not item.id:
                        continue
                    by_cat[item.category].add(item.id)
                    if item.sheet and item.sheet in written:
                        w = written[item.sheet]
                        # Find a text dimension/id value in this sheet for value-lookup tests.
                        text_cols = [c.header for c in w.truth.columns if c.type == "text"]
                        if text_cols and w.rows:
                            val = str(w.rows[0][text_cols[0]])
                            if len(val) >= 4:
                                sheet_values.append((item.id, item.category, val))

            # Build balanced query suite: 36 schema queries + value queries whose text appears in specific reports.
            for family, qlist in _SCHEMA_QUERIES.items():
                cat = _FAMILY_TO_CATEGORY[family]
                targets = by_cat[cat]
                for tier, text in qlist:
                    queries.append((tier, text, targets))

            # Add exact value-lookup queries (pick distinct values across families)
            seen_vals: set[str] = set()
            added_vals = 0
            for rid, _cat, val in sheet_values:
                low = val.lower()
                if low in seen_vals:
                    continue
                seen_vals.add(low)
                # Find every remembered report containing that exact value string so truth is fair.
                holders = {
                    h.report_id for h in memory.search(val, limit=50, mode="lexical")
                } or {rid}
                queries.append(("value", f"show records mentioning {val}", holders))
                added_vals += 1
                if added_vals >= 24:
                    break

            modes = ("lexical", "dense", "hybrid")
            summary: dict[str, dict[str, float | int | str]] = {}
            by_tier_r1: dict[tuple[str, str], list[int]] = defaultdict(list)

            for mode in modes:
                r1_hits = 0
                r3_hits = 0
                rr_sum = 0.0
                ms_list: list[float] = []
                for tier, qtext, targets in queries:
                    t0 = time.perf_counter()
                    ranked = _ranked_reports(memory, qtext, mode)
                    ms_list.append((time.perf_counter() - t0) * 1000.0)
                    hit1 = 1 if (ranked and ranked[0] in targets) else 0
                    hit3 = 1 if any(r in targets for r in ranked[:3]) else 0
                    rr = 0.0
                    for idx, rid in enumerate(ranked, start=1):
                        if rid in targets:
                            rr = 1.0 / idx
                            break
                    r1_hits += hit1
                    r3_hits += hit3
                    rr_sum += rr
                    by_tier_r1[(mode, tier)].append(hit1)

                n = len(queries)
                summary[mode] = {
                    "n": n,
                    "r1": _pct(r1_hits, n),
                    "r3": _pct(r3_hits, n),
                    "mrr": f"{rr_sum / n:.3f}" if n else "—",
                    "median_ms": f"{statistics.median(ms_list):.2f}",
                }

            report_count = len(memory.reports())
        finally:
            memory.close()

    lines = [
        f"# Vera Hybrid RAG retrieval evaluation (`{chosen_embedder.name}`)",
        "",
        f"Corpus: 4 multi-sheet workbooks ({report_count} remembered data sheets across 6 report categories; "
        "Notes and empty sheets filtered out). "
        f"Queries: {len(queries)} cross-sheet routing queries (exact, typos, morphological/paraphrase, value lookup).",
        "",
        "## Overall retrieval metrics",
        "",
        "| Mode | Queries | Recall@1 | Recall@3 | MRR | Median ms |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    labels = {
        "lexical": "Lexical (SQL TF-IDF + Jaro-Winkler)",
        "dense": f"Dense ({chosen_embedder.name})",
        "hybrid": "Hybrid (Lexical + Dense RRF)",
    }
    for mode in ("lexical", "dense", "hybrid"):
        s = summary[mode]
        lines.append(f"| {labels[mode]} | {s['n']} | {s['r1']} | {s['r3']} | {s['mrr']} | {s['median_ms']} |")

    lines += [
        "",
        "## Recall@1 by query type",
        "",
        "| Query type | Asked | Lexical R@1 | Dense R@1 | Hybrid RRF R@1 |",
        "|---|---:|---:|---:|---:|",
    ]
    for tier, title in (
        ("exact", "Exact schema/domain terms"),
        ("typo", "Misspelled queries"),
        ("morphological", "Morphological / inflected paraphrases"),
        ("compound", "Compound / semantic paraphrases"),
        ("value", "Cell-value lookups"),
    ):
        n = len(by_tier_r1[("lexical", tier)])
        if not n:
            continue
        lex_r1 = _pct(sum(by_tier_r1[("lexical", tier)]), n)
        den_r1 = _pct(sum(by_tier_r1[("dense", tier)]), n)
        hyb_r1 = _pct(sum(by_tier_r1[("hybrid", tier)]), n)
        lines.append(f"| {title} | {n} | {lex_r1} | {den_r1} | {hyb_r1} |")

    return "\n".join(lines) + "\n"
