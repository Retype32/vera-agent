# Build Vera from zero: a prompt for a new session

*Vera is the MVP of a future retrieval-augmented (RAG) system; section 2 says how one
grows into the other.*

*Paste everything below the line into a new session that has an empty repository. The
agent reading it has seen none of the earlier work, so everything it needs is here.*

---

You are building **Vera**, a local AI agent that reads **any tabular report** (Excel or
CSV, in whatever layout it was exported), works out what is in it, checks its own
reading against the report itself, and answers questions about it. Every figure in
every answer is computed by code from the report and can be traced back to the file
rows it came from. A language model is used for one thing only: turning a person's
question into a query plan. It never sees the rows and never writes a number.

You start from an **empty repository**. A first version of this system exists in
an earlier prototype repository. You may read it for reference when this prompt is
unclear, but do not copy it wholesale: build each part to this specification, test it,
and improve on it where this prompt says the first version was weak.

Read this whole prompt before writing any code. Then plan, and build in the order of
section 10, one milestone at a time, each finished and verified before the next.

---

## 1. The mission

**Who it is for.** The owner audits cash-centre reports for a living (deposits counted
against what was declared, differences, cashiers, stores, notes by denomination) and
is studying for a Master's in AI. Vera is both a tool they will use and the core of
their thesis. Today every tool they have is hard-coded to one report: it knows the
header is on row 9 and the amount is in column R. When an export changes, the tool
breaks, and a new report means a new tool.

**The promise, in one sentence.** Give Vera any report it has never seen; it finds the
table, tells you what it thinks the columns are and proves its reading against the
report's own totals; then it answers your questions with figures that are computed,
never guessed, and shows you the rows behind each one.

**What makes it an agent, not a script.** It decides how to read a file nobody
described to it. It decides what to compute for a question nobody anticipated. It
checks its own work, takes the checker's objections back and corrects itself. It
decides when to ask instead of answer, and when to say "this report cannot tell you
that". And it remembers what a person confirmed, so the next report of the same kind
needs no questions.

**Where it is going.** Vera is the minimum viable product of a larger retrieval-augmented
system (section 2). Build it so that retrieval can be added behind clean seams later.

**What it must never do.** Give a wrong figure with confidence. A declined question
costs the owner a minute; a wrong figure in an audit costs far more. Every design
choice below follows from that.

## 2. An MVP for a future RAG

The owner's goal is a **retrieval-augmented system**: an assistant that can draw on
every report, procedure and past finding they have and answer from them. That needs
access to company document stores and systems that is **not granted yet**. Vera is the
MVP that can be built now, on one report at a time, and it must be built so that the
RAG grows out of it rather than replacing it.

### Why the MVP does not retrieve text chunks

Classic RAG splits documents into chunks, embeds them, retrieves the chunks nearest a
question and lets a model write an answer from them. For **figures in tables** that
fails in ways that matter, and it will still fail inside the future RAG:

- **Totals need every row.** "Total counted for the month" needs all 4,000 rows, not the
  five nearest chunks. A model adding numbers from retrieved text gets it wrong.
- **Chunks cut tables apart.** A header lands in one chunk and its rows in another; a
  group label printed once applies to rows three chunks later.
- **Models paraphrase numbers.** 1,234.50 becomes "about 1,200" or 1,243.50.
- **Nothing can be checked.** A free-text answer cannot be traced to rows or re-run.

So Vera gives the model a **description** of the report (column names, types, roles,
the listed values of group columns, ranges, relations, what a person said about it)
and asks for a **plan** in a small typed language. Code checks the plan, compiles it to
SQL, runs it, and words the answer from the result. In the future RAG this stays the
way every figure is produced: **retrieval finds which reports and passages are
relevant; checked plans compute the numbers.**

### What the MVP already retrieves

Vera already does retrieval, over **metadata**, never over rows: building the column
card for the model, matching a new report to a reading a person confirmed earlier,
and finding which column or value a word in the question refers to. Name it so in the
thesis; it is the seed of the RAG.

### Seams to build now, so the RAG can be added later

Build these as clean interfaces in the MVP, used by the MVP itself, so that adding
retrieval later is new code behind an existing seam, not a rewrite:

| Seam | In the MVP | In the future RAG |
|---|---|---|
| **Report library** (`library.py`) | every loaded report kept on disk with its profile, layout, fingerprint, date range and title; listed and reloaded at start | the corpus: thousands of reports from the document store, indexed by kind, period, site |
| **Retriever interface** (`retrieve.py`: `find(query, kinds, k) -> [Hit]`, each hit with a source and location) | keyword and exact matching over column names, labels, synonyms, listed values and report titles | adds local embeddings (a small sentence-embedding model run on the CPU) over report descriptions, procedures, past case files and notes, with the same `Hit` shape |
| **Sources and citations** | every answer carries its file, sheet and rows | every answer carries each retrieved passage it used, with document and location, alongside the rows behind each figure |
| **Planner input** | one report's column card | the cards of the reports the retriever picked, so a plan may span reports of one kind ("this week vs last week") |
| **Text answers** | none: the MVP answers only from tables | answers about procedures and notes from retrieved passages, quoted with their source; any number in such an answer still passes the figure checker or comes from a plan |
| **Permissions** | everything local; one user | each document carries who may see it; retrieval filters by the person asking **before** anything reaches a model |

