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

A header of two rows has to be read. A sheet with two tables has to be refused, not mixed.

| layout | files | outcome |
|---|---|---|
| two_row | 24 | 24 read right |
| stacked | 24 | 24 refused |
| beside | 24 | 24 refused |

72 questions on two-row headers: 72 right, 0 wrong, 0 declined.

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
