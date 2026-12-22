# Vera: design and thesis plan

## The problem

Tools that answer questions about business reports are written for one report: a parser
knows which row the header is on and which column holds the amount. Change the export
and the tool breaks. Language models can read anything, but when they are asked for
figures directly they make some up, and on private data they cannot be sent to a hosted
service at all.

Vera's position: let the model do the one thing only it can do — understand a question —
and let nothing it writes become a figure, an SQL statement or a fact without being
checked by code first.

## Where it is going

The engine is meant to be used from more than one place: its own page, a command line, and an
assistant through the connector. Retrieval decides which report to use; checked plans
compute the figures, whoever asks.

## Research questions

1. **Reading.** How reliably can the layout of an unseen tabular report be recovered with
   no model at all, and how much of the remaining error does self-checking against the
   report's own totals and internal arithmetic catch before a wrong answer is given?
2. **Planning.** When a small local model (CPU only, about 4B parameters) writes a plan in
   a constrained, typed language instead of an answer or free SQL, how do coverage, the
   wrong-answer rate and the declined rate compare with (a) a rule-based planner,
   (b) the same model writing SQL, (c) the same model answering directly from the table?
3. **Repair.** How many wrong or invalid plans does checker feedback recover, and at what
   cost in time?
4. **Cost.** What does each stage cost in seconds on a 16 GB machine without a GPU?

The claim to test is that verification moves errors from "wrong" to "declined", and that
this matters more for audit work than raw coverage does.

## What exists

| Stage | Where | State |
|---|---|---|
| Read any layout | `core/src/layout.rs`, `grid.rs`, `values.rs` | built, 120/120 on made-up layouts, 144/144 on harder ones (deep, year and Greek headings, two tables on a sheet); 10/10 on held-out domains; 783 of 831 real published tables give a table |
| Roles and relations | `agent/vera/profile.py` | built; finds `a = b − c`, `a = b + c`, sums of runs, equal columns |
| Self-check | `profile.check_totals`, relations | built |
| Remember confirmed readings | `profile.remember / recall` | built; matches by columns, tolerates a missing column |
| Plan language, checker, compiler | `core/src/plan.rs` | built; per-report JSON Schema + parameterised DuckDB SQL |
| Rule-based planner | `agent/vera/planner/baseline.py` | built; declines what it does not understand (`0.0%` wrong) |
| Local-model planner | `agent/vera/planner/llm.py`, `llm/ollama.py` | built; calendar-anchored prompt, 5 few-shot examples, 4 Qwen models benchmarked (`qwen3.5:4b` leads) |
| Agent loop with repair | `agent/vera/agent.py` | built; configurable `max_repairs` |
| Bounded investigations | `agent/vera/investigate.py` | built; 1–6 verified steps → auditable `CaseFile`, CLI + HTTP + UI |
| Audit rules | `sql/rules/`, `agent/vera/audit.py` | built: identical rows, repeated entries, relation breaks, outliers, broken pairings |
| Rows that add up to a figure | `core/src/solve.rs` | built |
| Web page | `ui/` | built: Reading, Ask, Investigate, Audit, and Library (Hybrid RAG) tabs |
| Every sheet of a workbook | `core/src/grid.rs` (`sheets`), `agent/vera/memory.py` | built; sheets with no table are passed over |
| Categories | `agent/vera/categorize.py` | built; six of six made-up kinds placed right |
| Manager's brief | `agent/vera/insights.py` | built: headline, breakdowns with A/B/C classes, trend, exceptions, checks, attention |
| Memory & Hybrid RAG retrieval | `agent/vera/memory.py`, `retrieve.py` | built: single DuckDB file, SQL TF-IDF + Jaro-Winkler, `mem_embeddings` (`HashEmbedder` / `OllamaEmbedder`), RRF fusion; see [memory.md](memory.md) |
| Two versions of a report | `agent/vera/compare.py` | built; 100/100 made-up pairs with planted edits; CLI, HTTP, page |
| Rows or things | `agent/vera/counting.py` | built; asks back when a count could mean units |
| Names and numbers of the question | `agent/vera/coverage.py` | built; what the plan leaves out is sent back, then declined |
| Totals among the rows | `agent/vera/totals.py` | built; found by arithmetic or by name, kept out of sums and rankings |
| Figures beside the right name | `answer.misplaced_figures` | built; a sieve for English word order |
| Connector for assistants | `connector/` | built; five tools over MCP, separate package; see [connector.md](connector.md) |
| Real tables, others' questions | `agent/vera/evals/hitbench.py` | built; RealHiTBench, fetched at run time |
| Folders that run without setup | `scripts/package_*.py`, `release.yml` | built; Windows and Linux used unpacked in CI on every push, macOS at release and not yet tried on a Mac |
| Docker quickstart | `Dockerfile`, `.dockerignore`, `docker-compose.yml` | built: multi-stage image + loopback-bound Compose (`127.0.0.1:8756`) |
| Made-up data, ablations & evals | `agent/vera/synth`, `agent/vera/evals/` | built: synthetic 600Q, ablation arms (`eval-compare`), 100Q held-out + WTQ (`eval-public`), retrieval R@k (`eval-retrieval`) |

