# Measurements

The baseline was reproduced under `strict-v2` on 22 December 2026. Historical LLM and retrieval results remain useful context, but LLM results were measured with the legacy scorer and must be rerun before a controlled comparison with the current baseline. See [evaluation methodology](evaluation-methodology.md).

## 1. Synthetic Benchmark — 120 Reports / 600 Questions (`seed = 7`, `expenses` held out)

`vera eval` generates 120 synthetic reports (6 distinct business families × 4 datasets × 5 layouts including grouped headers, preambles, multi-section sheets, and European decimals) and 600 questions spanning direct, reworded, and unanswerable tiers.

* **Deterministic Layout Reading:** **120 / 120 (100.0%)** files read accurately in every cell with 100.0% own-check pass rate across all 5 layouts ([`docs/eval-baseline-strict-v2.md`](eval-baseline-strict-v2.md)). Deeper headings, years as headings, Greek reports and two tables on one sheet are measured apart, in the same report.
* **Answering Results** (`baseline`: strict-v2; historical local 1.7B–4B Ollama models: legacy scorer, measured on Windows 11, RTX 4060 Laptop GPU 8 GB VRAM, 16 GB RAM, `num_ctx=8192`, `q8_0` KV cache):

| Planner / Model | Loaded VRAM | Right | Wrong | Declined | Unanswerable Right | Held-out `expenses` | Checker Repaired | Median Latency | Report |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| **`baseline` (rules only)** | `0 GB` | **92.7%** | **0.0%** | 7.3% | 100.0% | 92.0% | 0 | **0.01 s** | [eval-baseline-strict-v2.md](eval-baseline-strict-v2.md) |
| **`llm:qwen3.5:4b`** | `3.2 GB` | **82.8%** | 6.2% | 11.0% | 100.0% | **90.0%** | 277 | 4.32 s | [eval-llm-qwen3.5-4b.md](eval-llm-qwen3.5-4b.md) |
| `llm:qwen3:4b` | `3.3 GB` | 73.8% | 16.8% | 9.3% | 84.7% | 67.0% | 66 | 2.75 s | [eval-llm-qwen3-4b.md](eval-llm-qwen3-4b.md) |
| `llm:qwen3:1.7b` | `1.8 GB` | 24.3% | 35.7% | 40.0% | 80.6% | 23.0% | 204 | 4.09 s | [eval-llm-qwen3-1.7b.md](eval-llm-qwen3-1.7b.md) |
| `llm:qwen3.5:2b` | `2.4 GB` | 16.0% | 10.0% | 74.0% | 100.0% | 17.0% | 7 | 5.27 s | [eval-llm-qwen3.5-2b.md](eval-llm-qwen3.5-2b.md) |

> **Historical rationale for `--planner auto`:** In zero-shot `qwen3.5:4b`, Rust checker feedback rescued **277 plans** (`80.7%` right on reworded questions vs `77.1%` for rules), while remaining `wrong_plan` errors (`6.2%`) were mostly relative date bounds and group-max paraphrases. `--planner auto` runs deterministic rules first and falls back to the calendar-anchored few-shot `LLMPlanner` when rules decline. Controlled ablation harnesses (`--arm plan | plan-no-repair | direct-sql | direct-answer` + `vera eval-compare`) are built into `agent/vera/evals/` — exact GPU reproduction commands are in [`docs/run-the-model.md`](run-the-model.md). The combined `auto` planner has not yet been benchmarked under strict-v2.

## 2. Independent Public Held-Out Evaluation (`10 domains / 100 questions`)

To avoid evaluating only on generator-matched schemas, [`vera eval-public`](eval-public-strict-v2.md) runs against 10 unseen non-financial domains (Olympic medals, city populations, energy generation, SaaS metrics, clinical sites, airline on-time rates, library circulation, e-commerce returns, university enrollment, renewable projects) and supports external **WikiTableQuestions** TSV splits via `--wtq-dir`.

| Planner | Tables Read Cleanly | Right (All) | Direct (60 Q) | Reworded (30 Q) | Unanswerable (10 Q) | Wrong | Declined | Median Latency | Report |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| **`baseline` (rules)** | **10 / 10 (100.0%)** | **80.0%** | 91.7% | 50.0% | 100.0% | **0.0%** | 20.0% | < 0.01 s | [eval-public-strict-v2.md](eval-public-strict-v2.md) |

## 3. Cross-sheet retrieval: independent relevance labels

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

See the complete [seed 7 (62 queries)](eval-retrieval-v2.md) and
[seed 19 (61 queries)](eval-retrieval-v2-seed19.md) reports. Report-level fusion raises compound-paraphrase
Hit@1 from 75.0% to 83.3% on both seeds, but loses some multi-report recall and latency versus lexical-only.
It is an experimental ablation, not a production default; the benchmark scores ranking rather than the
router's clarification policy. The hash encoder is not a trained neural embedding model.
The [original retrieval report](eval-retrieval.md) is historical: v1 used retrieval-derived labels and
called hit rate recall, so the numbers are not directly comparable.

Run real local neural embeddings with `vera eval-retrieval --embedder ollama` after installing the configured
embedding model. Fresh neural/LLM ablations remain to be measured with real model weights.
Use `vera eval-matrix --model qwen3.5:4b --suite held-out --out-dir work/eval/matrix` to run six matched
comparison arms; the CLI refuses absent model tags and records model digests/settings in the JSONL logs.