Do not build the embedding index or connectors to company systems in this project
until the owner says access is granted. Do build the library, the retriever interface
with its keyword implementation, and citations, and use them.

## 3. Rules that never bend

1. **Nothing a model writes runs unchecked.** Plans go through the checker before the
   database sees them. There is no path anywhere that executes SQL written by a model,
   or puts a model-written number in front of the person.
2. **Local only, at run time.** Nothing leaves the owner's machine. Exactly one module
   may open a network connection, only to a loopback address (127.0.0.1 or localhost),
   ignoring any proxy set in the environment. A test parses every other source file
   and fails if it imports a networking library.
3. **Building may use the internet** (packages, models for testing) **with made-up data
   only.** Never commit a real report, or names, identifiers, figures or layouts copied
   from one. All test data is generated (section 7.14) or written by hand in the test.
   Keep the employer's systems and real place or person names out of the repository.
4. **A wrong answer is worse than a declined one.** Measure them separately, always.
   When a change trades one for the other, say so and show the numbers.
5. **Every figure is traceable.** An answer that lists rows carries their file row
   numbers. Every answer carries its plan and SQL.
6. **Decimals never pass through floating point** on their way from the file to the
   screen. Keep amounts as exact decimals or as decimal text; format text.
7. **Never claim what did not happen.** If a model could not be run, say the planner is
   untested against a real model. If a step is untried on Windows, say so.

## 4. The owner and the machine

- Runs it on a **Windows PC, 16 GB RAM, no graphics card**. Not a developer: give exact
  commands, explain plainly, ask them to paste back output files.
- Has **Ollama** installed with a small model (about 4B parameters, for example
  `qwen3:4b`), Airplane mode on and `OLLAMA_NO_CLOUD=1`. They can `ollama pull` other
  open models when asked. Assume about 5–10 seconds per model call on their CPU.
- **Privacy over comfort.** No API keys, no hosted models, no telemetry, ever.
- They want a double-click setup (`setup.bat`, then `run_vera.bat`) and a page in the
  browser. `.bat` files must have CRLF line endings.
- **Your build environment** may have no GPU and may not reach ollama.com or
  huggingface.co. Check early (`curl -sSI https://ollama.com`). If a model can be
  installed, run real evaluations there; if not, build and test against stand-ins and
  say clearly that real-model numbers are still owed.

## 5. Architecture

```
report file ─► 1 READ      find the table: header, columns, types, group labels printed
               (Rust)      once, subtotals, grand total, notes. No knowledge of the report.
               2 LOAD      the data rows into DuckDB, each with its file row number (_row)
               (Python)
               3 PROFILE   what each column is (amount, group, identifier, date, flag, text)
               (Python)    and which columns are computed from others
               4 CHECK     do the rows add up to the totals the report prints? do the
               (Python)    relations hold? The report checks the reading.
               ── a person confirms or corrects, once per kind of report; remembered ──

question ────► 5 PLAN      a planner proposes a plan in a small typed language
               (Python)    (rules with no model, or a local model held to a JSON Schema)
               6 VERIFY    the plan is checked against this report's columns and values,
               (Rust)      then compiled to one parameterised SELECT; errors go back to
                           the planner, at most twice
               7 RUN       DuckDB runs the SELECT
               8 ANSWER    worded by code from the result, with the plan, SQL and file
               (Python)    rows on show
               (TypeScript: the page that shows all of this; SQL files: the audit rules)
```

### Four languages, each with a reason

| Language | Directory | Owns | Why there |
|---|---|---|---|
| **Rust** | `core/` | file reading, value recognition, layout detection; plan types, checker, SQL compiler, plan JSON Schema; the "which rows add up to X" search | Must be exact, fast on big files and impossible to bypass from the side that talks to the model. Built as **one binary, JSON in and JSON out**, called as a process. |
| **Python** | `agent/` | loading, profiling, checks, planners, the model client, the agent loop, audit runner, web service, made-up data, evaluation | ML ecosystem, DuckDB, quick iteration. |
| **SQL** | `sql/` | audit rules and checks, one statement per file, `{{name}}` slots for identifiers, named parameters for values | Rules readable by an auditor; testable on their own. |
| **TypeScript** | `ui/` | the page (React + Vite) | Confirm a reading, ask, see the work, audit. |

Each language must earn its place; an examiner will ask. Do not add a fifth.

