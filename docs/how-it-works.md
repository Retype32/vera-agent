# System Architecture

Vera enforces a strict **trust boundary between natural-language understanding and numeric computation**: the query planner sees column metadata, inferred roles, and sampled values rather than full report rows. It proposes JSON plans, not executable SQL. Checked results are rendered by code; optional conversational prose and investigations pass a weaker check of their figures.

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

## Four Languages, Clear Boundaries

| Stack | Directory | Responsibility |
|---|---|---|
| **Rust** | `core/` | Spreadsheet/CSV layout recovery, typed plan checking & parameterised SQL compilation, JSON-Schema generation, subset-sum solver (`vera-core`). Separate process so the checker cannot be monkey-patched from Python. |
| **Python** | `agent/` | FastAPI HTTP server, CLI, DuckDB store & multi-sheet memory, Hybrid RAG (`HashEmbedder`, `OllamaEmbedder`, RRF), profiling, audits, bounded investigation loop, synthetic data, and benchmark harnesses. |
| **SQL (DuckDB)** | `sql/` | Report-agnostic audit rules (duplicate rows, broken arithmetic relations, extreme outliers, broken pairings). |
| **TypeScript / React** | `ui/` | Local web interface (`Reading`, `Ask`, `Investigate`, `Worth a look`, `Compare`, `Library`) formatting decimal strings without floating-point rounding. |

## CLI Reference

| Command | Purpose |
|---|---|
| `vera read FILE [--sheet S] [--table N] [--json]` | Recover table layout, infer column roles/relations, and self-check printed totals |
| `vera ask FILE "QUESTION" [--planner ...] [--work] [--json]` | Answer one question from a checked plan (`--work` prints plan JSON & compiled DuckDB SQL) |
| `vera chat FILE [--planner ...] [--work]` | Interactive report conversation with thread-aware figure checking |
| `vera investigate FILE "QUESTION" [--max-steps N] [--work] [--json]` | Run a bounded 1–6 step investigation loop and emit an auditable Case File |
| `vera audit FILE [--sheet S] [--json]` | Run built-in DuckDB audit rules (duplicates, relation breaks, outliers, broken pairings) |
| `vera compare BEFORE AFTER [--key C] [--measure C] [--by C] [--json]` | What changed between two versions of a report, row by row, adding up to the change in the total |
| `vera brief FILE [--sheet S] [--json]` | Generate a deterministic manager's brief (headline, A/B/C classes, whole-month trend, exceptions) |
| `vera remember FILE… [--sheet S] [--db PATH]` | Ingest every non-empty sheet into DuckDB memory + lexical & vector indexes |
| `vera memory list\|show\|search\|ask\|export\|forget` | Inspect remembered sheets, search via `--mode hybrid\|lexical\|dense`, or auto-route questions |
| `vera speed [--rows N]` | Benchmark DuckDB memory ingestion and query latency on synthetic CSV / `.xlsx` |
| `vera serve [--host IP] [--port N] [--planner ...]` | Start the FastAPI server and React UI (defaults to `127.0.0.1:8756`, `--planner auto`) |
| `vera synth OUT_DIR [--seed N] [--per-family N]` | Generate reproducible synthetic reports across 6 families and 5 layouts |
| `vera eval [--planner ...] [--arm ...] [--log PATH] [--out PATH]` | Benchmark reading & answering (`plan`, `plan-no-repair`, `direct-sql`, `direct-answer`) |
| `vera eval-compare LOG… [--out PATH]` | Aggregate JSONL eval logs into a side-by-side Markdown comparison table |
| `vera eval-public [--wtq-dir DIR] [--planner ...] [--out PATH]` | Evaluate on the 10-domain 100Q held-out suite or local WikiTableQuestions TSV splits |
| `vera eval-tables --dir DIR [--planner ...] [--arm ...] [--sample N] [--seed N]` | Evaluate on RealHiTBench: real published tables, questions written by others |
| `vera eval-retrieval [--embedder hash\|ollama\|auto] [--seed N] [--log PATH] [--out PATH]` | Compare four sheet-ranking arms on independent relevance labels |
| `vera eval-matrix --model TAG --out-dir PATH` | Matched rules/LLM/repair/direct-SQL/direct-answer ablation |
| `vera metrics [--log PATH]` | Summarize local content-free latency, status and checker counters |