## The plan language

A plan is JSON: a list of steps. A step filters, then either groups and measures or
selects columns, may compute a column from two others, sorts and limits. A step reads
the report or an earlier step. There is no join, no subquery, no function call and no
way to name a table.

```json
{"steps": [
  {"id": "per_store", "group_by": ["store"],
   "measures": [{"fn": "count", "as": "deposits"},
                {"fn": "count", "filter": [{"col": "diff", "op": "ne", "value": 0}], "as": "off"}],
   "compute": [{"as": "rate", "op": "div", "left": "off", "right": "deposits"}]},
  {"id": "worst", "from": "per_store", "order_by": [{"by": "rate", "dir": "desc"}], "limit": 3}
]}
```

The checker (`vera-core check`) refuses a plan that names a missing column, compares a
date with text, adds up a text column, names a value a listed column does not hold, or
asks for more rows than the limit. It also refuses plans that would run but cannot mean
what was asked: dividing or subtracting a figure by itself, and conditions no row can meet. Its messages are written to be handed back to the
model. The compiler emits one `WITH … SELECT` whose values are all parameters.

The JSON Schema for plans is generated per report with that report's column names as
the only allowed names (`vera-core plan-schema`), so a decoder that enforces the schema
cannot emit a plan about a column that is not there.

## Decisions

* **Rules read the layout; the model does not.** Layout recovery is deterministic so that
  it can be tested cell by cell and so that the same file always reads the same way. The
  model's place in reading is later and optional: proposing labels and other words for
  columns, which a person confirms.
* **Evidence over names.** A column is an amount because the report totals it or because
  it takes part in arithmetic with other columns, not because of what it is called. Names
  are only used to orient a relation (`a = b + c` is read as `c = a − b` when `c` is named
  like a difference) and to recognise identifiers.
* **A relation that holds on nearly every row is a finding, not a failure.** It still
  describes the column; the rows where it fails go to the audit.
* **The baseline declines rather than guesses.** Any word it cannot place ends the attempt.
  Its numbers are the floor a model must beat, and a floor made of guesses would flatter
  the model.
* **The core is a separate program.** Python calls it as a process with JSON in and out.
  One process per call costs a few milliseconds and keeps the boundary plain: the checker
  cannot be monkey-patched from the side that talks to the model.
* **Decimals travel as text.** Amounts go from DuckDB to the page as decimal strings and
  are formatted without passing through a float.

* **One memory file, no server, no extension.** Reports, catalogue and word index live in
  one DuckDB file. DuckDB's full-text extension would need a download on a machine that may
  be offline, so the index is a plain table of terms scored in SQL (rarer words count for
  more, near spellings by Jaro-Winkler). Embeddings wait until a measurement shows words
  are not enough.
* **Work once, read many times.** Layout, profile, categories and brief are worked out when
  a file is remembered and stored; asking again costs milliseconds. A file is known by its
  bytes, so the same file is never read twice.
* **A manager's question is answered from fixed facts, not a plan.** "How are we doing?"
  names no figure; the planner would rightly decline it. The brief answers it with fixed
  queries worded by code. The intent patterns are narrow, and a test holds that no
  question in the evaluation set is taken for a managerial one, so the planner's
  right / wrong / declined counts are unchanged (eval rerun, same table).
* **Categories are labels, not evidence.** Column names decide a category where the data
  cannot (a person or a place); every category carries its reasons and none enters a
  figure. Prices and rates are never added up in a brief.
* **Part months are not compared.** A month the data starts late in or stops early in
  looks like a fall; it is shown and left out of every comparison.