### Repository layout

```
core/      Cargo.toml, src/{grid,values,layout,plan,solve,lib,main}.rs
agent/     pyproject.toml, vera/{paths,core,store,sqlfiles,report,profile,audit,engine,
           answer,agent,session,server,cli,library,retrieve}.py, vera/planner/, vera/llm/, vera/synth/,
           vera/evals/, tests/
sql/       rules/*.sql, checks/*.sql
ui/        package.json, src/{App.tsx,api.ts,types.ts,format.ts,components/*}
docs/      design.md (decisions log), eval-*.md (measurements)
setup.bat, run_vera.bat, README.md, CLAUDE.md, .github/workflows/ci.yml
work/      (git-ignored) stored profiles, logs, generated samples
```

The core binary's commands:

```
vera-core layout FILE [--sheet NAME] [--out DATA.csv]   → layout JSON; data rows written as CSV
vera-core check        < {"schema", "plan", "limits"}   → {ok, errors, warnings, plan, steps}
vera-core compile      < the same                       → the above plus "compiled"
vera-core plan-schema  < {"schema", "limits"}           → JSON Schema for plans on this report
vera-core solve        < {"items", "target", ...}       → combinations of rows
```

A request that cannot be served at all prints `{"ok": false, "error": "..."}` and exits 2.

## 6. What "done" looks like

The owner downloads the repository, runs `setup.bat` once and `run_vera.bat`, and a
page opens at `http://127.0.0.1:8756`. They drop in a report. Within a few seconds the
page shows: where the table is, every column with what Vera thinks it is, and a green
"all checks pass: the rows add up to what the report prints" (or a red list of what
does not). They correct a label, add "takings" as another word for Revenue, and
confirm. They ask "which store had the most deposits with a difference last week?",
get a short table, open "How I got this" and see the plan, the SQL and a button to show
the rows as they are in the file. They ask about something the report does not hold
and Vera says so. They misspell a store and Vera asks which one they meant. The "Worth
a look" tab lists duplicated rows, amounts far from usual, and a wallet used by two
cashiers, each with its rows. Next week's report of the same kind loads with their
corrections already applied.

## 7. Component specifications

Each part below has its functions, parameters and the tests it must pass. Parameters
are starting values: change them when measurement says so, and record why.

### 7.1 Reading files into a grid (`core/src/grid.rs`)

- Input: `.xlsx .xlsm .xls .xlsb .ods` (use the `calamine` crate) and `.csv .tsv .txt`.
  Anything else: a clear error naming the supported types.
- Output: a rectangular grid of raw cells — `Empty | Text | Num | Date | DateTime | Bool`.
  Nothing is interpreted here. Grid row 0 is file row 1, always (pad if the used range
  starts lower).
- Sheet choice: the one named, else the sheet with the most filled cells.
- Excel cells formatted as dates become dates; durations become numbers; a date at
  midnight is a `Date`, otherwise `DateTime`. Error cells are empty.
- CSV: strip a UTF-8 byte-order mark; if not UTF-8, read as Latin-1. **Sniff the
  delimiter** among `, ; TAB |` (the one that splits most lines into the same number of
  fields, ignoring delimiters inside quotes). **Keep one grid row per file line**, blank
  lines included, so `_row` matches what a person sees in Excel; a quoted field that
  runs over several lines is one record and the extra lines stay as empty rows.
- Tests: semicolon CSV with quoted commas; blank lines keep their place; multi-line
  quoted field; ragged rows squared.

### 7.2 Recognising values written as text (`core/src/values.rs`)

- Numbers: `1,234.50`, `1.234,56`, `12,50` (decimal comma), `1,234` (thousands),
  `€ 79,000` (currency signs `€ $ £` and spaces stripped), `(12.00)` and `15-` (negative),
  `+5`. Record whether the text showed decimals (an `int` column must not swallow `12.00`).
- **Not numbers**: digits with a leading zero (`00123`) or 12 or more digits — those name
  things (seals, references) and must stay text. `12%`, `1.2.3`, `-` are not numbers.
- Dates: `2026-09-16`, `16/09/2026`, `09/16/2026`, `16.09.2026`, `16 Sep 2026`, each with
  an optional time. Two parts both ≤ 12 (`03/04/2026`) are **ambiguous**: settle the
  order per column — if any cell in the column shows day-first (first part > 12), the
  column is day-first; if any shows month-first and none day-first, month-first;
  otherwise assume day-first **and warn**.
- One plain output form: numbers without separators or exponent (at most 6 decimals,
  never `-0`); dates `YYYY-MM-DD`; datetimes `YYYY-MM-DD HH:MM:SS`.
- Tests: each form above, both directions.

### 7.3 Finding the table (`core/src/layout.rs`)

This is the heart of "reads any report". Every decision is a readable rule; no model.

