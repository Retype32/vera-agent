# Vera

[![CI](https://github.com/Retype32/vera-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/Retype32/vera-agent/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

**Ask a spreadsheet a question and get a figure you can check.** Vera reads a report in whatever layout it was
exported, checks its own reading against the report's printed totals, and answers with figures computed by code. A
local language model may help to understand the question. It never writes a figure, and nothing it writes runs
unchecked. Everything stays on your computer.

![Two versions of a report compared: one new row, one missing row and one changed amount add up to the change in the total](docs/assets/compare.png)

## What an auditor would use it for

- **"The total is 375 higher than last week. Why?"** Vera matches the two versions row by row. The new, missing and
  changed rows add up exactly to the difference, and each one is named with its row in both files.
- **"The till is 350.00 short. Which entries come to that?"** It finds the combinations of up to four rows that do,
  and says when it could not try them all.
- **"Is anything odd here?"** Repeated entries, sums that do not hold, unusual amounts, codes paired with the wrong
  name. Each finding points at its rows.
- **"Which store has the highest sales?"** The answer comes with how the question was read, the query and the cells.
- **When it does not know, it says so.** A question with two meanings is asked back.

## How it works

```
report ──► read the layout, check it against its own totals          Rust, no model
question ─► a query plan, by rules or by a local model               Python, Ollama
plan ─────► checked: columns, types, values, does it make sense?     Rust; sent back if not
query ────► run, and the answer built from the result's own cells    DuckDB
```

The model sees the column names and some of their values, never the rows as a whole. The idea to test is that
checking turns wrong answers into declined ones; on real tables it does so only in part. [How it works](docs/how-it-works.md) ·
[Design and decisions](docs/design.md) · [What went wrong on the way](docs/what-went-wrong.md)

## How well it works

| | right | wrong | declined |
|---|---:|---:|---:|
| 600 questions on made-up reports, rules only | 92.7% | 0.0% | 7.3% |
| 100 questions on ten other subjects, rules only | 80.0% | 0.0% | 20.0% |
| 100 made-up pairs of versions, every planted edit found | 100 | 0 | 0 |
| 121 questions by other people on real published tables, `qwen3.5:4b` | 31.4% | 30.6% | 38.0% |
| the same 121, the model writing SQL on its own | 17.4% | 19.8% | 62.8% |

The first two sets were written by the author of Vera, so they show what it does on the layouts and wordings it was
built for. The last two rows show that Vera finds more right answers than plain SQL and also gives more wrong
ones: on hard tables a small model still misreads questions, and a plan that passes the checks can answer the wrong one. [All measurements, their limits and how to repeat them](docs/benchmarks.md)

## Try it

- **In the browser:** download [`docs/vera-demo.html`](docs/vera-demo.html) and open it. It replays recorded results
  on made-up data.
- **On your computer:** [folders for Windows, macOS and Linux](docs/install.md) that run without setup, Docker, or
  from source:

```bash
(cd core && cargo build --release) && (cd ui && npm ci && npm run build)
cd agent && python3 -m venv .venv && .venv/bin/pip install -e . && .venv/bin/vera serve
```

- **Inside Claude or another assistant:** the [connector](docs/connector.md) offers Vera's checked figures as tools.
  What a tool returns goes to that assistant, so it is off until you install it.

## Limits

It reads Excel, ODS and CSV, not PDF. It answers questions about one report at a time, or compares two versions of
one. It is for one person on one computer, not a service. A plan can pass every check and still answer another
question than the one you meant, so read the line that says how your question was read.

All sample data here is made up. [MIT licence](LICENSE).