* **Modifiers and extra columns are either placed or declined.** Negation, time and
  comparison words stay out of the baseline's stop-word list and are claimed only by the
  rules that handle them (value exclusions such as "not" or "excluding", date-part
  groupings such as "per month", and numeric bounds), while coordinated groups and
  measures become multi-column plans and any column mention left without a place ends the
  attempt. A ranked step that stops at `limit` checks for ties at the cutoff figure and
  notes how many other rows or groups share it.
* **Explicit context limit and locked train/test split.** Ollama requests set
  `num_ctx = 8192` (configurable via `VERA_NUM_CTX`), `num_predict = 1024`
  (`VERA_NUM_PREDICT`), `keep_alive = "10m"`, and optional `VERA_NUM_THREAD`, preventing
  silent prompt truncation and runaway JSON-schema repetition loops (the first `qwen3:1.7b`
  run generated >12,000 tokens until timing out at 300 s before `num_predict` was capped)
  while staying within an 8 GB RAM budget; token counts and timings are captured per call.
  Evaluation locks seed 7 as the permanent test set, reserves seeds 100–599 for
  training/example generation, holds out the `expenses` family to measure schema
  generalisation, and logs per-question JSONL with finer grades (`right`, `wrong_plan`,
  `declined_answerable`, `invalid`).
* **Default local model (`qwen3.5:4b`) as fallback behind rules.** Measured on locked seed 7
  (600 questions, RTX 4060 Laptop GPU, 8k ctx, `q8_0` KV cache):

  | planner / model | loaded size | right | wrong | declined | unanswerable right | held-out `expenses` | repaired | median s/q |
  |---|---:|---:|---:|---:|---:|---:|---:|---:|
  | `baseline` (rules) | 0 GB | 92.7% | 0.0% | 7.3% | 100.0% | 92.0% | 0 | 0.01 s |
  | `qwen3.5:4b` | 3.2 GB | 82.8% | 6.2% | 11.0% | 100.0% | 90.0% | 277 | 4.32 s |
  | `qwen3:4b` | 3.3 GB | 73.8% | 16.8% | 9.3% | 84.7% | 67.0% | 66 | 2.75 s |
  | `qwen3:1.7b` | 1.8 GB | 24.3% | 35.7% | 40.0% | 80.6% | 23.0% | 204 | 4.09 s |
  | `qwen3.5:2b` | 2.4 GB | 16.0% | 10.0% | 74.0% | 100.0% | 17.0% | 7 | 5.27 s |

  `qwen3.5:4b` wins on every accuracy and memory metric among the 4B candidates (and already
  beats `baseline` on reworded questions, 80.7% vs 77.1%, with 277 plans rescued by checker
  repair), so `VERA_MODEL` defaults to `qwen3.5:4b`. Because every zero-shot model still has
  `wrong > 0` (mostly relative dates such as "last month" and group-max paraphrases),
  `--planner auto` runs `BaselinePlanner` first (0% wrong, ~10 ms) and falls back to
  `qwen3.5:4b` only when the rules decline.
* **Deterministic quantitative summaries with cell evidence.** A generated sentence
  can reuse a correct number while attaching it to the wrong entity, metric or period.
  The query-answer path therefore renders computed cells directly, with `Answer.claims`
  retaining the checked step ID, zero-based result-row index, metric, raw value and
  companion values from the same row. The UI presents these under “How I got this”.
  This deliberately trades free-form numeric wording for traceability and avoids a second
  model call. The planner still may select the wrong query; narrative follow-ups and
  investigations retain weaker numeric membership checks and must not be described as fully grounded.
* **Strict, versioned evaluation (`strict-v2`).** Evaluate complete answer shapes,
  exact named metrics for extreme values, one-to-one table/WTQ answers, and deliberate
  abstentions. Read failures remain in the denominator; comparative logs identify
  scorer version and question-set fingerprint. The historical metrics are preserved
  rather than silently mixed with the new scoring method. See [methodology](evaluation-methodology.md).
* **Independent retrieval benchmark (retrieval-v2).** Build gold labels from synthetic workbook
  family and cell membership, distinguish hit rate from recall, use the actual routing candidate budget,
  and record seed, relevance-set fingerprint and per-query ranks. Report-level RRF gives each report
  one vote per backend; retain the existing router until a neural embedding study and actual
  routing/clarification evaluation support a change.
* **Local security boundary.** Only plain HTTP loopback model origins are permitted, with redirects and
  proxies disabled. Exact installed tags and model digests help reproduce ablations. The browser API
  refuses nonlocal Host and cross-origin requests. The weak direct-SQL arm is benchmark-only and uses
  a resource-bounded single-table copy, not the report store. These are defence-in-depth controls,
  not a secure multitenant deployment or a guarantee of immunity to prompt injection.