**Header row.** Score each of the first 300 rows that has ≥ 2 filled cells, mostly
text, none over 80 characters. Look at up to 40 non-empty rows below it; a row
"follows" the header if it fills at least 30% of the header's columns (at least 2).
Per column, count number / date / text cells below. Score =
`columns × following rows × (1 + share of typed cells) × consistency²`, where
consistency is how often a column's cells share one kind. Take the **first** row
scoring at least 90% of the best (data rows score like the header; the header comes
first). Report a confidence. No such row → error "no table found".

**Columns.** Every headed column; plus an unheaded column filled on ≥ 30% of data rows
(name it `column_<letter>` and warn). Safe names: lower-case, words joined by `_`,
`%`→`pct`, `#`→`no`, `€`→`eur`, a leading digit gets `n_`, duplicates get `_2`. Keep the
header as written and the source letter.

**Row kinds** below the header:
- **Total**: first cell is text matching a totals label and the row has numbers.
  Grand: `Total`, `Totals`, `Grand Total`, `Report Total`, `Sum` (exact, any case).
  Subtotal: `Subtotal`, or `<group> Total` / `<group> Subtotal`, or `Total <group>` when
  it is the row's only text. **A customer called "Total Produce Ltd" with other text
  in the row is data.** Everything after the grand total is a note.
- **Section**: a single text cell in a wide table, before the data starts (e.g.
  `Store: North`). Sections become a column; if every section label is `Key: Value` with
  the same key, the column is named after the key and holds the values.
- **Data**: at least 2 of the table's columns filled (1 for two-column tables).
- **Note**: anything else (footers, "Printed by …").

**Group labels printed once.** Among the first three columns: a text column empty on
≥ 15% of data rows but filled on the first is filled down if its values match the
groups named by subtotal rows, or if it is the first column (then warn).

**Types per column.** A column is `date`/`datetime` if all non-empty cells (allowing
5% bad) are dates; `int`/`decimal` if numbers; `bool`; else `text`. Cells that do not
fit are left empty and counted; warn with up to three row numbers.

**Also produce:** title and `Key : Value` lines above the header (metadata); per
column non-null count, distinct count, min/max, five samples, `id_like` (whole numbers
of ≥ 5 digits that hardly repeat); per total row its printed numbers by column and,
for a subtotal, the first and last file rows it covers; counts of each row kind; a
**fingerprint** (hash of the column names in order) to recognise the same kind of
report; warnings.

**Output:** the layout JSON, and the data rows as CSV with `_row` (file row) first.

**Tests:** plain table; title + key lines + blank column + group printed once +
subtotals + grand total + footer; section rows; identifiers kept as text and `-`/`n/a`
as empty; month-first and ambiguous dates; name cleaning; "Total Produce Ltd"; no table
→ error; same columns → same fingerprint.

### 7.4 Loading (`agent/vera/store.py`, `report.py`)

- One in-memory DuckDB per session, one table per report named `r_<first 10 hex of the
  file's SHA-256>`. Types: `int`→BIGINT, `decimal`→DECIMAL(18,4) (fall back to DOUBLE
  only if a value has more places, and say so), `date`, `timestamp`, `boolean`,
  `varchar`. Read the core's CSV with explicit types, no auto-detection.
- Identifiers in SQL are only ever names matching `^[a-z_][a-z0-9_]*$`, quoted; refuse
  anything else. Values are always parameters.
- Decimals leave the database as decimal **text** (`"430.5"`), dates as ISO text.

### 7.5 Profiling: what the columns are (`agent/vera/profile.py`)

**Roles**, decided by evidence before names:

| Role | Rule |
|---|---|
| `date` | date or datetime type |
| `flag` | bool type |
| `measure` | a number the report totals, or that takes part in a relation, or any decimal; or a whole number whose name is not identifier-like |
| `id` | a whole number named like an identifier (`id no number ref code seal user account lodgement serial key` …) or `id_like`, that hardly repeats; a text column with ≥ 90% distinct values (short) |
| `dimension` | a group: text or identifier-like number that repeats |
| `text` | long free text with distinct values |

List every value of a `dimension`, `flag` or `id` column with ≤ 60 distinct values,
most frequent first. Give measures their total.

**Relations**, found by trying them on the rows (first 5,000), using values scaled to
exact integers:
- **Equal**: two columns always equal (`counted = notes_counted`).
- **Sum/difference of two**: `c = a + b`. Orient it: if `a` or `b` is named like a
  difference (`diff difference variance discrepancy delta over short net balance …`),
  write it as `diff = c − other`. **Each part must earn its place**: on the rows where
  that part is not zero, the relation must hold on all but at most one in ten, with at
  least 3 such rows. Without this, a nearly-always-zero column "relates" any two nearly
  equal columns. A relation that holds on most but not all rows is kept with its count.
- **Sum of a run**: a column equal to the sum of three or more neighbouring columns (a
  count per note adding up to the total).

