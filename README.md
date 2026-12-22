# Vera

**Local-first, schema-verified tabular AI agent for arbitrary spreadsheets and reports.**  
Vera translates natural-language questions into checked query plans and parameterised DuckDB SQL. **Quantitative query answers are rendered directly from the computed result cells**, with row-bound evidence and SQL traces. Model-generated SQL is not used in the production query path.

**Latest reproduced evaluation:** 556/600 correct outcomes (92.7%) on synthetic questions and 80/100 (80.0%) on the bundled held-out suite using the stricter `strict-v2` scorer. No wrong answers were observed in either baseline run; 64 answerable questions were declined. [Evaluation methodology and limitations](docs/evaluation-methodology.md).

[![CI checks](https://github.com/Retype32/vera-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/Retype32/vera-agent/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
![Rust](https://img.shields.io/badge/Rust-Core_Engine-000000?logo=rust)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![DuckDB](https://img.shields.io/badge/DuckDB-In--Process_SQL-FFF000?logo=duckdb&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-React_UI-3178C6?logo=typescript&logoColor=white)
![Ollama](https://img.shields.io/badge/Local_LLM-Ollama_Loopback-1f5f4a)

---

## Live End-to-End Walkthrough

![Vera end-to-end UI walkthrough](docs/assets/vera-demo.gif)

| Stage | What Vera shows |
|---|---|
| **1. Reading & Self-Checks** | Deterministic layout recovery (Excel/CSV, grouped headers, subtotals, European decimals), inferred column roles, arithmetic relations (`diff = counted − declared`), and automated total verification ([screenshot](docs/assets/01-reading.png)). |
| **2. Ask with Verified SQL** | Question → typed JSON query plan → schema-checked & compiled to parameterised `WITH … SELECT` by Rust (`vera-core`) → DuckDB execution → deterministic summary, numeric cell evidence & file-row references when available ([screenshot](docs/assets/02-ask-sql.png)). |
| **3. Bounded Investigation** | 1–6 step iterative investigation producing an auditable **Case File** linking every hypothesis, checked plan, SQL trace, and verified conclusion back to source rows ([screenshot](docs/assets/03-investigate.png)). |
| **4. Library & Hybrid RAG** | Multi-sheet DuckDB workbook ingestion (auto-skipping empty/note tabs), TF-IDF + Jaro-Winkler lexical search fused with vector cosine embeddings via Reciprocal Rank Fusion (`RRF`), and auto-routed cross-library queries ([screenshot](docs/assets/04-memory-rag.png)). |
| **5. Automated SQL Audits** | Built-in DuckDB audit suite surfacing relation breaks, duplicate entries, statistical outliers, and broken pairings with row evidence and subset-sum matching ([screenshot](docs/assets/05-audit.png)). |

<details>
<summary>Expand full screenshot gallery</summary>

1. **Reading & Self-Check:** ![What I read](docs/assets/01-reading.png)
2. **Ask with Checked Plan & Compiled SQL:** ![Ask and compiled SQL](docs/assets/02-ask-sql.png)
3. **Bounded Investigation Case File:** ![Investigate case file](docs/assets/03-investigate.png)
4. **Multi-Sheet DuckDB Library & Hybrid RAG:** ![Library Hybrid RAG](docs/assets/04-memory-rag.png)
5. **Automated SQL Audits:** ![Automated SQL audits](docs/assets/05-audit.png)

</details>

---

## System Architecture

Vera enforces a strict **trust boundary between natural-language understanding and numeric computation**: the query planner sees column metadata, inferred roles, and sampled values rather than full report rows. It proposes JSON plans, not executable SQL. Checked results are rendered by code; optional conversational prose and investigations still use a weaker numeric-membership check.

```
report file (.xlsx/.xls/.csv)
   │
   ├─► 1. READ (Rust: vera-core)         Recover header, columns, types, subtotals, footers, metadata
   ├─► 2. PROFILE & CHECK (Python)       Infer roles (measure/group/id/date) & relations (a = b − c);
   │                                     verify rows against printed totals & relations
   └─► 3. MEMORY & HYBRID RAG (DuckDB)   Persist multi-sheet workbooks, briefs, SQL TF-IDF terms, and
                                         mem_embeddings (HashEmbedder offline default / Ollama loopback)
                                         ranked with Reciprocal Rank Fusion (RRF)

question ─┬─► Single turn: 4. PLAN       Rule-based BaselinePlanner (runs first) and/or Ollama LLMPlanner
          │                (Python)      with calendar-anchored schema cards & JSON-Schema enforcement
          │
          └─► Multi-step:  INVESTIGATE   Bounded 1–6 step hypothesis loop -> auditable CaseFile
                           │
                           ▼
                    5. VERIFY & COMPILE  vera-core checks columns, types, listed values, limits;
                       (Rust)            repairs errors with checker feedback; emits parameterised SQL
                           │
                           ▼
                    6. RUN (DuckDB)      In-process parameterised query execution (decimals stay text)
                           │
                           ▼
                    7. RENDER & TRACE    Deterministic quantitative answer with bound numeric cell evidence
                       (Python + React)  plan JSON, compiled SQL, and source rows when available
```

### Four Languages, Clear Boundaries

| Stack | Directory | Responsibility |
|---|---|---|
| **Rust** | `core/` | Spreadsheet/CSV layout recovery, typed plan checking & parameterised SQL compilation, JSON-Schema generation, subset-sum solver (`vera-core`). Separate process so the checker cannot be monkey-patched from Python. |
| **Python** | `agent/` | FastAPI HTTP server, CLI, DuckDB store & multi-sheet memory, Hybrid RAG (`HashEmbedder`, `OllamaEmbedder`, RRF), profiling, audits, bounded investigation loop, synthetic data, and benchmark harnesses. |
| **SQL (DuckDB)** | `sql/` | Report-agnostic audit rules (duplicate rows, broken arithmetic relations, extreme outliers, broken pairings). |
| **TypeScript / React** | `ui/` | Local web interface (`Reading`, `Ask`, `Investigate`, `Worth a look`, `Library (Memory)`) formatting decimal strings without floating-point rounding. |

---

## Empirical Benchmarks

The baseline was reproduced under `strict-v2` on 21 December 2026. Historical LLM and retrieval results remain useful context, but LLM results were measured with the legacy scorer and must be rerun before a controlled comparison with the current baseline. See [evaluation methodology](docs/evaluation-methodology.md).

### 1. Synthetic Benchmark — 120 Reports / 600 Questions (`seed = 7`, `expenses` held out)

`vera eval` generates 120 synthetic reports (6 distinct business families × 4 datasets × 5 layouts including grouped headers, preambles, multi-section sheets, and European decimals) and 600 questions spanning direct, reworded, and unanswerable tiers.

* **Deterministic Layout Reading:** **120 / 120 (100.0%)** files read accurately in every cell with 100.0% own-check pass rate across all 5 layouts ([`docs/eval-baseline-strict-v2.md`](docs/eval-baseline-strict-v2.md)). Measured apart: 24 / 24 files with a two-row header read right, and 48 / 48 sheets holding two tables refused instead of mixed.
* **Answering Results** (`baseline`: strict-v2; historical local 1.7B–4B Ollama models: legacy scorer, measured on Windows 11, RTX 4060 Laptop GPU 8 GB VRAM, 16 GB RAM, `num_ctx=8192`, `q8_0` KV cache):

| Planner / Model | Loaded VRAM | Right | Wrong | Declined | Unanswerable Right | Held-out `expenses` | Checker Repaired | Median Latency | Report |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| **`baseline` (rules only)** | `0 GB` | **92.7%** | **0.0%** | 7.3% | 100.0% | 92.0% | 0 | **0.01 s** | [eval-baseline-strict-v2.md](docs/eval-baseline-strict-v2.md) |
| **`llm:qwen3.5:4b`** | `3.2 GB` | **82.8%** | 6.2% | 11.0% | 100.0% | **90.0%** | 277 | 4.32 s | [eval-llm-qwen3.5-4b.md](docs/eval-llm-qwen3.5-4b.md) |
| `llm:qwen3:4b` | `3.3 GB` | 73.8% | 16.8% | 9.3% | 84.7% | 67.0% | 66 | 2.75 s | [eval-llm-qwen3-4b.md](docs/eval-llm-qwen3-4b.md) |
| `llm:qwen3:1.7b` | `1.8 GB` | 24.3% | 35.7% | 40.0% | 80.6% | 23.0% | 204 | 4.09 s | [eval-llm-qwen3-1.7b.md](docs/eval-llm-qwen3-1.7b.md) |
| `llm:qwen3.5:2b` | `2.4 GB` | 16.0% | 10.0% | 74.0% | 100.0% | 17.0% | 7 | 5.27 s | [eval-llm-qwen3.5-2b.md](docs/eval-llm-qwen3.5-2b.md) |

> **Historical rationale for `--planner auto`:** In zero-shot `qwen3.5:4b`, Rust checker feedback rescued **277 plans** (`80.7%` right on reworded questions vs `77.1%` for rules), while remaining `wrong_plan` errors (`6.2%`) were mostly relative date bounds and group-max paraphrases. `--planner auto` runs deterministic rules first and falls back to the calendar-anchored few-shot `LLMPlanner` when rules decline. Controlled ablation harnesses (`--arm plan | plan-no-repair | direct-sql | direct-answer` + `vera eval-compare`) are built into `agent/vera/evals/` — exact GPU reproduction commands are in [`docs/run-the-model.md`](docs/run-the-model.md). The combined `auto` planner has not yet been benchmarked under strict-v2.

### 2. Independent Public Held-Out Evaluation (`10 domains / 100 questions`)

To avoid evaluating only on generator-matched schemas, [`vera eval-public`](docs/eval-public-strict-v2.md) runs against 10 unseen non-financial domains (Olympic medals, city populations, energy generation, SaaS metrics, clinical sites, airline on-time rates, library circulation, e-commerce returns, university enrollment, renewable projects) and supports external **WikiTableQuestions** TSV splits via `--wtq-dir`.

| Planner | Tables Read Cleanly | Right (All) | Direct (60 Q) | Reworded (30 Q) | Unanswerable (10 Q) | Wrong | Declined | Median Latency | Report |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| **`baseline` (rules)** | **10 / 10 (100.0%)** | **80.0%** | 91.7% | 50.0% | 100.0% | **0.0%** | 20.0% | < 0.01 s | [eval-public-strict-v2.md](docs/eval-public-strict-v2.md) |

### 3. Cross-sheet retrieval: independent relevance labels

`vera eval-retrieval` evaluates 24 synthetic data sheets in four workbooks using generator family and exact
cell-value membership as gold labels, not the predicted category or lexical search output. Results below use
the same top-200 descriptor candidate budget as the automatic router. Hit@k means any relevant sheet;
Recall@3 is the fraction of all relevant sheets returned.

| Retrieval mode | Hit@1 (seed 7 / 19) | Hit@3 (seed 7 / 19) | Recall@3 (seed 7 / 19) |
|---|---:|---:|---:|
| Lexical (TF-IDF + Jaro-Winkler) | 95.2% / 95.1% | 95.2% / 95.1% | 74.2% / 73.8% |
| Dense (offline `hash:512`) | 88.7% / 86.9% | 88.7% / 86.9% | 68.5% / 67.2% |
| Hybrid descriptor RRF (current router) | 93.5% / 93.4% | 95.2% / 95.1% | 73.8% / 73.4% |
| Experimental report-level RRF | 95.2% / 95.1% | 96.8% / 96.7% | 72.4% / 72.1% |

See the complete [seed 7 (62 queries)](docs/eval-retrieval-v2.md) and
[seed 19 (61 queries)](docs/eval-retrieval-v2-seed19.md) reports. Report-level fusion raises compound-paraphrase
Hit@1 from 75.0% to 83.3% on both seeds, but loses some multi-report recall and latency versus lexical-only.
It is an experimental ablation, not a production default; the benchmark scores ranking rather than the
router's clarification policy. The hash encoder is not a trained neural embedding model.
The [original retrieval report](docs/eval-retrieval.md) is historical: v1 used retrieval-derived labels and
called hit rate recall, so the numbers are not directly comparable.

Run real local neural embeddings with `vera eval-retrieval --embedder ollama` after installing the configured
embedding model. Fresh neural/LLM ablations remain to be measured with real model weights.
Use `vera eval-matrix --model qwen3.5:4b --suite held-out --out-dir work/eval/matrix` to run six matched
comparison arms; the CLI refuses absent model tags and records model digests/settings in the JSONL logs.

### 4. Single-File DuckDB Memory Throughput

Measured with `vera speed --rows 100000` (see [`docs/memory.md`](docs/memory.md#speed)):

- Remember 100,000-row CSV (6.6 MB): **3.3 s** (stored DuckDB file: **2.5 MB**, peak RAM: **236 MB**).
- Re-ingest unchanged file (SHA-256 skip): **12 ms** | Stored manager's brief: **1.2 ms** | Filtered 100-row slice: **6 ms** | Two-word search: **9 ms** | Checked question query: **7 ms**.

---

## Security and operations

Vera is a single-user local application, not an authenticated public service. The Ollama client validates a
plain loopback origin, disables proxies/redirects, and requires exact installed model tags for benchmark runs.
The local web API rejects non-loopback hosts and cross-origin browser requests. Raw SQL is used only for the
explicit weak benchmark arm, in a single-table scratch DuckDB connection with external access disabled;
interactive answers continue through the Rust checker. See the [security and operations notes](docs/security-operations.md).

Default interactive telemetry records status, latency, checker rejections and token counts without report
identifiers, questions, cell values, SQL or model responses. Run `vera metrics` to inspect aggregate counts
and latency; `VERA_CONVERSATION_LOG=off` disables logs. Detailed traces are opt-in and may contain sensitive
information.

## Try Vera

- [Portable Windows preview (x64)](https://github.com/Retype32/vera-agent/releases/tag/v0.2.0-preview.1):
  extract the ZIP, double-click `run_vera.bat`, and choose **Start interactive demo**. The baseline uses
  the bundled engine and runtime; no developer toolchain or AI model is required. See the [Windows guide](docs/windows-preview.md).
- [Standalone browser demo](https://github.com/Retype32/vera-agent/releases/download/v0.2.0-preview.1/vera-demo.html):
  download and open the HTML file to explore actual recorded baseline results, checked SQL and audit
  evidence on synthetic retail data. This offline replay is not a live query engine.
- In the live app, try the total sales, net-by-store, ranking, unsupported-profit and duplicate-detection
  walkthrough. Every query is run by the real local engine; all sample data is synthetic.

## Quick Start

### Option A — Docker (Zero Local Toolchain Setup)

Runs Vera's web UI and CLI inside a multi-stage container bound exclusively to loopback (`127.0.0.1:8756`) with `VERA_PLANNER=auto` (automatically falling back to `baseline` rules-only mode when no Ollama daemon is reachable) and `VERA_EMBEDDER=hash`, persisting `./work` to `/app/work`:

```bash
docker compose up --build
```

Then open **http://127.0.0.1:8756**. To pair with a local Ollama daemon, either run Option B natively on loopback (`127.0.0.1:11434`) or uncomment `network_mode: host` in [`docker-compose.yml`](docker-compose.yml).

### Option B — Local Build (Linux, macOS, WSL)

Requires Rust, Python 3.11+, and Node.js 20+:

```bash
cd core  && cargo build --release && cd ..
cd agent && python3 -m venv .venv && .venv/bin/pip install -e ".[dev]" && cd ..
cd ui    && npm install && npm run build && cd ..

# Generate synthetic demo reports and launch Vera
agent/.venv/bin/vera synth work/samples
agent/.venv/bin/vera read work/samples/deposits_0_grouped.xls
agent/.venv/bin/vera ask work/samples/deposits_0_grouped.xls "Total counted by rule" --work
agent/.venv/bin/vera serve --planner baseline    # or --planner auto when Ollama is running
```

On Windows, source checkouts can use `setup.bat` and `run_vera.bat`. The portable preview skips setup entirely.
CI tests the extracted bundle on a Windows runner; manual testing on a user's physical Windows desktop is still pending.

For full Ollama 8 GB / GPU configuration and local-model benchmark commands, see [`docs/run-the-model.md`](docs/run-the-model.md).

---

## CLI Reference

| Command | Purpose |
|---|---|
| `vera read FILE [--sheet S] [--json]` | Recover table layout, infer column roles/relations, and self-check printed totals |
| `vera ask FILE "QUESTION" [--planner ...] [--work] [--json]` | Answer one question from a checked plan (`--work` prints plan JSON & compiled DuckDB SQL) |
| `vera chat FILE [--planner ...] [--work]` | Interactive report conversation with thread-aware figure checking |
| `vera investigate FILE "QUESTION" [--max-steps N] [--work] [--json]` | Run a bounded 1–6 step investigation loop and emit an auditable Case File |
| `vera audit FILE [--sheet S] [--json]` | Run built-in DuckDB audit rules (duplicates, relation breaks, outliers, broken pairings) |
| `vera brief FILE [--sheet S] [--json]` | Generate a deterministic manager's brief (headline, A/B/C classes, whole-month trend, exceptions) |
| `vera remember FILE… [--sheet S] [--db PATH]` | Ingest every non-empty sheet into DuckDB memory + lexical & vector indexes |
| `vera memory list\|show\|search\|ask\|export\|forget` | Inspect remembered sheets, search via `--mode hybrid\|lexical\|dense`, or auto-route questions |
| `vera speed [--rows N]` | Benchmark DuckDB memory ingestion and query latency on synthetic CSV / `.xlsx` |
| `vera serve [--host IP] [--port N] [--planner ...]` | Start the FastAPI server and React UI (defaults to `127.0.0.1:8756`, `--planner auto`) |
| `vera synth OUT_DIR [--seed N] [--per-family N]` | Generate reproducible synthetic reports across 6 families and 5 layouts |
| `vera eval [--planner ...] [--arm ...] [--log PATH] [--out PATH]` | Benchmark reading & answering (`plan`, `plan-no-repair`, `direct-sql`, `direct-answer`) |
| `vera eval-compare LOG… [--out PATH]` | Aggregate JSONL eval logs into a side-by-side Markdown comparison table |
| `vera eval-public [--wtq-dir DIR] [--planner ...] [--out PATH]` | Evaluate on the 10-domain 100Q held-out suite or local WikiTableQuestions TSV splits |
| `vera eval-retrieval [--embedder hash\|ollama\|auto] [--seed N] [--log PATH] [--out PATH]` | Compare four sheet-ranking arms on independent relevance labels |
| `vera eval-matrix --model TAG --out-dir PATH` | Matched rules/LLM/repair/direct-SQL/direct-answer ablation |
| `vera metrics [--log PATH]` | Summarize local content-free latency, status and checker counters |

---

## Privacy & Safety Design

1. **Local-first model integration.** Only one Python module ([`agent/vera/llm/ollama.py`](agent/vera/llm/ollama.py)) is allowed to open HTTP connections, strictly restricted to loopback (`127.0.0.1` / `localhost` / `::1`) with proxy bypass; an AST static test (`test_one_module_alone_may_open_a_connection`) enforces this across the codebase.
2. **Schema-only LLM visibility in production.** Planners see column names, inferred types/roles, and sample dimension values — never raw report rows. Both `direct-sql` and `direct-answer` comparison arms are strictly isolated inside [`agent/vera/evals/arms.py`](agent/vera/evals/arms.py) on disposable eval stores and never exposed in CLI/HTTP production paths.
3. **Checked computations and bound evidence.** Query plans are validated against per-report JSON Schemas and `vera-core check` before SQL compilation. Query summaries are rendered from result cells with step ID, result-row index, metric, value and row context. The plan may still misinterpret intent. Conversational prose and investigation conclusions use `answer.check_figures`, which checks number membership, not full factual associations; these are not guaranteed hallucination-free.
4. **No real or sensitive data.** All committed datasets and benchmarks use synthetic generators or public domain-independent tables.

---

## Verification & Checks

```bash
cd core  && cargo build --release && cargo test && cargo clippy --all-targets -- -D warnings
cd agent && .venv/bin/ruff check . && .venv/bin/pytest -q
cd ui    && npm run typecheck && npm test && npm run build
```

---

## Open Roadmap

* **GPU local-model ablations & neural embeddings (strict-v2):** Run the upgraded prompt, `--arm plan-no-repair | direct-sql | direct-answer`, `vera eval-public --planner llm`, and `vera eval-retrieval --embedder ollama` (`nomic-embed-text`) via [`docs/run-the-model.md`](docs/run-the-model.md).
* **CPU-only 8 GB profiling:** Record end-to-end latency and peak memory footprints on CPU-only hardware.
* **Complex document layouts:** Several tables on one sheet (refused today, with the reason), headers of three or more rows, headerless exports, and PDF tables.
* **Interactive Windows desktop validation:** Verify `setup.bat`, `run_vera.bat`, and the CI Windows bundle on native Windows hardware.

## License

Released under the [MIT License](LICENSE).