* **Metadata-only telemetry by default.** Each recorded `Session.ask` or `Memory.ask` turn appends
  operational counters/timing to `work/logs/metrics.jsonl`. `vera metrics` aggregates status,
  checker failures and latency. Full traces (`VERA_CONVERSATION_LOG=full` or custom path) can
  contain sensitive content, so they are opt-in. `off` disables logging. Synthetic evals still
  use separate logs; old full conversation log files are not automatically deleted.
* **Conversational Analyst voice with grouped findings and thread-aware figure checking.**
  Query planning stays deterministic (`temperature = 0`, strict JSON schema), while report
  walkthroughs and conversational follow-ups (*"What do you see on this report?"*,
  *"Can you explain it more?"*, *"Why does that matter?"*) run through a dedicated
  conversational analyst voice (`temperature = 0.4`, Markdown rendered safely in the UI).
  Audit findings are grouped by rule so repeated rationales appear once, and `check_figures`
  validates against both the current verified dossier and prior verified turns in the
  thread — accepting accurate human shorthands (`€289k`, `60%`) while rejecting figures that do not match the permitted numeric set, with one automatic retry before falling back to structured code wording.
* **Calendar-anchored schema cards and schema-agnostic few-shot prompts.** `LLMPlanner`
  appends exact ISO calendar bounds (`_calendar_context`) for relative date resolution
  (`this month`, `last month`, `last year`) and pairs strict per-report JSON Schema
  constraints with five domain-independent few-shot examples targeting filtered counts,
  distinct counts, group-sum rankings, multi-measure queries, and relative dates (`evals`
  also pins `FallbackPlanner`'s clock to `SYNTH_TODAY`).
* **Controlled ablation arms confined strictly to evaluation (`agent/vera/evals/arms.py`).**
  `vera eval` and `vera eval-public` support four comparison arms (`plan`, `plan-no-repair`,
  `direct-sql`, `direct-answer`) alongside `vera eval-compare` to measure how verified
  planning and checker repair affect coverage, wrong-answer rates, and latency. Both
  `direct-sql` (read-only `SELECT`/`WITH` on disposable stores) and `direct-answer` live
  strictly inside `vera.evals.arms` and are never exposed in production `Agent`, `Session`,
  CLI, or HTTP endpoints.
* **Domain-independent held-out evaluation and WikiTableQuestions loader.** `vera eval-public`
  benchmarks Vera's deterministic reading and answering across 10 unseen domains (100
  questions spanning direct, reworded, and unanswerable tiers) plus optional local
  WikiTableQuestions TSV splits (`--wtq-dir`), isolating generalisation from the six synthetic
  report families.
* **Hybrid RAG retrieval behind a swappable `Embedder` interface.** `agent/vera/memory.py`
  fuses SQL TF-IDF + Jaro-Winkler lexical scoring with dense cosine vectors stored in DuckDB
  `mem_embeddings` using Reciprocal Rank Fusion (`rrf_fuse`, `RRF_K = 60`,
  `MIN_DENSE_COSINE = 0.17`). Offline `HashEmbedder` (`dim = 512`) is the zero-download
  default; loopback-only `OllamaEmbedder` (`nomic-embed-text`) plugs into the same `Embedder`
  protocol via `VERA_EMBEDDER=ollama|auto` while preserving the AST-enforced single-module
  network boundary.
* **Bounded multi-step investigations with figure-checked conclusions.**
  `agent/vera/investigate.py` executes 1–6 steps of plan → inspect verified rows →
  follow-up and emits an auditable `CaseFile` linking each claim to its checked plan,
  parameterised SQL, and source file rows. When driven by a local model, any synthesised
  conclusion is validated by `answer.check_figures` against verified step outputs and falls
  back to deterministic code synthesis on mismatch.

* **A header may take two rows; its names are joined.** "Q1" over "Sales" becomes "Q1 Sales".
  Read as one row, the names repeated, and "total sales" answered with the first quarter
  alone. The row above or below the header is taken in only on evidence: it tells repeated
  names apart, or names columns the header leaves blank. The reading says when it did so.
* **Each table on a sheet is a report of its own.** Mixed tables gave wrong counts with no
  warning. Refusing them came first; now they are split where a blank band or a new header
  marks the edge, and each has its own checks. Asked for "the" table of such a sheet, Vera
  lists them and lets the person choose.
