# Vera

An agent that reads **any tabular report** — Excel or CSV, in whatever layout it was
exported — works out what is in it, checks its own reading, and answers questions about
it. Every figure in an answer is computed by code from the report and can be traced to
the rows it came from. A language model only ever proposes *what to compute*; it never
sees the rows and never writes a number.

Vera is the **MVP of a future retrieval-augmented (RAG) system**: once access to the
document stores is granted, retrieval will pick which reports and documents to use,
and checked plans will still compute every figure. See
[docs/build_from_zero_prompt.md](docs/build_from_zero_prompt.md#2-an-mvp-for-a-future-rag).

Everything runs on one machine. There is no hosted model, no API key and no network
call at run time.

## How it works

```
report file ─► 1 READ      find the table: header, columns, types, groups printed once,
               (Rust)      subtotals, totals, footers. No knowledge of the report.
               2 PROFILE   what each column is (amount, group, identifier, date) and which
               (Python)    columns are computed from others (diff = counted − declared)
               3 CHECK     do the rows add up to the totals the report prints? do the
               (Python)    relations hold? The report checks the reading.
               ── a person confirms or corrects, once per kind of report ──

question ────► 4 PLAN      a planner proposes a query plan: a small typed language with
               (Python)    no SQL in it. Planner = a local model, or rules with no model.
               5 VERIFY    the plan is checked against this report's columns and values,
               (Rust)      then compiled to one parameterised SELECT. Errors go back to
                           the planner; nothing unchecked runs.
               6 RUN       DuckDB runs the query
               (SQL)
               7 ANSWER    worded from the result, with the plan, the SQL and the file
               (Python)    rows behind it on show
               (TypeScript: the page that shows all of this)
```

Every report read can be kept in a **memory** on disk (one DuckDB file): every sheet of a
workbook, with what kind of report it is, what each column holds, and a manager's brief
worked out once. A report is then found again by its words, and read back whole or a
slice at a time, in milliseconds ([docs/memory.md](docs/memory.md)).

Questions a manager asks ("how are we doing?", "what needs attention?", "is revenue
growing?", "who are the top performers by store?") are answered from that brief: totals,
who leads and with what share, the A/B/C classes, the trend over whole months, the
exceptions the audit found, and whether the report's own totals agree. Every figure in it
is a query result.

When the report cannot answer a question, the agent says so. When a question names
something the report does not hold ("Store Retial"), it asks which was meant instead of
guessing.

## Four languages, each where it belongs

| | Where | Does |
|---|---|---|
| **Rust** | `core/` | Reading report files; checking and compiling plans; searching for rows that add up to a figure. The parts that must be exact and cannot be argued with. |
| **Python** | `agent/` | The agent loop, profiling, planners, the local-model client, the web service, made-up data and evaluation. |
| **SQL** | `sql/` | Audit rules and checks that run on any report (DuckDB). |
| **TypeScript** | `ui/` | The web page: confirm a reading, ask, see the work, audit. |

## Quick start (Linux, macOS, WSL)

Needs Rust, Python 3.11+ and Node 20+.

```bash
cd core && cargo build --release && cd ..
cd agent && python -m venv .venv && .venv/bin/pip install -e ".[dev]" && cd ..
cd ui && npm install && npm run build && cd ..

agent/.venv/bin/vera synth work/samples          # made-up reports to try it on
agent/.venv/bin/vera read work/samples/deposits_0_grouped.xls
agent/.venv/bin/vera ask  work/samples/deposits_0_grouped.xls "total counted by rule" --work
agent/.venv/bin/vera serve                       # the page, at http://127.0.0.1:8756
```

On Windows, `setup.bat` then `run_vera.bat` do the same (see
[docs/design.md](docs/design.md#windows); **not yet tried on a Windows PC**).

## Commands

| Command | Does |
|---|---|
| `vera read FILE` | what the report is: table, columns, roles, checks |
| `vera ask FILE "QUESTION" [--work]` | one question; `--work` shows the plan and SQL |
| `vera chat FILE` | a conversation about the report |
| `vera audit FILE` | things worth a look: repeated rows, unusual amounts, broken pairings |
| `vera brief FILE` | a manager's brief: totals, who leads, A/B/C classes, the trend, what needs a look |
| `vera remember FILE…` | keep every sheet of each file in memory |
| `vera memory list\|show\|search\|ask\|export\|forget` | what is remembered, and getting it back whole or in part |
| `vera speed [--rows N]` | how fast the memory is on a large made-up report |
| `vera serve [--port N]` | the web page, on this machine only |
| `vera synth DIR` | write made-up reports with known answers |
| `vera eval [--planner baseline\|llm]` | measure reading and answering on made-up reports |

`--planner auto` (the default for `ask`, `chat`, `serve`) runs the rule-based planner
first (0% wrong, ~10 ms) and falls back to a local model via [Ollama](https://ollama.com)
with `VERA_MODEL` (default `qwen3.5:4b`) only when the rules decline. Use `--planner llm`
to run the local model directly, or `--planner baseline` for rules only.

## What is measured so far

`vera eval` writes 120 made-up report files (six unrelated kinds of report × five
layouts) with known contents and 600 questions with known answers (locked seed 7,
`expenses` held out for generalisation).

* **Reading**: 120 of 120 files read right in every cell, and every file's own checks pass
  ([docs/eval-baseline.md](docs/eval-baseline.md)).
* **Answering, rules only (`baseline`)**: 92.7% right, **0.0% wrong**, 7.3% declined
  (median 0.01 s/question).
* **Answering, zero-shot local models (RTX 4060 Laptop GPU, 8k ctx, `q8_0` KV cache;
  [docs/run-the-model.md](docs/run-the-model.md))**:
  * `qwen3.5:4b` (3.2 GB): **82.8% right**, 6.2% wrong, 11.0% declined (`100.0%` on
    unanswerable, `90.0%` on held-out `expenses`, 277 checker-repaired plans, median 4.32 s;
    [docs/eval-llm-qwen3.5-4b.md](docs/eval-llm-qwen3.5-4b.md)).
  * `qwen3:4b` (3.3 GB): 73.8% right, 16.8% wrong, 9.3% declined (median 2.75 s;
    [docs/eval-llm-qwen3-4b.md](docs/eval-llm-qwen3-4b.md)).
  * `qwen3:1.7b` (1.8 GB): 24.3% right, 35.7% wrong, 40.0% declined (median 4.09 s;
    [docs/eval-llm-qwen3-1.7b.md](docs/eval-llm-qwen3-1.7b.md)).
  * `qwen3.5:2b` (2.4 GB): 16.0% right, 10.0% wrong, 74.0% declined (median 5.27 s;
    [docs/eval-llm-qwen3.5-2b.md](docs/eval-llm-qwen3.5-2b.md)).
* **Memory**: a 100,000-row report is remembered in 3.3 s and read back (summary, brief,
  a slice of rows, a search, a question) in 1 to 12 ms on the build machine
  ([docs/memory.md](docs/memory.md#speed)). Not yet measured on an 8 GB CPU-only PC.

Read these for what they are. The layouts and questions were written alongside the code
that handles them, so they show the pipeline works end to end, not how it does on
reports and wording it has never seen. The measurements that matter are listed under
"What is not built or not measured yet".

## What is not built or not measured yet

* **CPU-only timings on an 8 GB PC.** The four local-model evaluations above ran on an
  RTX 4060 Laptop GPU (16 GB RAM). Model footprints (`1.8–3.3 GB` with `q8_0` KV cache)
  fit inside 8 GB, but CPU-only latency is not measured yet.
* **Prompting / few-shot / relative dates to reach 0% wrong with a model.** Zero-shot
  `qwen3.5:4b` still has 6.2% wrong plans (mostly relative dates like "last month" and
  group-max paraphrases), so it runs only as a fallback behind the rules in `--planner auto`.
* **Investigations**: several rounds of plan → look at the result → plan again, for
  questions like "why are we short on the 16th?". Today a plan may have several steps,
  but the agent does not yet decide its next step from what it found.
* **Held-out evaluation**: reports and questions not written by the author of the code,
  including public table question-answering sets.
* **Layouts not handled**: headers over two rows, several tables on one sheet, tables
  with no header, PDF.
* **Answers worded by the model.** The figure checker for it exists (`vera/answer.py`)
  and is tested; the wording step is not wired in.
* **Windows packaging** is written but untested.
* **The memory on the page.** The memory has a command line and HTTP endpoints; the page
  does not show it yet. Search matches words and near spellings, not meanings.

## Privacy rules

1. Nothing leaves the machine at run time. One module (`vera/llm/ollama.py`) may open a
   connection, and only to this machine; a test enforces both.
2. The language model is shown column names, a column's listed values and its range. It
   is never shown rows.
3. Only made-up data in this repository. Never commit a real report or anything taken from one.

## Checks

```bash
cd core  && cargo test && cargo clippy --all-targets
cd agent && .venv/bin/ruff check . && .venv/bin/pytest -q
cd ui    && npm run typecheck && npm test
```