## Privacy & Safety Design

1. **Local-first model integration.** Only one Python module ([`agent/vera/llm/ollama.py`](../agent/vera/llm/ollama.py)) is allowed to open HTTP connections, strictly restricted to loopback (`127.0.0.1` / `localhost` / `::1`) with proxy bypass; an AST static test (`test_one_module_alone_may_open_a_connection`) enforces this across the codebase.
2. **Schema-only LLM visibility in production.** Planners see column names, inferred types/roles, and sample dimension values — never raw report rows. Both `direct-sql` and `direct-answer` comparison arms are strictly isolated inside [`agent/vera/evals/arms.py`](../agent/vera/evals/arms.py) on disposable eval stores and never exposed in CLI/HTTP production paths.
3. **Checked computations and bound evidence.** Query plans are validated against per-report JSON Schemas and `vera-core check` before SQL compilation. Query summaries are rendered from result cells with step ID, result-row index, metric, value and row context. The plan may still misinterpret intent. Conversational prose and investigation conclusions are checked twice: every number must be in the results, and a number of one row may not stand beside another row's name. The second check reads English word order, so it is a strong sieve and not a proof.
4. **No real or sensitive data.** All committed datasets and benchmarks use synthetic generators or public domain-independent tables.

## Security and operations

Vera is a single-user local application, not an authenticated public service. The Ollama client validates a
plain loopback origin, disables proxies/redirects, and requires exact installed model tags for benchmark runs.
The local web API rejects non-loopback hosts and cross-origin browser requests. Raw SQL is used only for the
explicit weak benchmark arm, in a single-table scratch DuckDB connection with external access disabled;
interactive answers continue through the Rust checker. See the [security and operations notes](security-operations.md).

Default interactive telemetry records status, latency, checker rejections and token counts without report
identifiers, questions, cell values, SQL or model responses. Run `vera metrics` to inspect aggregate counts
and latency; `VERA_CONVERSATION_LOG=off` disables logs. Detailed traces are opt-in and may contain sensitive
information.

## Walkthrough, in pictures

The page with made-up reports, on rules alone.

![Vera end-to-end UI walkthrough](assets/vera-demo.gif)

| Stage | What Vera shows |
|---|---|
| **1. Reading & Self-Checks** | Deterministic layout recovery (Excel/CSV, grouped headers, subtotals, European decimals), inferred column roles, arithmetic relations (`diff = counted − declared`), and automated total verification ([screenshot](assets/01-reading.png)). |
| **2. Ask with Verified SQL** | Question → typed JSON query plan → schema-checked & compiled to parameterised `WITH … SELECT` by Rust (`vera-core`) → DuckDB execution → deterministic summary, numeric cell evidence & file-row references when available ([screenshot](assets/02-ask-sql.png)). |
| **3. Bounded Investigation** | 1–6 step iterative investigation producing an auditable **Case File** linking every hypothesis, checked plan, SQL trace, and verified conclusion back to source rows ([screenshot](assets/03-investigate.png)). |
| **4. Library & Hybrid RAG** | Multi-sheet DuckDB workbook ingestion (auto-skipping empty/note tabs), TF-IDF + Jaro-Winkler lexical search fused with vector cosine embeddings via Reciprocal Rank Fusion (`RRF`), and auto-routed cross-library queries ([screenshot](assets/04-memory-rag.png)). |
| **5. Automated SQL Audits** | Built-in DuckDB audit suite surfacing relation breaks, duplicate entries, statistical outliers, and broken pairings with row evidence and subset-sum matching ([screenshot](assets/05-audit.png)). |

<details>
<summary>Expand full screenshot gallery</summary>

1. **Reading & Self-Check:** ![What I read](assets/01-reading.png)
2. **Ask with Checked Plan & Compiled SQL:** ![Ask and compiled SQL](assets/02-ask-sql.png)
3. **Bounded Investigation Case File:** ![Investigate case file](assets/03-investigate.png)
4. **Multi-Sheet DuckDB Library & Hybrid RAG:** ![Library Hybrid RAG](assets/04-memory-rag.png)
5. **Automated SQL Audits:** ![Automated SQL audits](assets/05-audit.png)

</details>
