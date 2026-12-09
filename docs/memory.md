# Memory, categories and the manager's brief

Vera keeps every report it reads in one DuckDB file (`work/memory.duckdb`), so a
question tomorrow does not mean reading the file again. This page says what is kept,
how it is found, and what it costs.

## What happens when a file is remembered

```
vera remember pack.xlsx
  every sheet ─► READ (core)         sheets with no table (notes, empty) are passed over
               ► PROFILE             roles, relations, the report's own checks
               ► CATEGORISE          kind of report (sales, stock, staff time, …) and what
                                     each column holds (money, quantity, person, place, …)
               ► BRIEF               headline, breakdowns with A/B/C classes, trend, exceptions,
                                     checks, what needs attention: fixed queries, worded by code
               ► INDEX               words of the title, columns, values and brief, for search
```

A file is recognised by its bytes. Remembering the same file again reads nothing.

## Getting it back

| What you want | Command | Over HTTP |
|---|---|---|
| what is remembered | `vera memory list` | `GET /api/memory` |
| one report at a glance | `vera memory show ID` | `GET /api/memory/{id}` |
| its columns and categories | `vera memory show ID --part columns` | `GET /api/memory/{id}/columns` |
| the manager's brief | `vera memory show ID --part brief` | `GET /api/memory/{id}/brief` |
| some rows | `vera memory show ID --part rows --offset 100 --limit 50 --where store=North --contains kettle` | `GET /api/memory/{id}/rows?offset=&limit=&where=store:North&contains=` |
| every row | `vera memory export ID out.csv` | |
| where words appear | `vera memory search warehouse kettle` | `GET /api/memory/search?q=` |
| a question | `vera memory ask "how are we doing on sales?"` | `POST /api/memory/ask` |
| forget a report | `vera memory forget ID` | `DELETE /api/memory/{id}` |

`ID` may be the id, its first characters, the file name, or `file:sheet`. When a
question names no report, the word index picks the one it is about and the answer says
which; when two reports fit equally, Vera asks.

## Managerial questions

Questions such as "how are we doing?", "what needs attention?", "is revenue growing?",
"who are the top performers by store?" or "can I trust these figures?" are answered
from the brief. Each kind of question takes the facts that bear on it; a question that
names an amount or a group narrows the brief to those columns. Questions that name a
figure ("total revenue by region") still go to the planner, and a grouped answer gets a
note on the leader's share.

Every figure in a brief comes from a query fixed in `vera/insights.py`. The words
around the figures are templates. A model writes none of it. The rules behind
"needs attention" are fixed too: one member above half of a total (with three or more
members), a long tail of three or more class-C members, the latest whole month below
the one before, a high-severity audit finding, a failed check. A month the data starts
late in or stops early in (by more than a week) is shown but left out of comparisons.

## Categories

Categories are labels for people and for search, never inputs to a figure. Number
columns are money, quantity, percent or rate (a price or rate per unit, which the brief
never adds up); groups are person, place, product, account, party or group. Evidence
comes first (decimal places, whole numbers, roles); column names decide the rest, and
each category carries its reasons. All six kinds of made-up report are put in the
right kind.

## Speed

`vera speed --rows 100000` on the build machine (4 cores of a 2.1 GHz Xeon, 15 GB; not
the 8 GB target PC, which is likely two to three times slower):

| step | 100,000-row CSV (6.6 MB) | 20,000-row .xlsx (0.9 MB) |
|---|---|---|
| remember it (read, profile, categorise, brief, index) | 3.3 s | 0.7 s |
| remember the same file again | 12 ms | 4 ms |
| open the memory, read one summary (cold) | 23 ms | 24 ms |
| summary of a report | 3.6 ms | 3.8 ms |
| the manager's brief (stored) | 1.2 ms | 1.3 ms |
| 100 rows from the middle | 11 ms | 4.4 ms |
| first 100 rows of one store | 6 ms | 4.5 ms |
| first 100 rows containing a word | 7 ms | 4.7 ms |
| search the memory for two words | 9 ms | 8 ms |
| question: total revenue by region | 7 ms | 7 ms |
| question: how are we doing? | 4 ms | 4 ms |
| every row out to CSV | 74 ms | 17 ms |

Memory file: 2.5 MB for the 100,000 rows. Peak memory of the whole process: 236 MB.
DuckDB is capped at `VERA_MEMORY_LIMIT` (default 1GB) and `VERA_THREADS` threads, so a
small local model can run beside it.

## Not built yet

* The page (`ui/`) does not show the memory yet; the HTTP endpoints are there for it.
* Meaning search (embeddings) is not built: the index matches words and near spellings
  only, so "income" does not find "revenue" unless a person adds it as a synonym.
* Questions across reports ("compare March and April") are answered one report at a time.
* A local model wording the brief, held to its figures by `answer.check_figures`.
* Not yet run on the 8 GB target PC.