**Self-checks** (the report checks the reading):
- For every total row: sum the data rows (all rows for a grand total; the covered rows
  for a subtotal) of each column the row prints; within 0.01 is agreement. A failed
  check names the column, the sum and the printed figure.
- Every relation that holds on every row is a passed check. One that holds on nearly
  every row is **not** a failed check: it describes the column, and its exceptions go to
  the audit as findings.
- If the report prints no totals and no relation is found, say plainly that the reading
  could not be checked against the report itself.

**Remembered readings.** A person may set per column: role, label, other words
(synonyms), a note; and for the report: what one row is ("deposit", "sale") and free
notes. Validate (a text column cannot become an amount). Save under `work/profiles/<fingerprint>.json`.
On loading, apply an exact fingerprint match, else the saved reading whose columns
overlap at least 70% (a report missing one denomination column is the same kind).
Status: `new`, `known`, `confirmed`.

### 7.6 The plan language (`core/src/plan.rs`)

A plan is JSON: `{"steps": [step, …], "answer": "<step id>"}` (answer defaults to the
last step). A step:

| Field | Meaning |
|---|---|
| `id` | short name, `^[a-z_][a-z0-9_]*$`, unique |
| `from` | an earlier step's id; omitted = the report |
| `filter` | all must hold: `{col, op, value}`; ops `eq ne lt le gt ge in between contains starts_with is_null not_null` |
| `group_by` | column names, or `{col, part}` for a date with part `day week month year weekday` (output name `<col>_<part>`) |
| `measures` | `{fn, col?, abs?, filter?, as}`; fn `sum avg min max count count_distinct median`; `abs` measures sizes; `filter` counts or adds only some rows |
| `select` | columns to list (only in a step without `group_by`/`measures`) |
| `compute` | `{as, op: add|sub|mul|div, left, right}` on the step's own output columns or numbers |
| `order_by` | `{by, dir: asc|desc}` |
| `limit` | 1 … max rows |

Limits: at most **6 steps**, at most **500 rows** per result. There is no join, no
subquery, no function call, no table name, no SQL. Unknown fields are refused.

### 7.7 The checker

Rejects, with a code, a location (`steps[0].filter[1]`) and a plain sentence that names
the offending item **and the closest valid ones**:

`bad_shape` (not the language), `no_steps`, `too_many_steps`, `bad_name`,
`duplicate_name`, `unknown_step`, `unknown_column`, `unknown_value` (a listed column does
not hold it: "'Retial' is not a value of 'rule'. Closest: Retail, …"), `bad_value`
(a date not written `YYYY-MM-DD`, a non-number for a number column, `between` without
two values, `in` with 0 or > 200 values), `bad_op` (summing text, `contains` on numbers,
ordering booleans, date parts on non-dates, `abs` on non-numbers),
`select_with_measures`, `bad_limit`, `missing_column`. Warning: `unused_step`.

It also **normalises**: a value is rewritten in the column's own spelling and case
(`"store 2"` → `"Store 2"`), numbers written as text become numbers, and it reports each
step's output columns and types and whether it lists rows or summarises.

Its messages go back to the model verbatim, so write them for a reader who can fix the plan.

### 7.8 The compiler

- One `WITH step_a AS (…), step_b AS (…) SELECT * FROM step_<answer> … LIMIT max+1`.
  Asking for one extra row is how truncation is detected.
- **Every value is a parameter.** Text compares case-insensitively (`lower(col) = lower(?)`).
  A datetime compared with a plain date compares by day.
- A row-listing step on the report always includes `_row`.
- `sum` is `coalesce(sum(x), 0)`; `avg`/`median` rounded to 4 places; division by zero
  is NULL; date parts use `strftime` (ISO week `%G-W%V`) and `dayname`.
- **Deterministic order**: after the requested order, tie-break by group columns or
  `_row`, so the same question always gives the same rows.
- `ne` means "not equal", not "not equal or empty"; state the choice and test it.
- Tests: exact SQL for a grouped ranking; values never appear in SQL text even when
  they contain `'; DROP TABLE`; multi-step plans; date parts; datetime-vs-date.

### 7.9 Plan JSON Schema (`plan-schema`)

Generate, per report, a JSON Schema for plans in which **measure columns are an enum of
this report's column names** and date-part keys an enum of its date columns. Given to
the model's decoder (Ollama's `format`), it makes many invalid plans impossible to
write. The checker still runs on everything.

### 7.10 Planners (`agent/vera/planner/`)

All planners return a `Proposal`: `plan` with a plan, or `cannot_answer` / `clarify`
with a message. They get the question, the report, the last turns, and the checker's
errors on a retry.

