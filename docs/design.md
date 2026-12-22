# Vera: design and thesis plan

## The problem

Tools that answer questions about business reports are written for one report: a parser
knows which row the header is on and which column holds the amount. Change the export
and the tool breaks. Language models can read anything, but when they are asked for
figures directly they make some up, and on private data they cannot be sent to a hosted
service at all.

Vera's position: let the model do the one thing only it can do — understand a question —
and let nothing it writes become a figure, an SQL statement or a fact without being
checked by code first.

## Where it is going

Vera is the MVP of a future RAG system. The access that system needs (company document
stores and systems) is not granted yet. The MVP is built so that retrieval is added
behind seams that already exist: a report library, a retriever interface with a keyword
implementation, and citations on every answer. Retrieval decides which reports and
passages to use; checked plans compute the figures, in the MVP and in the RAG alike.

## Research questions

1. **Reading.** How reliably can the layout of an unseen tabular report be recovered with
   no model at all, and how much of the remaining error does self-checking against the
   report's own totals and internal arithmetic catch before a wrong answer is given?
2. **Planning.** When a small local model (CPU only, about 4B parameters) writes a plan in
   a constrained, typed language instead of an answer or free SQL, how do coverage, the
   wrong-answer rate and the declined rate compare with (a) a rule-based planner,
   (b) the same model writing SQL, (c) the same model answering directly from the table?
3. **Repair.** How many wrong or invalid plans does checker feedback recover, and at what
   cost in time?
4. **Cost.** What does each stage cost in seconds on a 16 GB machine without a GPU?

The claim to test is that verification moves errors from "wrong" to "declined", and that
this matters more for audit work than raw coverage does.

## What exists (v0.3)

| Stage | Where | State |
|---|---|---|
| Read any layout | `core/src/layout.rs`, `grid.rs`, `values.rs` | built, 120/120 on made-up layouts; 10/10 on held-out domains |
| Roles and relations | `agent/vera/profile.py` | built; finds `a = b − c`, `a = b + c`, sums of runs, equal columns |
| Self-check | `profile.check_totals`, relations | built |
| Remember confirmed readings | `profile.remember / recall` | built; matches by columns, tolerates a missing column |
| Plan language, checker, compiler | `core/src/plan.rs` | built; per-report JSON Schema + parameterised DuckDB SQL |
| Rule-based planner | `agent/vera/planner/baseline.py` | built; declines what it does not understand (`0.0%` wrong) |
| Local-model planner | `agent/vera/planner/llm.py`, `llm/ollama.py` | built; calendar-anchored prompt, 5 few-shot examples, 4 Qwen models benchmarked (`qwen3.5:4b` leads) |
| Agent loop with repair | `agent/vera/agent.py` | built; configurable `max_repairs` |
| Bounded investigations | `agent/vera/investigate.py` | built; 1–6 verified steps → auditable `CaseFile`, CLI + HTTP + UI |
| Audit rules | `sql/rules/`, `agent/vera/audit.py` | built: identical rows, repeated entries, relation breaks, outliers, broken pairings |
| Rows that add up to a figure | `core/src/solve.rs` | built |
| Web page | `ui/` | built: Reading, Ask, Investigate, Audit, and Library (Hybrid RAG) tabs |
| Every sheet of a workbook | `core/src/grid.rs` (`sheets`), `agent/vera/memory.py` | built; sheets with no table are passed over |
| Categories | `agent/vera/categorize.py` | built; six of six made-up kinds placed right |
| Manager's brief | `agent/vera/insights.py` | built: headline, breakdowns with A/B/C classes, trend, exceptions, checks, attention |
| Memory & Hybrid RAG retrieval | `agent/vera/memory.py`, `retrieve.py` | built: single DuckDB file, SQL TF-IDF + Jaro-Winkler, `mem_embeddings` (`HashEmbedder` / `OllamaEmbedder`), RRF fusion; see [memory.md](memory.md) |
| Docker quickstart | `Dockerfile`, `.dockerignore`, `docker-compose.yml` | built: multi-stage image + loopback-bound Compose (`127.0.0.1:8756`) |
| Made-up data, ablations & evals | `agent/vera/synth`, `agent/vera/evals/` | built: synthetic 600Q, ablation arms (`eval-compare`), 100Q held-out + WTQ (`eval-public`), retrieval R@k (`eval-retrieval`) |

## The plan language

A plan is JSON: a list of steps. A step filters, then either groups and measures or
selects columns, may compute a column from two others, sorts and limits. A step reads
the report or an earlier step. There is no join, no subquery, no function call and no
way to name a table.

