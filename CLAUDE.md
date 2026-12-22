# Vera: notes for Claude Code

Vera reads any tabular report, checks its own reading, and answers questions with
figures computed by code. [README.md](README.md) says how it works and what is not built
yet; [docs/design.md](docs/design.md) holds the thesis plan and the decisions.

## Rules that do not bend

- **Nothing a model writes runs unchecked.** Plans go through `vera-core` before the
  store sees them. Never add a path that executes model-written SQL or lets a model
  write a figure.
- **Local only.** `agent/vera/llm/ollama.py` is the only module that may open a
  connection, and only to loopback. `tests/test_llm.py` enforces it.
- **Made-up data only.** Never commit a real report, a benchmark's tables or questions, or names, numbers or layouts copied
  from one. Test data comes from `vera.synth` or is written by hand in the test.
- **A wrong answer is worse than a declined one.** When a change trades one for the
  other, say so and measure it with `vera eval`.

## Commands

```bash
cd core  && cargo build --release && cargo test && cargo clippy --all-targets
cd agent && .venv/bin/ruff check . && .venv/bin/pytest -q
cd connector && ../agent/.venv/bin/pip install -e ".[dev]" && ../agent/.venv/bin/pytest -q
cd ui    && npm run typecheck && npm test && npm run build
agent/.venv/bin/vera eval --planner baseline --out docs/eval-baseline-strict-v2.md
```

All four must pass before a push. Rebuild the core (`cargo build --release`) before
running Python tests after any change under `core/`: Python uses the newest binary in
`core/target`.

## Layout

| Path | What it is |
|---|---|
| `core/src/grid.rs` | file → grid of raw cells (xlsx, xls, ods, csv); the sheets of a workbook |
| `core/src/values.rs` | numbers and dates written as text |
| `core/src/layout.rs` | grid → table: header, columns, types, row kinds, totals |
| `core/src/halves.rs` | a list printed in halves next to each other, read as one |
| `core/src/shared_heads.rs` | which columns a heading printed over several of them names |
| `core/src/plan.rs` | plan types, checker, SQL compiler, JSON Schema |
| `core/src/solve.rs` | rows that add up to a figure |
| `agent/vera/profile.py` | roles, relations, checks, remembered corrections |
| `agent/vera/planner/` | `baseline.py` (rules), `llm.py` (local model), `scripted.py` (tests) |
| `agent/vera/agent.py` | the loop: propose, check, repair, run, word; managerial questions go to the brief |
| `agent/vera/restate.py` | the plan that ran, put into words above the answer |
| `agent/vera/categorize.py` | kind of report, and what each column holds |
| `agent/vera/insights.py` | the manager's brief: fixed queries worded by code |
| `agent/vera/memory.py` | reports kept on disk: catalogue, word index, slices |
| `agent/vera/audit.py` + `sql/rules/` | audit rules that run on roles |
| `agent/vera/compare.py` | two versions of a report, matched row by row |
| `agent/vera/counting.py` | "how many": rows, or the things they are about |
| `agent/vera/links.py` | where the question's names are in the report, found before planning |
| `agent/vera/join.py` | figures worked out in separate steps, written as one step |
| `agent/vera/coverage.py` | the question's names and numbers must be in the plan |
| `agent/vera/each_period.py` | "in any single week" is not the column for all weeks |
| `agent/vera/totals.py` | totals among the rows, kept out of sums and rankings |
| `connector/` | the tools for an assistant (MCP), a package of its own |
| `scripts/` | the recorded demo, the folders that run without setup, fetching RealHiTBench |
| `agent/vera/synth`, `agent/vera/evals` | made-up reports and the measurements |
| `ui/src` | the page |

## Conventions

- Rust and Python modules open with a docstring that says what the module is for and why.
- Messages a person or a model will read are plain sentences, with the offending name
  and the closest valid ones.
- A new layout the reader should handle gets a variant in `vera.synth` first, so that it
  is measured, then the code.
- Record a design choice in `docs/design.md` under Decisions, with the reason.