* **A name two amounts share is asked about.** Picking the first one gives part of a total
  that looks like the whole. This moves answers from wrong to declined, on purpose.
* **The checker looks for nonsense as well as mistakes.** A local model filtered to cancelled
  orders and then divided that count by itself: valid, and always 1. Such plans now go back
  with the way to repair them. This covers patterns seen or provable from the plan alone; it
  does not show that a plan answers the question.
* **Every answer says how the question was read.** The line is built from the plan that ran
  (`agent/vera/restate.py`), never by the model, so a person can see "number of orders" when
  they meant units.

* **Two versions are matched by a name, or not at all.** Rows matched by position, or by a key
  that repeats, give a story that adds up and is false. A key is chosen by the code only
  when it names every row once in both files and most rows find their partner; otherwise the
  person is asked. The parts must add up exactly to the change in the total before anything
  is shown.
* **"How many gadgets?" is asked back when there are units.** This check is on the plan, so it
  holds for the rules and the model alike. It costs a question to the person in cases
  where the count of rows was meant.
* **A total among the rows is not ranked or added.** Real tables print "England" in the column
  of its regions. A row that equals the sum of its neighbours is left out of rankings, and out
  of sums when its parts are all there, with a note naming it. When only its name says it
  is a total, the person is asked. Asking for that row by name still works.
* **A file may not ask for more than 25 million cells.** A 1.4 KB workbook with one cell in each
  far corner asked for 549 GB. Sheets are now measured cell by cell before they are laid out,
  and one that is too large is refused with its size and the likely cause. A workbook that
  unpacks to more than 1 GB is refused too; it is counted by unpacking, not by the size it states.
* **A quote that never closes is an error.** Read as one long field, it made every later row
  vanish without a word. An inch mark inside a field (`19" screen`) opens nothing.
* **A report that contradicts itself says so beside every answer,** not only on the page: an
  answer read by an assistant or a script carries the same warning.
* **Shares are given only of a whole.** "28% of the total shown" was printed for averages and for
  the top few of a ranking, where it means nothing.
* **A valid plan must also be about the question.** The checker proves that a plan can run, not
  that it answers what was asked. Every quoted phrase, name, code and number in the question must
  now appear in the plan, its result or the report's title; if not, the planner is told which one
  is missing, and after the last try the question is declined by that name. The same step refuses
  a plan with a part its answer never uses, a ranking whose names are amounts, and a winner whose
  name is blank. Some right answers are lost this way, which is the trade Vera makes.
* **No matching rows is a decline.** "Nothing matches" after a misread question reads like a
  finding. Grouped answers without rows now say what was looked for and count as declined.
* **A figure must stand beside its own name.** `check_figures` asks whether a number exists;
  `misplaced_figures` asks whose it is. It goes by English word order, so a sentence it
  cannot follow may be sent back needlessly, which costs a retry and never a wrong figure.
* **The plan format demands a column for every measure but a count.** On real tables a small
  model left it out and repeated the mistake after being told. A constraint on the decoder
  is worth more than a message. A forced choice of column could turn some declined answers
  into wrong ones, which is why wrong answers on real tables are counted apart.
* **The connector is a package of its own.** Vera's promise is that nothing leaves the
  computer; what a tool returns does. Apart, the promise holds for everyone who does not
  install it. It takes plans and no free text or SQL, returns no rows unless told to, and
  returns nothing it could not first write to its log.
* **The connector declines groups that are mostly single rows.** Grouping by depot and day, with
  every amount added up, is a list of rows by another name. The rule looks at the groups, not
  the wording, so a table with one row per region and year is declined too unless rows are
  allowed. On 412 plans for the made-up questions it declined none that ran before.
* **The real-table benchmark is scored by value, without a judge model.** The dataset's own
  score uses a hosted model. Ours needs nothing but the files, is the same every time, and
  is stricter on extra rows. It is not comparable with published scores.
* **The page says what a check proved, and no more.** Columns that agree with each other do not
  show that every row was read; only a total printed in the report does. An investigation that
  had to choose the amount itself says so, because its steps always find something to run.

* **The question's names are looked up before the model plans.** On real tables the commonest
  cause of a decline was that the model never saw the name: the card lists a few values per
  column, and long headings are shortened. `links.py` searches every text value and heading for
  the names in the question and hands the model what it found. It is a hint, not an instruction,
  and the plan is checked as before. When every name was found and the model still declines, it
  is asked once more.
