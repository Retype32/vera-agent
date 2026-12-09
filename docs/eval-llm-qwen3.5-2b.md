# Vera evaluation — planner `llm:qwen3.5:2b`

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
| in the report's own words | 336 | 7.1% | 11.0% | 81.8% |
| reworded | 192 | 0.0% | 12.0% | 88.0% |
| not answerable from the report | 72 | 100.0% | 0.0% | 0.0% |

| outcome | count | share |
|---|---|---|
| right | 96 | 16.0% |
| wrong_plan | 60 | 10.0% |
| declined_answerable | 0 | 0.0% |
| invalid | 444 | 74.0% |

| kind of report | asked | right | wrong | declined |
|---|---|---|---|---|
| deposits | 100 | 15.0% | 9.0% | 76.0% |
| sales | 100 | 16.0% | 10.0% | 74.0% |
| timesheets | 100 | 16.0% | 10.0% | 74.0% |
| stock | 100 | 16.0% | 11.0% | 73.0% |
| ledger | 100 | 16.0% | 11.0% | 73.0% |
| expenses (held out) | 100 | 17.0% | 9.0% | 74.0% |

Median time per question: 5.27 s (slowest 26.00 s).
Model details: repaired: 7; median prompt tokens: 3233; median output tokens: 249.

Wrong answers:

- deposits_0_plain.csv: 'Give me the number of deposits where declared exceeds 2050.00.' → deposits count: 52.
- deposits_1_preamble.xlsx: 'How many different locations are there?' → Location: Castlerow Store; total locations: 12.
- deposits_1_preamble.xlsx: 'Total counted by rule and location' → Rule | Location | total counted
- deposits_1_preamble.xlsx: 'Give me the number of deposits where declared exceeds 2415.00.' → deposits count: 84.
- deposits_2_grouped.xls: 'Total counted by rule and location' → Rule | Location | total counted
- deposits_2_grouped.xls: 'Give me the number of deposits where declared exceeds 2250.00.' → deposits count: 45.
- deposits_3_sections.xlsx: 'How many different locations are there?' → Location: Ashcombe Store; total locations: 19.
- deposits_3_sections.xlsx: 'Total counted by rule and location' → Rule | Location | total counted
- deposits_3_sections.xlsx: 'Give me the number of deposits where declared exceeds 2295.00.' → deposits count: 151.
- sales_0_european.csv: 'How many sales have units over 27?' → Region | sales count
- sales_0_european.csv: 'Give me the number of sales where units exceeds 27.' → Region | sales count
- sales_1_plain.csv: 'How many sales have units over 27?' → sales count: 112.
- sales_1_plain.csv: 'How many different stores are there?' → Store | distinct stores
- sales_1_plain.csv: 'Give me the number of sales where units exceeds 27.' → Region | sales count
- sales_2_preamble.xlsx: 'How many sales have units over 30?' → Region: East; sales count: 18.
- sales_2_preamble.xlsx: 'What is the total revenue for West?' → Region | Store | Product | Sale Date | Units | Unit Price | Revenue | Discount
- sales_2_preamble.xlsx: 'Give me the number of sales where units exceeds 30.' → Region: East; sales count: 18.
- sales_3_grouped.xls: 'How many sales have units over 30?' → Region: East; sales count: 22.
- sales_3_grouped.xls: 'Give me the number of sales where units exceeds 30.' → Region | sales count
- timesheets_0_sections.xlsx: 'How many timesheets have total hours over 40.00?' → timesheets: 120; over 40: 1.
- timesheets_0_sections.xlsx: 'How many different employees are there?' → Employee | employees count
- timesheets_0_sections.xlsx: 'Give me the number of timesheets where total hours exceeds 40.00.' → timesheets exceeding 40: 120.
- timesheets_1_european.csv: 'How many timesheets have total hours over 42.00?' → timesheets: 89; over 42 count: 1.
- timesheets_1_european.csv: 'How many different employees are there?' → Employee | employees count
- timesheets_1_european.csv: 'Give me the number of timesheets where total hours exceeds 42.00.' → timesheets exceeding: 89.
- timesheets_2_plain.csv: 'How many timesheets have total hours over 40.00?' → timesheets: 57; over 40: 1.
- timesheets_2_plain.csv: 'Give me the number of timesheets where total hours exceeds 40.00.' → timesheets exceeding: 57; result: 1.
- timesheets_3_preamble.xlsx: 'How many timesheets have total hours over 40.00?' → timesheets: 76; over 40: 1.
- timesheets_3_preamble.xlsx: 'Give me the number of timesheets where total hours exceeds 40.00.' → timesheets exceeding 40: 76; total count: 1.
- stock_0_grouped.xls: 'How many stock lines have closing qty over 364?' → stock lines: 80.
- … and 30 more

## Runtime and memory

- **Machine:** Windows 11, Intel Core i7-12650H (16 GB RAM), NVIDIA RTX 4060 Laptop GPU (8 GB VRAM).
- **Ollama settings:** v0.40.18, `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0`, `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_NUM_PARALLEL=1`, `OLLAMA_NO_CLOUD=1`, `num_ctx=8192`, `num_predict=1024`, `think=false`.
- **Loaded footprint (`ollama ps`):** `2.4 GB` (100% GPU, `8192` context, `llamacpp`).
- **Peak process RAM (Host):** `llama-server` 1,339.6 MB + `ollama` 119.6 MB.
- **Wall-clock time (600 questions):** 2,932.0 s (48.9 min).
