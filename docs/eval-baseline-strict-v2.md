# Vera evaluation — planner `baseline`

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

## Harder layouts

Headings two and three rows deep, years as headings, Greek headings, and two tables on one sheet. The two tables have to be read apart, and never mixed.

| layout | files | read right | questions right | wrong | declined |
|---|---|---|---|---|---|
| two_row | 24 | 24 | 72 | 0 | 0 |
| three_row | 24 | 24 | 72 | 0 | 0 |
| years | 24 | 24 | 72 | 0 | 0 |
| year_blocks | 24 | 24 | 48 | 0 | 0 |
| greek | 24 | 24 | 48 | 0 | 0 |
| panels | 24 | 24 | 72 | 0 | 0 |
| reprinted | 24 | 24 | 72 | 0 | 0 |
| stacked | 24 | 24 | 556 | 0 | 44 |
| beside | 24 | 24 | 556 | 0 | 44 |

## Rows or things

"How many lamps?" can mean the sales of lamps or the lamps sold. With two readings, the right reply is to ask; with one, to answer.

| question | asked | right | wrong | declined |
|---|---|---|---|---|
| two readings | 24 | 24 | 0 | 0 |
| one reading | 48 | 48 | 0 | 0 |

## Two versions of a report

Rows added, dropped, corrected and moved between two made-up files in every layout. A pair is right when every edit is found with its exact effect, nothing else is reported, and both totals are right.

| pairs | right | edits planted | edits found | invented |
|---|---|---|---|---|
| 100 | 100 | 754 | 754 | 0 |

## Answering

600 questions over 24 reports.

Scorer: `strict-v2`. Read errors count as failed questions, not correct declines.

| questions | asked | right | wrong | declined |
|---|---|---|---|---|
| in the report's own words | 336 | 100.0% | 0.0% | 0.0% |
| reworded | 192 | 77.1% | 0.0% | 22.9% |
| not answerable from the report | 72 | 100.0% | 0.0% | 0.0% |

| outcome | count | share |
|---|---|---|
| right | 556 | 92.7% |
| wrong_plan | 0 | 0.0% |
| declined_answerable | 44 | 7.3% |
| invalid | 0 | 0.0% |
| read_error | 0 | 0.0% |

| kind of report | asked | right | wrong | declined |
|---|---|---|---|---|
| deposits | 100 | 96.0% | 0.0% | 4.0% |
| sales | 100 | 92.0% | 0.0% | 8.0% |
| timesheets | 100 | 92.0% | 0.0% | 8.0% |
| stock | 100 | 92.0% | 0.0% | 8.0% |
| ledger | 100 | 92.0% | 0.0% | 8.0% |
| expenses (held out) | 100 | 92.0% | 0.0% | 8.0% |

Median time per question: 0.01 s (slowest 0.03 s).