```json
{"steps": [
  {"id": "per_store", "group_by": ["store"],
   "measures": [{"fn": "count", "as": "deposits"},
                {"fn": "count", "filter": [{"col": "diff", "op": "ne", "value": 0}], "as": "off"}],
   "compute": [{"as": "rate", "op": "div", "left": "off", "right": "deposits"}]},
  {"id": "worst", "from": "per_store", "order_by": [{"by": "rate", "dir": "desc"}], "limit": 3}
]}
```

The checker (`vera-core check`) refuses a plan that names a missing column, compares a
date with text, adds up a text column, names a value a listed column does not hold, or
asks for more rows than the limit. It also refuses plans that would run but cannot mean
what was asked: dividing or subtracting a figure by itself, and conditions no row can meet. Its messages are written to be handed back to the
model. The compiler emits one `WITH … SELECT` whose values are all parameters.

The JSON Schema for plans is generated per report with that report's column names as
the only allowed names (`vera-core plan-schema`), so a decoder that enforces the schema
cannot emit a plan about a column that is not there.

## Decisions

* **Rules read the layout; the model does not.** Layout recovery is deterministic so that
  it can be tested cell by cell and so that the same file always reads the same way. The
  model's place in reading is later and optional: proposing labels and other words for
  columns, which a person confirms.
* **Evidence over names.** A column is an amount because the report totals it or because
  it takes part in arithmetic with other columns, not because of what it is called. Names
  are only used to orient a relation (`a = b + c` is read as `c = a − b` when `c` is named
  like a difference) and to recognise identifiers.
* **A relation that holds on nearly every row is a finding, not a failure.** It still
  describes the column; the rows where it fails go to the audit.
* **The baseline declines rather than guesses.** Any word it cannot place ends the attempt.
  Its numbers are the floor a model must beat, and a floor made of guesses would flatter
  the model.
* **The core is a separate program.** Python calls it as a process with JSON in and out.
  One process per call costs a few milliseconds and keeps the boundary plain: the checker
  cannot be monkey-patched from the side that talks to the model.
* **Decimals travel as text.** Amounts go from DuckDB to the page as decimal strings and
  are formatted without passing through a float.

* **One memory file, no server, no extension.** Reports, catalogue and word index live in
  one DuckDB file. DuckDB's full-text extension would need a download on a machine that may
  be offline, so the index is a plain table of terms scored in SQL (rarer words count for
  more, near spellings by Jaro-Winkler). Embeddings wait until a measurement shows words
  are not enough.
* **Work once, read many times.** Layout, profile, categories and brief are worked out when
  a file is remembered and stored; asking again costs milliseconds. A file is known by its
  bytes, so the same file is never read twice.
* **A manager's question is answered from fixed facts, not a plan.** "How are we doing?"
  names no figure; the planner would rightly decline it. The brief answers it with fixed
  queries worded by code. The intent patterns are narrow, and a test holds that no
  question in the evaluation set is taken for a managerial one, so the planner's
  right / wrong / declined counts are unchanged (eval rerun, same table).
* **Categories are labels, not evidence.** Column names decide a category where the data
  cannot (a person or a place); every category carries its reasons and none enters a
  figure. Prices and rates are never added up in a brief.
* **Part months are not compared.** A month the data starts late in or stops early in
  looks like a fall; it is shown and left out of every comparison.
* **Modifiers and extra columns are either placed or declined.** Negation, time and
  comparison words stay out of the baseline's stop-word list and are claimed only by the
  rules that handle them (value exclusions such as "not" or "excluding", date-part
  groupings such as "per month", and numeric bounds), while coordinated groups and
  measures become multi-column plans and any column mention left without a place ends the
  attempt. A ranked step that stops at `limit` checks for ties at the cutoff figure and
  notes how many other rows or groups share it.
* **Explicit context limit and locked train/test split.** Ollama requests set
  `num_ctx = 8192` (configurable via `VERA_NUM_CTX`), `num_predict = 1024`
  (`VERA_NUM_PREDICT`), `keep_alive = "10m"`, and optional `VERA_NUM_THREAD`, preventing
  silent prompt truncation and runaway JSON-schema repetition loops (the first `qwen3:1.7b`
  run generated >12,000 tokens until timing out at 300 s before `num_predict` was capped)
  while staying within an 8 GB RAM budget; token counts and timings are captured per call.
  Evaluation locks seed 7 as the permanent test set, reserves seeds 100–599 for
  training/example generation, holds out the `expenses` family to measure schema
  generalisation, and logs per-question JSONL with finer grades (`right`, `wrong_plan`,
  `declined_answerable`, `invalid`).
