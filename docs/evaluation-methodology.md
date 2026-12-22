# Evaluation methodology and reliability

## Why version the scorer?

A benchmark that accepts an expected number anywhere in an answer can reward wrong
entities, extra values, or accidentally correct cells. Vera's `strict-v2` evaluation
requires the expected result shape and binds table values to their keys. Multiple
scalar answers are checked in order; an extreme-value query may return one source row,
but the requested metric column must match. WikiTableQuestions uses a local unordered
answer-value scorer with exact cardinality and numeric tolerance, not the official WTQ
scoring implementation. A wrong answer, explicit refusal, invalid plan and ingestion
failure are distinguished. A failed ingestion cannot disappear from the denominator.

The grader evaluates returned result cells, not every natural-language assertion or
semantic equivalence of the query plan. In particular, a key-only winning-group gold
answer does not independently score its optional supporting metric. Synthetic and
bundled held-out data are reproducible but do not establish production accuracy.

## Reproduced baseline (22 December 2026)

| Suite | Correct | Wrong | Declined | Read failures |
|---|---:|---:|---:|---:|
| Synthetic, seed 7 (600 questions) | 556 (92.7%) | 0 | 44 | 0 |
| Bundled held-out (100 questions) | 80 (80.0%) | 0 | 20 | 0 |

- [Synthetic strict-v2 report](eval-baseline-strict-v2.md)
- [Bundled held-out strict-v2 report](eval-public-strict-v2.md)

The earlier baseline and local-model reports are retained as legacy-scored historical
results. No LLM, external WTQ corpus, or neural-embedding benchmark was run for this
revision. The combined `auto` planner's accuracy is therefore not established here.

## Reproduce the baseline and compare planner modes

Build Vera according to the README. Run these commands in the same shell / environment,
with the same seed, model version, configuration and hardware. Keep raw experiment logs
local under `work/` (they may include prompts, plans and model responses).

```bash
vera eval --planner baseline --seed 7 --per-family 4 --log work/eval/baseline.jsonl
vera eval --planner llm --model qwen3.5:4b --seed 7 --per-family 4 --log work/eval/llm.jsonl
vera eval --planner auto --model qwen3.5:4b --seed 7 --per-family 4 --log work/eval/auto.jsonl
vera eval --planner llm --model qwen3.5:4b --arm plan-no-repair --seed 7 --per-family 4 --log work/eval/no-repair.jsonl
vera eval-compare work/eval/baseline.jsonl work/eval/llm.jsonl work/eval/auto.jsonl work/eval/no-repair.jsonl
vera eval-public --planner baseline --log work/eval/public-baseline.jsonl
vera eval-public --planner auto --model qwen3.5:4b --log work/eval/public-auto.jsonl
```

The `llm` and `auto` runs require a local Ollama model. `auto` will now fail an evaluation
rather than silently benchmark rules alone if the backend is unavailable. The comparison
reports median and p95 latency, read failures, scorer version and a question-set
fingerprint; it warns if the versions or scheduled questions differ.

Before running raw model-written SQL ablations, use an isolated synthetic-data-only
benchmark environment with file/network access disabled. The production planning path
never executes that SQL. External WTQ experiments require a separately sourced local
checkout; follow its dataset license and do not commit it to Vera.

## Factual grounding scope

For checked query results, the answer renderer reads the same cells that appear in the
SQL trace and emits structured numeric claims with the exact result step, row index,
metric and companion values. This prevents a second LLM wording pass from exchanging
an entity's amount with a different entity's amount. Result-row indices refer to the
query result, not original file rows. Aggregates have SQL provenance; raw-record
queries expose original file-row references when available. The planner can still
misunderstand the user's question, and free-form briefing, conversational replies and
investigation summaries still use weaker screens: each number must exist in the results, and
must not stand beside the name of another row. These paths
need further semantic grounding work before any broad hallucination-free guarantee.