**Rule-based baseline** (no model). Reads the question against the profile:
listed values first (longest first, so "Store 3" wins over "store"), then column names,
headers, labels and synonyms; dates (`YYYY-MM-DD`, `DD/MM/YYYY`); comparisons (`over`,
`at least`, `between X and Y`, …) attached to the nearest amount; groups (`by`, `per`,
`each`, `monthly`); "top N"; "which X has the most Y" (X becomes the group); "with a Y"
(Y ≠ 0); aggregates (`how many`, `average`, `largest`, `total`, …); a word right after a
column name is a value of it ("rule Cedar"). **Any word it cannot place ends the
attempt with `cannot_answer`.** It must never guess. Its results are the floor the
model must beat, and a floor of guesses flatters the model.

**Local-model planner.** Prompt = a fixed system message (the plan language, the
reply forms, rules, one worked example) + the **column card** + up to three earlier
turns with their plans + the question (+ the checker's errors on a retry). The column
card lists per column: name, type, role, listed values (up to 40) or a few samples,
range, label and other words, relation note; the report title, row count, what a row
is, the person's notes, and today's date. **No row of the report appears in it** (test
this). The reply is decoded against
`{"action": "plan"|"cannot_answer"|"clarify", "plan": <plan schema>, "message": …}`
at temperature 0, fixed seed, thinking off. Anything that does not parse is
`cannot_answer`.

**Scripted planner** for tests: plays back prepared proposals and records its calls.

### 7.11 The model client (`agent/vera/llm/ollama.py`)

The only networking module. Host from `VERA_OLLAMA_HOST` (default
`http://127.0.0.1:11434`); refuse anything that is not plain `http` to a loopback
address. Use an opener with **no proxy** (environments often set `HTTP_PROXY`). Model
from `VERA_MODEL`. `available()` checks `/api/tags`; `chat(messages, schema)` posts to
`/api/chat`. Planner choice `auto`: the model if available, else the baseline.

### 7.12 The agent loop (`agent/vera/agent.py`)

```
for try in 1..3:                      # at most 2 repairs
    proposal = planner.propose(question, report, history, feedback)
    if not a plan: return it (cannot_answer / clarify)
    run = check + compile + execute
    if run.ok: break
    feedback = run.errors
if still refused:
    an unknown_value error  → "clarify": "'X' is not a value of 'col'. Closest: …  Which did you mean?"
    otherwise               → "cannot_answer" with the checker's reason
```

The `Answer`: status, worded text, result columns (with label and role) and rows,
truncated flag, `source_rows` (file rows when the result lists rows), the plan as it
ran, a trace per step (SQL, parameters, rows, count), every attempt with its errors,
notes. The session keeps the last six answered turns per report for follow-ups.

### 7.13 Wording, audit and "adds up to"

**Wording** (`answer.py`) is code: one result line → a sentence (`Counted: 4,107,835.`),
several → a small table (at most 12 rows and 8 columns shown, the rest said). Amounts get
thousands separators and two decimals; identifiers and group codes are shown as written
(`900103`, not `900,103`). A **figure checker** exists for when a model words an answer:
every number in the text must appear in a result (or the question), else it is
refused. Model wording is optional and off by default; the owner found it slow and
once saw it change what a figure was about.

**Audit rules** (`sql/rules/*.sql`, run by `audit.py`), each knowing nothing about the
report, each finding naming its rows and severity:

| Rule | Finds | Severity |
|---|---|---|
| duplicate rows | rows identical in every column | high |
| repeated entries | rows identical except for their identifier columns (needs ≥ 4 other columns) | medium |
| relation breaks | rows where a relation that holds on nearly every row does not | high |
| outliers | robust z-score `0.6745 (x − median) / MAD` beyond **3.5**, on measures that are not parts of a total or copies of another column; skipped if it flags more than 1 row in 20 | medium |
| outliers by group | the same within a group (≥ 8 rows per group, up to 4 group columns) | low |
| broken pairings | a value of A seen with more than one B where ≥ 90% of A's repeating values (≥ 8 of them) go with exactly one B — a wallet with two cashiers | medium |

**Which rows add up to X** (`core/src/solve.rs`): amounts as exact cents; every
combination of up to 4 rows (default 3) summing to the target within a tolerance; sorted
search with binary search for the last row; caps on the rows searched per size
(all / 20,000 / 1,500 / 250) and on solutions (50), each **said** when hit; fewest rows
first. Test against brute force.

### 7.14 Service and page

**Service** (`server.py`, FastAPI on **127.0.0.1:8756 only**, no docs endpoints):
`POST /api/reports` (upload; 50 MB max; allowed extensions only; filename sanitised),
`GET /api/reports`, `GET /api/reports/{id}`, `POST …/profile` (corrections, remembered),
`POST …/ask`, `GET …/audit`, `GET …/rows?rows=11,12` (at most 200), `POST …/solve`,
`GET /api/health`. Serves the built page at `/`.

**Page** (`ui/`), three tabs per report:
1. **What I read**: where the table is and what was left out; metadata; status (new /
   known / confirmed); the checks, green or red; warnings; a columns table to correct
   role, label and other words; "each row is one …"; Confirm.
2. **Ask**: suggested questions built from the profile; a thread of answers — a figure
   in large type or a table; for declined and clarify, a clear tag and the reason;
   "How I got this" with the plan, each step's SQL and parameters, refused plans and
   their errors, and a button to show the source rows as they are in the file.
3. **Worth a look**: findings with their rows; the "adds up to" search.

Works at phone width; light and dark; amounts right-aligned; formatting done on the
decimal text (test that `9007199254740993.01` keeps every digit).

### 7.15 Made-up reports and the evaluation (`agent/vera/synth`, `agent/vera/evals`)

**Generator.** Six unrelated kinds of report — cash deposits (with per-note columns,
counted, declared, difference), sales, timesheets, stock, a ledger, expense claims —
with invented names only. Each written in five layouts:

| Layout | Shape |
|---|---|
| `plain` | header on row 1, CSV |
| `preamble` | title and `Key : Value` lines above, grand total below, xlsx |
| `grouped` | first column printed once per group, a blank column, subtotals, grand total, footer, legacy `.xls` |
| `sections` | `Group: Name` lines above each group instead of a column, xlsx |
| `european` | semicolons, decimal commas, day-first dates, title lines, CSV |

Each file comes with its truth: header row, columns and types, every cell, and
questions with answers computed in plain Python from the same data, in three tiers:
**direct** (the report's own words), **reworded**, **unanswerable** (a missing measure, a
name not in the report, "who approved this?"). Same seed → same files.

**Evaluation** scores two things separately:
- **Reading**, per layout: header row, column set, types, row count, every cell, own
  checks pass, all right.
- **Answering**, per tier and per kind of report: **right / wrong / declined**. An
  unanswerable question is right only when declined. Grading: a scalar must be the one
  result row; a key must head the result; a table must match every group; a ranking
  must match order and values. Record median and worst seconds per question.

Output a Markdown report (`docs/eval-<planner>.md`) with the seed and sizes, and list
every wrong answer.

**Then go beyond it.** The generator was written by the same hand as the reader, so
its numbers prove the pipeline works, not that it generalises. You must add held-out
data (section 11).

## 8. Targets

| What | Target | How measured |
|---|---|---|
| Reading, generated layouts | 100% of files right in every cell; 100% own checks pass | `vera eval` |
| Reading, held-out layouts (section 11) | ≥ 90% all right; every misread file either fails a self-check or carries a warning | held-out set |
| Baseline planner | **0% wrong**; direct ≥ 95% right; unanswerable 100% declined | `vera eval --planner baseline` |
| Model planner (≈4B, CPU) | direct ≥ 90% right, reworded ≥ 75% right, **wrong ≤ 1%** overall, unanswerable ≥ 95% declined | `vera eval --planner llm` on the PC |
| Speed | reading a 10,000-row file < 3 s; a question < 1 s with the baseline, ≤ 10 s median with the model | timings in the eval |
| Safety | no path from model output to SQL text; no network import outside the client; no row in the model's prompt | tests |

The number of tests is not a target. A test exists to catch a specific way of being wrong.

## 9. Pitfalls (each one happened in the first version)

- **CSV readers skip blank lines**, shifting every row number after them. Keep a row per file line.
- **Delimiter guessing** on European files: sniff, do not assume commas.
- **Excel stores dates as numbers** with a format; durations look like dates. Use the reader's datetime handling.
- **Day/month order** is per column, not per cell.
- **Identifiers look like numbers** (seals, references, user numbers, years). Summing them is nonsense; showing them as `900,103` is wrong. Keep leading-zero and 12+ digit strings as text; give numeric identifiers the `id` or `dimension` role.
- **Nearly-all-zero columns fake relations**: `a = b + zeros` "holds" on most rows. Demand evidence from every part.
- **A customer named "Total …"** is not a totals row.
- **The first column printed once per group** looks like missing data.
- **Section-label lines** look like notes after the data starts; only lines before the first data row lead groups.
- **Floats**: `0.1 + 0.2`. Keep decimals exact to the screen.
- **`ne` and NULL** in SQL: decide and test.
- **Values in SQL text**: never. Parameters only.
- **Proxies**: a loopback client that honours `HTTP_PROXY` sends the question to the proxy.
- **Long answers**: a 23-column table is unreadable; cap shown columns, keep the full result for the table view.
- **The baseline guessing** when it half-understands: unplaced words must end the attempt.
- **Evaluation flattery**: questions written next to the code they test; say so in every report of numbers.
- **Windows**: `.bat` needs CRLF; paths with spaces; the owner's Python may lack packages — the launcher must use the project's own environment.
- **Claims**: do not report a model's accuracy from a stand-in. Do not say "works on Windows" until CI or the owner ran it.

## 10. Order of work

Build in this order. Each milestone ends with its checks green, a commit, a push, and a
dated entry in `docs/design.md`.

| # | Milestone | Done when |
|---|---|---|
| M0 | Repo skeleton, `.gitignore`, `CLAUDE.md`, CI on Linux and Windows running each language's checks | CI green on an empty build |
| M1 | Core: grid, values, layout; `vera-core layout`. Python: the generator (layouts and truth) and the reading half of the evaluation | 100% reading on generated files; Rust tests for every rule in 7.1–7.3 |
| M2 | Loading, profiling, relations, self-checks, remembered readings; `vera read FILE` | checks pass on every generated file; a broken total is reported; corrections survive a reload |
| M3 | Plan language, checker, compiler, plan schema; `check`, `compile`, `plan-schema` | every error code tested; hostile plans refused; values never in SQL |
| M4 | Baseline planner, agent loop with repair, wording; `vera ask`, `vera chat`; the answering half of the evaluation | baseline 0% wrong; eval report written |
| M5 | Audit rules and the adds-up-to search; `vera audit` | each rule finds a planted case and stays quiet on a clean report |
| M6 | Service and page; `vera serve`; `setup.bat`, `run_vera.bat`; a Windows bundle from CI (core `.exe` + built page) | page driven end to end in a headless browser, screenshots checked at desktop and phone width |
| M6b | Report library and retriever interface (keyword implementation) and citations, used by the planners (section 2) | reports survive a restart; a question names a report and the right one is used; every answer cites file, sheet and rows |
| M7 | Model client and model planner; tests against a stand-in server; then a **real** model evaluation | `docs/eval-llm.md` from a real model, or a clear note that it is owed and the exact command for the owner |
| M8 | Thesis work: section 11 | each item with its own measurement |

## 11. Thesis framing and the work after M7

**Research questions.**
1. How reliably can the layout of an unseen tabular report be recovered without a
   model, and how much of the remaining error does self-checking catch before an answer
   is given?
2. When a small local model writes a **checked plan** instead of an answer or free SQL,
   how do right / wrong / declined compare with (a) the rule baseline, (b) the same model
   writing SQL, (c) the same model answering directly from the table as text?
3. How many invalid or wrong plans does checker feedback recover, at what cost in time?
4. What does each stage cost on a 16 GB machine without a GPU?
5. Toward the RAG: when retrieval picks which reports and passages to use, how often does
   it pick the right ones, and how do retrieval errors show up in the answers?

The claim to test: verification moves errors from **wrong** to **declined**, and for
audit work that matters more than raw coverage.

**After M7, in order:**
1. **Comparison arms** (b) and (c) above, same questions, same grading.
2. **Held-out data**: report layouts and questions written without looking at the
   code — redrawn real-shaped exports with made-up values, two-row headers, several
   tables per sheet, merged cells — plus an adapted public table question-answering set
   (e.g. WikiTableQuestions or TAT-QA, licences permitting) graded the same way.
3. **Investigations**: a loop in which the agent reads its own result and chooses the
   next plan ("why are we €50 short on the 16th?": find deposits off by 50, check
   cashiers, search combinations), with a step budget, ending in a case file where each
   claim links to rows.
4. **Reading**: two-row headers, several tables on a sheet, tables without a header, PDF tables.
5. **Questions across reports** through the library: plans over several reports of one
   kind ("this week against last week"), with each report cited.
6. **Toward the RAG, once access is granted**: local embeddings behind the retriever
   interface; procedures, notes and past case files as retrievable text; permission
   filtering before retrieval; measure retrieval (did it pick the right reports and
   passages?) separately from answering.
7. **Model help in profiling**: the model proposes labels and other words for columns;
   a person confirms; measure whether it improves reworded-question accuracy.

**Honest reporting.** Every number carries its data set, seed, model, machine and date.
Report wrong and declined separately. Say what the data was written alongside.

## 12. Working rules

- Plan first; build in small verified steps; commit often with clear messages; push.
  End commit messages with the attribution lines your session's instructions give you,
  and do not name the coding assistant's model in code, commits or docs.
- Before every push: `cargo test && cargo clippy --all-targets -- -D warnings`;
  `ruff check . && pytest -q`; `npm run typecheck && npm test && npm run build`.
  Rebuild the core before Python tests after any change under `core/`.
- Every module opens with a short docstring saying what it is for and why.
- Messages a person or a model reads are plain sentences that name the offending item
  and the closest valid ones.
- A new layout gets a generator variant **before** the code that reads it, so it is measured.
- Record each decision in `docs/design.md` with its date, reason and evidence.
- Tests are offline and deterministic: real-model runs are separate evaluation commands.
- Explain to the owner in plain words; tell them exactly what to run and what to paste back.
- Ask only when blocked on something only the owner can decide. Otherwise decide, record why, and carry on.
