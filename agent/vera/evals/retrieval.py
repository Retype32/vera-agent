"""Benchmark lexical, dense embedding, and hybrid RRF retrieval across multi-sheet workbooks."""

from __future__ import annotations

import hashlib
import json
import math
import statistics
import tempfile
import time
from collections import defaultdict
from pathlib import Path

from vera import synth
from vera.memory import Memory
from vera.retrieve import Embedder, choose_embedder, report_rrf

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


# Use the same candidate budget as Memory.best_report, not a smaller evaluation-only pool.
MODES = ("lexical", "dense", "hybrid", "report-rrf")
LABELS = {
    "lexical": "Lexical (SQL TF-IDF + Jaro-Winkler)",
    "dense": "Dense",
    "hybrid": "Hybrid (Lexical + Dense RRF)",
    "report-rrf": "Report-level RRF (experimental)",
}


def _ranked_reports(memory: Memory, query: str, mode: str) -> list[str]:
    if mode == "report-rrf":
        return [rid for rid, _ in report_rrf(
            memory.search(query, limit=200, mode="lexical"),
            memory.search(query, limit=200, mode="dense"),
        )]
    _, ranked = memory.best_report(query, mode=mode)
    return [rid for rid, _ in ranked]


def _gold_queries(
    sheets: dict[str, synth.Written],
) -> list[tuple[str, str, set[str]]]:
    """Labels come exclusively from the generator, never from categories or search results."""
    by_family: dict[str, set[str]] = defaultdict(set)
    holders: dict[str, set[str]] = defaultdict(set)
    hints: dict[str, str] = {}
    for key, written in sheets.items():
        by_family[written.truth.family].add(key)
        text_cols = [c.header for c in written.truth.columns if c.type == "text"]
        for row in written.rows:
            for column in text_cols:
                value = str(row[column]).strip()
                holders[value.casefold()].add(key)
        if text_cols and written.rows:
            value = str(written.rows[0][text_cols[0]]).strip()
            if len(value) >= 4:
                hints.setdefault(value.casefold(), value)

    queries = [
        (tier, question, by_family[family])
        for family, qlist in _SCHEMA_QUERIES.items()
        for tier, question in qlist
    ]
    for low, value in list(hints.items())[:24]:
        queries.append(("value", f"show records mentioning {value}", holders[low]))
    return queries


def _metrics(ranked: list[str], targets: set[str]) -> tuple[int, int, float, float]:
    """Hit@k is any match; Recall@3 measures the fraction of all relevant reports found."""
    hit1 = int(bool(ranked and ranked[0] in targets))
    hit3 = int(bool(set(ranked[:3]) & targets))
    recall3 = len(set(ranked[:3]) & targets) / len(targets)
    rr = next((1.0 / i for i, rid in enumerate(ranked, 1) if rid in targets), 0.0)
    return hit1, hit3, recall3, rr