* **Default local model (`qwen3.5:4b`) as fallback behind rules.** Measured on locked seed 7
  (600 questions, RTX 4060 Laptop GPU, 8k ctx, `q8_0` KV cache):

  | planner / model | loaded size | right | wrong | declined | unanswerable right | held-out `expenses` | repaired | median s/q |
  |---|---:|---:|---:|---:|---:|---:|---:|---:|
  | `baseline` (rules) | 0 GB | 92.7% | 0.0% | 7.3% | 100.0% | 92.0% | 0 | 0.01 s |
  | `qwen3.5:4b` | 3.2 GB | 82.8% | 6.2% | 11.0% | 100.0% | 90.0% | 277 | 4.32 s |
  | `qwen3:4b` | 3.3 GB | 73.8% | 16.8% | 9.3% | 84.7% | 67.0% | 66 | 2.75 s |
  | `qwen3:1.7b` | 1.8 GB | 24.3% | 35.7% | 40.0% | 80.6% | 23.0% | 204 | 4.09 s |
  | `qwen3.5:2b` | 2.4 GB | 16.0% | 10.0% | 74.0% | 100.0% | 17.0% | 7 | 5.27 s |

  `qwen3.5:4b` wins on every accuracy and memory metric among the 4B candidates (and already
  beats `baseline` on reworded questions, 80.7% vs 77.1%, with 277 plans rescued by checker
  repair), so `VERA_MODEL` defaults to `qwen3.5:4b`. Because every zero-shot model still has
  `wrong > 0` (mostly relative dates such as "last month" and group-max paraphrases),
  `--planner auto` runs `BaselinePlanner` first (0% wrong, ~10 ms) and falls back to
  `qwen3.5:4b` only when the rules decline.
* **Deterministic quantitative summaries with cell evidence.** A generated sentence
  can reuse a correct number while attaching it to the wrong entity, metric or period.
  The query-answer path therefore renders computed cells directly, with `Answer.claims`
  retaining the checked step ID, zero-based result-row index, metric, raw value and
  companion values from the same row. The UI presents these under “How I got this”.
  This deliberately trades free-form numeric wording for traceability and avoids a second
  model call. The planner still may select the wrong query; narrative follow-ups and
  investigations retain weaker numeric membership checks and must not be described as fully grounded.
* **Strict, versioned evaluation (`strict-v2`).** Evaluate complete answer shapes,
  exact named metrics for extreme values, one-to-one table/WTQ answers, and deliberate
  abstentions. Read failures remain in the denominator; comparative logs identify
  scorer version and question-set fingerprint. The historical metrics are preserved
  rather than silently mixed with the new scoring method. See [methodology](evaluation-methodology.md).
* **Independent retrieval benchmark (retrieval-v2).** Build gold labels from synthetic workbook
  family and cell membership, distinguish hit rate from recall, use the actual routing candidate budget,
  and record seed, relevance-set fingerprint and per-query ranks. Report-level RRF gives each report
  one vote per backend; retain the existing router until a neural embedding study and actual
  routing/clarification evaluation support a change.
* **Local security boundary.** Only plain HTTP loopback model origins are permitted, with redirects and
  proxies disabled. Exact installed tags and model digests help reproduce ablations. The browser API
  refuses nonlocal Host and cross-origin requests. The weak direct-SQL arm is benchmark-only and uses
  a resource-bounded single-table copy, not the report store. These are defence-in-depth controls,
  not a secure multitenant deployment or a guarantee of immunity to prompt injection.
* **Metadata-only telemetry by default.** Each recorded `Session.ask` or `Memory.ask` turn appends
  operational counters/timing to `work/logs/metrics.jsonl`. `vera metrics` aggregates status,
  checker failures and latency. Full traces (`VERA_CONVERSATION_LOG=full` or custom path) can
  contain sensitive content, so they are opt-in. `off` disables logging. Synthetic evals still
  use separate logs; old full conversation log files are not automatically deleted.
* **Conversational Analyst voice with grouped findings and thread-aware figure checking.**
  Query planning stays deterministic (`temperature = 0`, strict JSON schema), while report
  walkthroughs and conversational follow-ups (*"What do you see on this report?"*,
  *"Can you explain it more?"*, *"Why does that matter?"*) run through a dedicated
  conversational analyst voice (`temperature = 0.4`, Markdown rendered safely in the UI).
  Audit findings are grouped by rule so repeated rationales appear once, and `check_figures`
  validates against both the current verified dossier and prior verified turns in the
  thread — accepting accurate human shorthands (`€289k`, `60%`) while rejecting figures that do not match the permitted numeric set, with one automatic retry before falling back to structured code wording.
