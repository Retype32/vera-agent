# Vera evaluation — planner `llm:qwen3:4b`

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
| in the report's own words | 336 | 73.5% | 14.6% | 11.9% |
| reworded | 192 | 70.3% | 21.4% | 8.3% |
| not answerable from the report | 72 | 84.7% | 15.3% | 0.0% |

| outcome | count | share |
|---|---|---|
| right | 443 | 73.8% |
| wrong_plan | 101 | 16.8% |
| declined_answerable | 0 | 0.0% |
| invalid | 56 | 9.3% |

| kind of report | asked | right | wrong | declined |
|---|---|---|---|---|
| deposits | 100 | 68.0% | 18.0% | 14.0% |
| sales | 100 | 77.0% | 15.0% | 8.0% |
| timesheets | 100 | 69.0% | 25.0% | 6.0% |
| stock | 100 | 84.0% | 13.0% | 3.0% |
| ledger | 100 | 78.0% | 9.0% | 13.0% |
| expenses (held out) | 100 | 67.0% | 21.0% | 12.0% |

Median time per question: 2.75 s (slowest 30.98 s).
Model details: repaired: 66; median prompt tokens: 1020; median output tokens: 108.

Wrong answers:

- deposits_0_plain.csv: 'How many different locations are there?' → Location
- deposits_0_plain.csv: 'What are the total counted and total declared?' → total declared: 93,400.00.
- deposits_0_plain.csv: 'For Change Order only, what does counted come to?' → Location: Oldbarrow Store; Counted: 11,460.00.
- deposits_0_plain.csv: 'Who approved this report?' → Location: Castlerow Store; count: 5.
- deposits_1_preamble.xlsx: 'How many different locations are there?' → Location
- deposits_1_preamble.xlsx: 'What are the total counted and total declared?' → total declared: 163,270.
- deposits_1_preamble.xlsx: 'For Change Order only, what does counted come to?' → total counted: 163,430.
- deposits_1_preamble.xlsx: 'Who approved this report?' → Location: Marlowe Cross Store; deposits: 15.
- deposits_1_preamble.xlsx: 'Which rule has the highest total counted?' → Rule | total counted
- deposits_2_grouped.xls: 'How many different locations are there?' → Location
- deposits_2_grouped.xls: 'What is the total counted not Retail?' → total counted: 86,080.
- deposits_2_grouped.xls: 'What are the total counted and total declared?' → total declared: 85,980.
- deposits_2_grouped.xls: 'What is the total counted excluding Retail?' → total counted: 86,080.
- deposits_2_grouped.xls: 'Who approved this report?' → Location: Ashcombe Store; approved reports: 5.
- deposits_3_sections.xlsx: 'How many different locations are there?' → Location
- deposits_3_sections.xlsx: 'What are the total counted and total declared?' → total declared: 293,410.
- deposits_3_sections.xlsx: 'For Change Order only, what does counted come to?' → total counted: 293,870.
- deposits_3_sections.xlsx: 'What is the total counted excluding Change Order?' → total counted: 293,870.
- sales_0_european.csv: 'What are the total revenue and total units?' → total units: 1,574.
- sales_0_european.csv: 'How much sales income is there altogether?' → total sales income: 77,894.85.
- sales_1_plain.csv: 'Total revenue per month' → Sale Date: 2026-06-28; Revenue: 2,547.34.
- sales_1_plain.csv: 'What are the total revenue and total units?' → total units: 2,287.
- sales_1_plain.csv: 'How much sales income is there altogether?' → total sales income: 102,005.08.
- sales_1_plain.csv: 'What is the total revenue excluding North?' → total revenue: 104,599.09.
- sales_2_preamble.xlsx: 'Total revenue per month' → Sale Date: 2026-06-27; Revenue: 2,321.46.
- sales_2_preamble.xlsx: 'What are the total revenue and total units?' → total units: 1,729.
- sales_2_preamble.xlsx: 'How much sales income is there altogether?' → total sales income: 73,097.33.
- sales_2_preamble.xlsx: 'What is the total revenue last month?' → Region: North; total revenue: 12,034.85.
- sales_3_grouped.xls: 'What is the total revenue not North?' → total revenue: 109,673.72.
- sales_3_grouped.xls: 'What are the total revenue and total units?' → total units: 2,262.
- … and 71 more

## Runtime and memory

- **Machine:** Windows 11, Intel Core i7-12650H (16 GB RAM), NVIDIA RTX 4060 Laptop GPU (8 GB VRAM).
- **Ollama settings:** v0.40.18, `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0`, `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_NUM_PARALLEL=1`, `OLLAMA_NO_CLOUD=1`, `num_ctx=8192`, `num_predict=1024`, `think=false`.
- **Loaded footprint (`ollama ps`):** `3.3 GB` (100% GPU, `8192` context, `llamacpp`).
- **Peak process RAM (Host):** `llama-server` 1,040.5 MB + `ollama` 119.6 MB.
- **Wall-clock time (600 questions):** 2,349.0 s (39.1 min).
