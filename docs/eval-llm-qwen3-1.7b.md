# Vera evaluation — planner `llm:qwen3:1.7b`

120 made-up report files (6 kinds × 4 data sets × 5 layouts), seed 7. No real data. Each report is used as read, with one thing confirmed as a person would: what a row is called.

## Reading

| layout | files | header | columns | types | rows | every cell | own checks pass | all right |
|---|---|---|---|---|---|---|---|---|
| plain | 24 | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| preamble | 24 | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| grouped | 24 | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| sections | 24 | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| european | 24 | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| **all** | 120 | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |

## Answering

600 questions over 24 reports.

| questions | asked | right | wrong | declined |
|---|---|---|---|---|
| in the report's own words | 336 | 19.0% | 33.9% | 47.0% |
| reworded | 192 | 12.5% | 44.8% | 42.7% |
| not answerable from the report | 72 | 80.6% | 19.4% | 0.0% |

| outcome | count | share |
|---|---|---|
| right | 146 | 24.3% |
| wrong_plan | 214 | 35.7% |
| declined_answerable | 0 | 0.0% |
| invalid | 240 | 40.0% |

| kind of report | asked | right | wrong | declined |
|---|---|---|---|---|
| deposits | 100 | 17.0% | 55.0% | 28.0% |
| sales | 100 | 24.0% | 32.0% | 44.0% |
| timesheets | 100 | 25.0% | 26.0% | 49.0% |
| stock | 100 | 26.0% | 38.0% | 36.0% |
| ledger | 100 | 31.0% | 31.0% | 38.0% |
| expenses (held out) | 100 | 23.0% | 32.0% | 45.0% |

Median time per question: 4.09 s (slowest 13.41 s).
Model details: repaired: 204; median prompt tokens: 3084; median output tokens: 287.

Wrong answers:

- deposits_0_plain.csv: 'What is the total counted?' → No rows match.
- deposits_0_plain.csv: 'What is the average counted?' → average counted: —.
- deposits_0_plain.csv: 'Total counted by rule' → Nothing to report: no rows match.
- deposits_0_plain.csv: 'What is the total counted for Change Order?' → Counted | total counted
- deposits_0_plain.csv: 'Total counted per month' → Date: 2026-05-14; counted monthly: 6,615.00; declared monthly: 6,605.00.
- deposits_0_plain.csv: 'What is the total counted not Change Order?' → Counted | total counted
- deposits_0_plain.csv: 'Total counted by rule and location' → Rule: Retail; Location: Hartsmead Store; total counted: 4,670.00; total declared: 4,680.00
- deposits_0_plain.csv: 'Add up counted for the whole report.' → sum counted: 0.00.
- deposits_0_plain.csv: 'How much counted amount is there altogether?' → No rows match.
- deposits_0_plain.csv: 'Give me the number of deposits where declared exceeds 2050.00.' → Rule | Location | Seal | Cashier | Date | Declared | Counted | Diff.
- deposits_0_plain.csv: 'For Change Order only, what does counted come to?' → Counted | total counted
- deposits_0_plain.csv: 'What is the total counted excluding Change Order?' → Counted | total counted
- deposits_0_plain.csv: 'What is the total rainfall?' → No rows match.
- deposits_0_plain.csv: 'What is the total counted for Zanthorpe Holdings?' → No rows match.
- deposits_0_plain.csv: 'Which rule has the highest total counted?' → Rule: Retail; total counted: 29,860.00; total declared: 29,820.00.
- deposits_0_plain.csv: 'Where is counted greatest, looking at each rule?' → Rule: Retail; counted sum: 29,860.00; declared sum: 29,820.00; diff sum: 40.00.
- deposits_1_preamble.xlsx: 'What is the total counted?' → No rows match.
- deposits_1_preamble.xlsx: 'What is the average counted?' → No rows match.
- deposits_1_preamble.xlsx: 'Total counted by rule' → Rule: Night Safe; total counted: 58,915; total declared: 58,930.
- deposits_1_preamble.xlsx: 'What is the total counted for Change Order?' → Counted | total counted
- deposits_1_preamble.xlsx: 'Total counted by rule and location' → No rows match.
- deposits_1_preamble.xlsx: 'What are the total counted and total declared?' → No rows match.
- deposits_1_preamble.xlsx: 'Add up counted for the whole report.' → Counted | total counted
- deposits_1_preamble.xlsx: 'How much counted amount is there altogether?' → Counted | total counted
- deposits_1_preamble.xlsx: 'Break counted down across each rule.' → Rule: Night Safe; Counted: 58,915; Declared: 58,930.
- deposits_1_preamble.xlsx: 'What is the total counted excluding Change Order?' → Seal | Date | Declared | EUR 50 | EUR 20 | EUR 10 | EUR 5 | sum eur 50
- deposits_1_preamble.xlsx: 'What is the total counted for Zanthorpe Holdings?' → No rows match.
- deposits_2_grouped.xls: 'What is the total counted?' → No rows match.
- deposits_2_grouped.xls: 'What is the average counted?' → Nothing to report: no rows match.
- deposits_2_grouped.xls: 'Total counted by rule' → Rule: Change Order; total counted: 36,200; total declared: 36,140.
- … and 184 more

## Runtime and memory

- **Machine:** Windows 11, Intel Core i7-12650H (16 GB RAM), NVIDIA RTX 4060 Laptop GPU (8 GB VRAM).
- **Ollama settings:** v0.40.18, `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0`, `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_NUM_PARALLEL=1`, `OLLAMA_NO_CLOUD=1`, `num_ctx=8192`, `num_predict=1024`, `think=false`.
- **Loaded footprint (`ollama ps`):** `1.8 GB` (100% GPU, `8192` context, `llamacpp`).
- **Peak process RAM (Host):** `llama-server` 938.2 MB + `ollama` 119.6 MB.
- **Wall-clock time (600 questions):** 2,281.2 s (38.0 min).
