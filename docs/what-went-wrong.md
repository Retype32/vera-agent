# What went wrong, and what each mistake changed

The useful part of building Vera was finding out where it gave a wrong figure with a straight face. Each of these
happened. All figures below come from made-up reports or from public tables.

## A quarter that looked like a year

A header in two rows, "Q1" over "Sales", was read as one row. The names repeated, and "total sales" quietly answered
with the first quarter. **Now** headings of any depth are joined ("Q1 Sales"), and when two amounts share a name the
person is asked which is meant.

## Two tables added together

A sheet with a second table under the first was read as one long table, and counts came out too high. The first fix
was to refuse such sheets. **Now** each table is read as a report of its own, and a sheet is never read as a mix.

## A share that was always 1

Asked for the share of cancelled orders, a local model filtered to the cancelled ones and divided their count by
itself. The plan was valid and the answer was always 1. **Now** the checker also refuses plans that cannot mean what
was asked: a figure divided by itself, or a filter no row can meet.

## Fourteen orders, or 135 gadgets?

"How many gadgets did we ship?" was answered with the number of orders. Nothing was miscalculated; the question
had two readings. **Now** Vera asks which one is meant when the report also has a column of units, and every answer
says how the question was read.

## The right number beside the wrong name

The check on written text only asked whether each number was somewhere in the results. A sentence that swapped North's
figure with South's passed. **Now** a figure must stand beside the name of its own row. In a test over more than 200
sentences, every swap is caught and every correct sentence passes. The check reads English word order, so other
wordings may still slip through.

## The model that kept forgetting the column

On real published tables, a 4-billion-parameter model often asked for a sum without saying of what. It was told, and
left it out again, three times in a row. The checker did its job and nothing wrong was shown, but the question was
lost. The format the model writes in allowed the gap. **Now** it does not: only a count may do without a column.

## England, the region with the most visitors

On a published table, "which region had the highest participation?" was answered with "England", which is printed
under its own regions. Another table gave three times the number of workers, because it lists them whole, by sex and
by race. Both figures came straight from the file. Made-up reports never had this. **Now** a row that is the sum of
its neighbours is found by arithmetic, kept out of rankings and sums, and named in a note.

## Checked, valid, and about something else

The idea behind Vera is that checking a plan turns wrong answers into declined ones. On real tables the first
measurement said the opposite: with checked plans a small model was wrong on 19 of 40 questions, and writing SQL
freely on 8. Asked about two states the table did not list, it made a valid plan about something else. The checker
had proved that the plan could run, and nobody had asked whether it was about the question. **Now** every name and
number in the question must appear in the plan or its result. On 40 fresh questions wrong answers went from 9 to 6.
A later round, on other questions, went after the declined ones and
brought right answers from 10 to 17 of 40. Two more rounds then gave 11 right and 11 wrong, and 10 right and 18
wrong, on new questions: fixing the wrong answers one had seen did not lower the number of unseen ones. [The numbers](benchmarks.md#5-real-published-tables) also show what this does not solve.

## A benchmark that marked its own homework

The first scorer gave a point if the right number appeared anywhere in the answer, and the first retrieval test took
its answers from the search it was testing. Both flattered the system. Scores were taken again with stricter rules,
and the old ones are kept, labelled as old. The made-up reports still share an author with the reader, which is why
there is now a benchmark of [real tables with questions other people wrote](benchmarks.md).

## Still wrong, or not known

- Two tables of the same length side by side with no gap that tells them apart are read as one.
- A table without a header, or with a header of plain numbers such as 1, 2, 3, is declined or gets poor names.
- A plan can be valid, make sense, and still answer another question than the one asked. The line that says how the
  question was read is there so that a person can see it.