* **Calendar-anchored schema cards and schema-agnostic few-shot prompts.** `LLMPlanner`
  appends exact ISO calendar bounds (`_calendar_context`) for relative date resolution
  (`this month`, `last month`, `last year`) and pairs strict per-report JSON Schema
  constraints with five domain-independent few-shot examples targeting filtered counts,
  distinct counts, group-sum rankings, multi-measure queries, and relative dates (`evals`
  also pins `FallbackPlanner`'s clock to `SYNTH_TODAY`).
* **Controlled ablation arms confined strictly to evaluation (`agent/vera/evals/arms.py`).**
  `vera eval` and `vera eval-public` support four comparison arms (`plan`, `plan-no-repair`,
  `direct-sql`, `direct-answer`) alongside `vera eval-compare` to measure how verified
  planning and checker repair affect coverage, wrong-answer rates, and latency. Both
  `direct-sql` (read-only `SELECT`/`WITH` on disposable stores) and `direct-answer` live
  strictly inside `vera.evals.arms` and are never exposed in production `Agent`, `Session`,
  CLI, or HTTP endpoints.
* **Domain-independent held-out evaluation and WikiTableQuestions loader.** `vera eval-public`
  benchmarks Vera's deterministic reading and answering across 10 unseen domains (100
  questions spanning direct, reworded, and unanswerable tiers) plus optional local
  WikiTableQuestions TSV splits (`--wtq-dir`), isolating generalisation from the six synthetic
  report families.
* **Hybrid RAG retrieval behind a swappable `Embedder` interface.** `agent/vera/memory.py`
  fuses SQL TF-IDF + Jaro-Winkler lexical scoring with dense cosine vectors stored in DuckDB
  `mem_embeddings` using Reciprocal Rank Fusion (`rrf_fuse`, `RRF_K = 60`,
  `MIN_DENSE_COSINE = 0.17`). Offline `HashEmbedder` (`dim = 512`) is the zero-download
  default; loopback-only `OllamaEmbedder` (`nomic-embed-text`) plugs into the same `Embedder`
  protocol via `VERA_EMBEDDER=ollama|auto` while preserving the AST-enforced single-module
  network boundary.
* **Bounded multi-step investigations with figure-checked conclusions.**
  `agent/vera/investigate.py` executes 1–6 steps of plan → inspect verified rows →
  follow-up and emits an auditable `CaseFile` linking each claim to its checked plan,
  parameterised SQL, and source file rows. When driven by a local model, any synthesised
  conclusion is validated by `answer.check_figures` against verified step outputs and falls
  back to deterministic code synthesis on mismatch.

* **A header may take two rows; its names are joined.** "Q1" over "Sales" becomes "Q1 Sales".
  Read as one row, the names repeated, and "total sales" answered with the first quarter
  alone. The row above or below the header is taken in only on evidence: it tells repeated
  names apart, or names columns the header leaves blank. The reading says when it did so.
* **A sheet with two tables is refused, not half read.** Mixed tables gave wrong counts with
  no warning. Refusing costs coverage: a footer of two or more key lines with numbers
  ("Rows | 30", "Pages | 2") under a blank row can look like a small table and is refused
  too. Reading each table separately is the next step.
* **A name two amounts share is asked about.** Picking the first one gives part of a total
  that looks like the whole. This moves answers from wrong to declined, on purpose.
* **The checker looks for nonsense as well as mistakes.** A local model filtered to cancelled
  orders and then divided that count by itself: valid, and always 1. Such plans now go back
  with the way to repair them. This covers patterns seen or provable from the plan alone; it
  does not show that a plan answers the question.
* **Every answer says how the question was read.** The line is built from the plan that ran
  (`agent/vera/restate.py`), never by the model, so a person can see "number of orders" when
  they meant units.

## Next steps, in order

1. **Run the GPU ablations and neural-embedding evals.** On a PC with Ollama + GPU: re-run
   `qwen3.5:4b` with the upgraded calendar/few-shot prompt, measure `--arm plan-no-repair`,
   `direct-sql`, and `direct-answer` via `vera eval-compare`, run `vera eval-public --planner llm`,
   and compare `HashEmbedder` against `ollama:nomic-embed-text` (`vera eval-retrieval --embedder ollama`).
2. **CPU-only 8 GB timings.** Record latency and peak RAM on an 8 GB CPU-only machine
   alongside DuckDB.
3. **Complex layouts.** Reading each table of a sheet, headers of three rows, tables with no header,
   PDF tables.
4. **Model help in profiling.** Proposed column labels and synonyms, confirmed by a person.
5. **Native Windows verification.** Exercise `setup.bat`, `run_vera.bat`, and the CI Windows
   bundle on a Windows PC.

## Windows

`setup.bat` builds the core and the page if Rust and Node are present, creates a Python
environment and installs the agent. `run_vera.bat` starts the page. The CI workflow also
builds a Windows bundle (the core as `bin/vera-core.exe` and the built page) so that a PC
needs only Python. None of this has been tried on a Windows PC yet.