def run_retrieval_eval(
    embedder: Embedder | None = None,
    *,
    embedder_mode: str = "hash",
    seed: int = 7,
    log: Path | None = None,
) -> str:
    """Compare report ranking methods on independently labelled synthetic workbook sheets."""
    chosen = embedder or choose_embedder(embedder_mode)
    if chosen is None:
        raise ValueError("Retrieval evaluation requires an active embedder.")
    model_info = getattr(chosen, "model_info", None)
    info = model_info() if model_info is not None else None
    if model_info is not None and info is None:
        raise ValueError(f"Embedding model {chosen.name} is not available locally.")
    digest = info.get("digest") if info else None

    records: list[dict] = []
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        memory = Memory(base / "retrieval_eval.duckdb", embedder=chosen)
        try:
            sheets: dict[str, synth.Written] = {}
            report_keys: dict[str, str] = {}
            for wb_idx in range(4):
                truths = [synth.make(family, seed * 100 + wb_idx * 10 + j)
                          for j, family in enumerate(synth.FAMILIES)]
                wb_path, written = synth.write_workbook(truths, base, f"pack_{wb_idx}")
                sheets.update({f"{wb_path.stem}/{name}": w for name, w in written.items()})
                for item in memory.remember(wb_path):
                    if item.status == "new" and item.id and item.sheet in written:
                        report_keys[item.id] = f"{wb_path.stem}/{item.sheet}"

            # Fail loudly if ingestion changes the corpus instead of rewarding missing reports.
            if set(report_keys.values()) != set(sheets) or len(memory.reports()) != len(sheets):
                raise ValueError(f"Expected {len(sheets)} data sheets; remembered {len(memory.reports())}.")
            queries = _gold_queries(sheets)
            fingerprint = hashlib.sha256(json.dumps(
                [(tier, q, sorted(targets)) for tier, q, targets in queries],
                ensure_ascii=False, separators=(",", ":"),
            ).encode()).hexdigest()

            for mode in MODES:
                for tier, question, targets in queries:
                    t0 = time.perf_counter()
                    ranked = [report_keys[rid] for rid in _ranked_reports(memory, question, mode)]
                    ms = (time.perf_counter() - t0) * 1000
                    h1, h3, r3, rr = _metrics(ranked, targets)
                    records.append({
                        "version": "retrieval-v2", "seed": seed, "fingerprint": fingerprint,
                        "embedder": chosen.name, "model_digest": digest, "mode": mode,
                        "tier": tier, "question": question,
                        "gold": sorted(targets), "ranked": ranked, "hit1": h1, "hit3": h3,
                        "recall3": r3, "rr": rr, "ms": ms,
                    })
        finally:
            memory.close()

    if log is not None:
        log.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")

    def pct(rows: list[dict], key: str) -> str:
        return f"{100 * statistics.mean(r[key] for r in rows):.1f}%"

    lines = [
        f"# Vera retrieval evaluation (retrieval-v2, `{chosen.name}`)", "",
        f"Seed: {seed}. Corpus: {len(sheets)} synthetic data sheets in 4 workbooks. "
        f"Queries: {len(queries)}. Gold labels: generator family and exact text-cell membership.",
        f"Query/label SHA-256: `{fingerprint}`.", "",
        "Hit@k = at least one relevant sheet in the top k; Recall@3 = fraction of relevant sheets found.",
        "The report-level RRF arm is experimental; it does not change automatic routing.", "",
        "## Overall retrieval metrics", "",
        "| Mode | Queries | Hit@1 | Hit@3 | Recall@3 | MRR | Median ms | P95 ms |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    if digest:
        lines[2:2] = [f"Embedding model digest: `{digest}`.", ""]
    for mode in MODES:
        rows = [r for r in records if r["mode"] == mode]
        latencies = sorted(r["ms"] for r in rows)
        label = f"Dense (`{chosen.name}`)" if mode == "dense" else LABELS[mode]
        lines.append(
            f"| {label} | {len(rows)} | {pct(rows, 'hit1')} | {pct(rows, 'hit3')} | "
            f"{pct(rows, 'recall3')} | {statistics.mean(r['rr'] for r in rows):.3f} | "
            f"{statistics.median(latencies):.2f} | {latencies[math.ceil(0.95 * len(rows)) - 1]:.2f} |"
        )

    lines += ["", "## Hit@1 by query type", "",
              "| Query type | Asked | Lexical | Dense | Hybrid | Report RRF |",
              "|---|---:|---:|---:|---:|---:|"]
    for tier in ("exact", "typo", "morphological", "compound", "value"):
        cells = [[r for r in records if r["mode"] == mode and r["tier"] == tier] for mode in MODES]
        if cells[0]:
            lines.append(f"| {tier} | {len(cells[0])} | " + " | ".join(pct(c, "hit1") for c in cells) + " |")
    return "\n".join(lines) + "\n"