## 4. Single-File DuckDB Memory Throughput

Measured with `vera speed --rows 100000` (see [`docs/memory.md`](memory.md#speed)):

- Remember 100,000-row CSV (6.6 MB): **3.3 s** (stored DuckDB file: **2.5 MB**, peak RAM: **236 MB**).
- Re-ingest unchanged file (SHA-256 skip): **12 ms** | Stored manager's brief: **1.2 ms** | Filtered 100-row slice: **6 ms** | Two-word search: **9 ms** | Checked question query: **7 ms**.

## 5. Real published tables

[RealHiTBench](https://huggingface.co/datasets/spzy/RealHiTBench) ([Wu et al., 2025](https://arxiv.org/abs/2506.13405),
CC BY-NC 4.0) holds hundreds of published tables with headings several rows deep, and questions written by other
people. `vera eval-tables` asks the 1,205 that have a value to compare; charts, summaries, forecasts and reasoning in
several hops are left out. The scoring is Vera's own: strict, by value, without a judge model. The tables are fetched
when needed and never kept here. Measured on 22 December 2026.

**Reading.** 511 of 523 tables were read. That means a table was found, not that every heading was joined correctly.

**Rules only, all 1,205 questions:** 5 right, 3 wrong, 1,166 declined, 31 on tables not read. The rules know the
report's own column names and little else, so on questions like these they stay silent.

**`qwen3.5:4b` on a processor, 40 questions a time:**

| | right | wrong | declined | not read |
|---|---:|---:|---:|---:|
| *Seed 11: looked at while fixing Vera* | | | | |
| Plans, before the fixes | 8 | 19 | 11 | 2 |
| Plans, after | 9 | 12 | 17 | 2 |
| The same model writing SQL freely | 9 | 8 | 21 | 2 |
| *Seed 23: not looked at until the fixes were final* | | | | |
| Plans, with inner totals kept apart | 10 | 9 | 20 | 1 |
| Plans, also checked against the question | 10 | 6 | 23 | 1 |
| The same model writing SQL freely | 6 | 6 | 27 | 1 |
| *Seed 41: not looked at until the next round of fixes was final* | | | | |
| Plans | 17 | 8 | 14 | 1 |
| The same model writing SQL freely | 9 | 7 | 23 | 1 |
| *Seed 59: new questions, after one more round of fixes* | | | | |
| Plans | 11 | 11 | 17 | 1 |
| The same model writing SQL freely | 6 | 8 | 25 | 1 |
| *Seed 67: new questions, after a second round* | | | | |
| Plans | 10 | 18 | 13 | 0 |
| The same model writing SQL freely | 6 | 9 | 26 | 0 |

What this says:

- **More right answers than free SQL, and more wrong ones.** Over the last three fresh sets, 121 questions, Vera is
  right on 38 and wrong on 37; free SQL is right on 21 and wrong on 24. Vera was right on every question SQL got
  right, and on 17 more. It also answers more often, and half of what it answers here is wrong.
- **The first of those sets flattered Vera.** Seed 41 gave 17 right and 8 wrong. The next two, asked after two more
  rounds of fixes meant to cut wrong answers, gave 11 and 11, then 10 and 18. Fixes that stopped 21 of 51 logged wrong
  answers did not lower the number on new questions. The sets differ, so this does not show that they made it worse.
- **Some of the wrong ones are a matter of sign.** On seed 67, four have the expected size with a minus in front, such as
  a fall given as a negative number. The scoring has not been changed for that.
- **The gain is the whole of Vera, not the plan language alone.** Both sides get the same reading of the table. Free
  SQL then has one try. Vera looks up the question's names first and may correct its plan twice.
- **What moved it.** Declines were sorted by cause. The commonest was that the model had not been shown the name it was
  asked about, so the names are now looked up first. The next was two correct figures in two steps that could not be
  combined, so code now joins them. A dash in a column of figures no longer turns it into text.
- **A valid plan is not a right answer.** In the first measurement checked plans were wrong 19 times and unchecked SQL 8
  times. The checker proves that a plan can run, not that it is about the question. Most checks added since ask
  the second thing: is every name used, is an average an average, is a month a month.
- **What is still wrong** on the newest fresh questions: five of the eight are counts with a limit ("more than so
  much") that differ from the expected number; one compares two totals that both came out as 0; one average differs; and
  one differs only in rounding. They have not been traced further, so that this set stays unused for fixing.

How the "after" rows were made: the plan logged before was offered first, and the model was asked again only when a new
check sent it back. The seed 23 rows were measured on commits `8fee374` and `f53d8bb`. The free SQL arm on seed 11 was
stopped by a lack of memory after 34 questions and finished with the other 6 in a second run.
The seed 41 rows were measured on commit `fca2f95`. 44 questions were drawn and the 4 that were also in seeds 7, 11 or 23
left out. Seed 59 was measured on `4984cf6` (46 drawn, 6 left out) and seed 67 on `7462e14` (46 drawn, 5 left out), in the
same way. The scoring counts Vera's own sentence "X is higher than Y" as an answer to "which is higher?", which free
SQL has no way to give; on the seed 41 questions it decided no result.

```bash
scripts/fetch-realhitbench.sh DIR
vera eval-tables --dir DIR --planner baseline
vera eval-tables --dir DIR --planner llm --model qwen3.5:4b --sample 44 --seed 41 --arm plan        # or direct-sql
```