* **A dash is not a zero, and not a word either.** "-", "..", "n/a" or "[no data]" in a column of
  figures used to turn the whole column into text. They are read as blanks, and the report says
  how many there were.
* **Rows with one name under different parts of a table are not added up.** A plan that names
  only "Median" on a sheet with twelve of them is asked back, because nothing in it says which.
  The same goes for headings: "decisions" under "Low", "Medium" and "High" are three columns, and
  the question has to choose. Offered 71 logged plans whose grade was known, the checks written this
  round stopped 12 of 32 wrong answers and none of 39 right ones. They were written on those questions.
* **A printed total stands for its groups.** When a sum would mix a row called TOTAL with the rows
  it adds up, the figure is read from that row and the answer says so. An average is still asked back.
* **Half an answer is sent back.** Two figures where a sum, a difference or a ratio was asked for,
  a total where an average was asked for, a count of rows where the report prints the number: each
  has its own message to the model. "Which is higher?" is finished by code from the two figures,
  in the report's own names.
* **Figures from separate steps are joined by code.** A step reads one table, so a model that
  works out two figures in two steps cannot subtract them in a third. On real tables this was the
  commonest decline left after the name lookup. `join.py` writes the same figures as one step,
  each with its own filter, and the checker sees the result like any other plan.
* **A year printed once heads the rows under it.** Years in the first column are filled down like
  names, and only there, because in another column a number like 2000 may be an amount. The layout
  is measured as `year_blocks`.
* **The whole is also looked for among the rows a question picks out.** A table may list its years
  first and every quarter after them. The year is then nowhere near its parts. When one of at least
  four chosen rows is exactly the sum of the others, and has a blank where they have a name or
  is 1,000 or more, it is read alone or left out of its group, and the answer says which row.
* **A condition must come from the question.** The same goes for a limit on an amount. A small model that cannot find a name sometimes takes a
  neighbour that is there. Where no word of a filtered name is in the question or in the
  conversation before it, the plan is sent back. Synonyms the check does not know cost a retry and
  sometimes an answer.
* **What cannot be worked out is declined, not replaced.** A sum over no rows is not 0. A limit set
  on many columns at once does not count columns. A standard deviation is not an average. When
  several columns share one heading, Vera asks which.
* **Long column names cannot be misspelled.** The schema that limits what the model may write now
  lists the report's columns, and a condition other than "is empty" must have a value.
* **A total ends the table only when nothing under it is more of the same.** A report may print the
  same rows for men and for women, each block with its total. The reader used to stop at the second
  total and drop the rest without a word. It now goes on when the rows under a total repeat the rows
  above it and something names the block: a line above it, a name down the side, or its own first row.
  Without a name the rows stay out, because two rows called the same could not be told apart, and the
  reading says which rows were left out. The layout is measured as `panels`.
* **Where a block is called "Total", a ranking or a count is read from that block.** Over all blocks
  the whole would be ranked against its parts. The answer says which part of the table it read.
* **Blocks under the same heading are one table.** A heading printed again with another year in its
  corner, or under a line that names a run or a site, used to give several tables or rows nobody could
  tell apart. The blocks are now read together with a column for the name, but only when their rows
  are the same rows, or their names share a key ("Site: …"). Two tables that merely measure the same things stay
  apart. The layout is measured as `reprinted`.
* **A question that fits several blocks is asked back.** Where the same rows stand once in every
  block and neither the question nor the plan names a block, one row's figure, an average or a
  "highest" belongs to a block the person did not choose. A sum over all blocks is still given when
  the question asks for a total, and blocks named by year are no reason to ask. This trades some
  answers for questions back: of 69 logged right answers it stopped none, of 47 wrong ones one more.

## Next steps, in order

1. **A larger real-table run on a GPU.** The model sample was taken on a CPU and is small.
   `vera eval-tables --planner llm` over all questions, and the same for `direct-sql`.
2. **Questions from people who have not seen Vera.** Three to five people, their own wording.
3. **More real layouts.** Tables without a header, row headings on several levels, PDF.
4. **Proposed labels.** A model may suggest what a column is called; a person confirms.

## Windows, macOS, Linux

CI builds a folder for Windows and Linux that carries its own Python, unpacks it elsewhere,
starts it and asks it four questions. The macOS folder gets the same test at release or when the
workflow is run by hand, because free Macs on GitHub are scarce; it has not run on one yet. A tag puts the folders on a draft release. They are not signed.
