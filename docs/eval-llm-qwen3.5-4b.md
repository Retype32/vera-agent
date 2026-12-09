# Vera evaluation — planner `llm:qwen3.5:4b`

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
| in the report's own words | 336 | 80.4% | 3.3% | 16.4% |
| reworded | 192 | 80.7% | 13.5% | 5.7% |
| not answerable from the report | 72 | 100.0% | 0.0% | 0.0% |

| outcome | count | share |
|---|---|---|
| right | 497 | 82.8% |
| wrong_plan | 37 | 6.2% |
| declined_answerable | 1 | 0.2% |
| invalid | 65 | 10.8% |

| kind of report | asked | right | wrong | declined |
|---|---|---|---|---|
| deposits | 100 | 76.0% | 8.0% | 16.0% |
| sales | 100 | 82.0% | 7.0% | 11.0% |
| timesheets | 100 | 82.0% | 10.0% | 8.0% |
| stock | 100 | 88.0% | 1.0% | 11.0% |
| ledger | 100 | 79.0% | 7.0% | 14.0% |
| expenses (held out) | 100 | 90.0% | 4.0% | 6.0% |

Median time per question: 4.32 s (slowest 59.16 s).
Model details: repaired: 277; median prompt tokens: 2111; median output tokens: 114.

Wrong answers:

- deposits_0_plain.csv: 'How many different locations are there?' → Location
- deposits_0_plain.csv: 'What is the total counted last month?' → total counted: 70,700.00.
- deposits_0_plain.csv: 'Where is counted greatest, looking at each rule?' → Rule: Retail; Counted: 3,125.00.
- deposits_1_preamble.xlsx: 'What is the total counted last month?' → total counted: 129,140.
- deposits_2_grouped.xls: 'How many different locations are there?' → Location
- deposits_2_grouped.xls: 'What is the total counted last month?' → total counted: 58,220.
- deposits_3_sections.xlsx: 'What is the total counted last month?' → total counted: 206,320.
- deposits_3_sections.xlsx: 'Where is counted greatest, looking at each rule?' → Rule: Night Safe; Counted: 3,620.
- sales_0_european.csv: 'What is the total revenue last month?' → Region | Store | Product | Sale Date | Units | Unit Price | Revenue | Discount
- sales_1_plain.csv: 'Give me the number of sales where units exceeds 27.' → Sale Date
- sales_1_plain.csv: 'What is the total revenue last month?' → total revenue: 31,250.90.
- sales_2_preamble.xlsx: 'How many sales have units over 30?' → Sale Date
- sales_2_preamble.xlsx: 'What is the total revenue last month?' → total revenue: 45,558.70.
- sales_3_grouped.xls: 'Give me the number of sales where units exceeds 30.' → Sale Date
- sales_3_grouped.xls: 'What is the total revenue last month?' → total revenue: 59,866.64.
- timesheets_0_sections.xlsx: 'How many timesheets have total hours over 40.00?' → Total Hours
- timesheets_0_sections.xlsx: 'What is the total gross pay last month?' → total gross pay: 103,221.14.
- timesheets_1_european.csv: 'What is the total gross pay last month?' → total gross pay: 70,651.67.
- timesheets_1_european.csv: 'Where is gross pay greatest, looking at each department?' → Department: Stores; Gross Pay: 1,378.61.
- timesheets_2_plain.csv: 'How many timesheets have total hours over 40.00?' → Total Hours
- timesheets_2_plain.csv: 'What is the total gross pay last month?' → total gross pay: 42,548.27.
- timesheets_2_plain.csv: 'Where is gross pay greatest, looking at each department?' → Department: Front Desk; Gross Pay: 1,402.56.
- timesheets_3_preamble.xlsx: 'How many timesheets have total hours over 40.00?' → Total Hours
- timesheets_3_preamble.xlsx: 'What is the total gross pay last month?' → total gross pay: 62,096.34.
- timesheets_3_preamble.xlsx: 'Where is gross pay greatest, looking at each department?' → Department: Stores; Gross Pay: 1,342.08.
- stock_2_european.csv: 'What is the total stock value last month?' → total stock value: 83,108.91.
- ledger_0_preamble.xlsx: 'What are the total amount and total fee?' → total fee: 123.50.
- ledger_0_preamble.xlsx: 'Where is amount greatest, looking at each account?' → Account: Marlowe Cross Account; max amount: 3,942.28.
- ledger_1_grouped.xls: 'What are the total amount and total fee?' → total fee: 105.00.
- ledger_1_grouped.xls: 'Where is amount greatest, looking at each account?' → Account: Garroway Account; max amount: 3,968.05.
- … and 7 more

## Runtime and memory

- **Machine:** Windows 11, Intel Core i7-12650H (16 GB RAM), NVIDIA RTX 4060 Laptop GPU (8 GB VRAM).
- **Ollama settings:** v0.40.18, `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0`, `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_NUM_PARALLEL=1`, `OLLAMA_NO_CLOUD=1`, `num_ctx=8192`, `num_predict=1024`, `think=false`.
- **Loaded footprint (`ollama ps`):** `3.2 GB` (100% GPU, `8192` context, `llamacpp`).
- **Peak process RAM (Host):** `llama-server` 1,655.0 MB + `ollama` 119.6 MB.
- **Wall-clock time (600 questions):** 2,597.3 s (43.3 min).
