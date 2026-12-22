"""The planner with no model: what it understands, and that it declines the rest."""

from __future__ import annotations

import pytest

from .conftest import write_csv


def ask(session, report, question):
    return session.ask(report.id, question)


@pytest.mark.parametrize(("question", "rows"), [
    ("What is the total sales?", [["910.75"]]),
    ("average net", [["145.9583"]]),
    ("How many rows are there?", [[6]]),
    ("how many different cashiers are there?", [[4]]),
    ("total sales by store", [["East", "60.25"], ["North", "430.5"], ["South", "420"]]),
    ("total sales for South", [["420"]]),
    ("how many rows have refunds over 5?", [[2]]),
    ("how many rows with refunds", [[2]]),
    ("which store has the highest total sales?", [["North", "430.5"]]),
    ("top 2 cashiers by total net", [["Cal", "395"], ["Ann", "340.5"]]),
    ("total sales per month", [["2026-03", "730.5"], ["2026-04", "180.25"]]),
    ("total net for north on 2026-03-03", [["320.5"]]),
    ("sales between 100 and 260 by cashier", [["Ann", "350.5"], ["Cal", "120"]]),
    ("total sales in this report", [["910.75"]]),
    ("total sales not South", [["490.75"]]),
    ("total sales excluding North", [["480.25"]]),
    ("total sales not North or South", [["60.25"]]),
    ("total sales neither North nor South", [["60.25"]]),
    ("total sales by store and cashier", [
        ["East", "Dee", "60.25"],
        ["North", "Ann", "350.5"],
        ["North", "Bea", "80"],
        ["South", "Cal", "420"],
    ]),
    ("total sales by store and month", [
        ["East", "2026-04", "60.25"],
        ["North", "2026-03", "430.5"],
        ["South", "2026-03", "300"],
        ["South", "2026-04", "120"],
    ]),
    ("total sales and total net", [["910.75", "875.75"]]),
    ("total sales and net", [["910.75", "875.75"]]),
    ("total sales and average net", [["910.75", "145.9583"]]),
    ("total sales and net by store", [
        ["East", "60.25", "60.25"],
        ["North", "430.5", "420.5"],
        ["South", "420", "395"],
    ]),
])
def test_understood(session, shop, question, rows):
    answer = ask(session, shop, question)
    assert answer.status == "answered", answer.text
    assert answer.rows == rows


def test_the_largest_is_shown_with_its_row(session, shop):
    answer = ask(session, shop, "what is the largest sales?")
    assert answer.source_rows == [5]
    assert answer.rows[0][answer.columns.index(next(c for c in answer.columns if c["name"] == "sales"))] == "300"


@pytest.mark.parametrize("question", [
    "what is the total rainfall?",
    "total sales for Zanthorpe Holdings",
    "who approved this report?",
    "is that normal?",
    "total sales last month",
    "total sales this year",
    "total sales this week",
    "total sales this day",
    "total sales last 7 days",
    "total sales not over 100",
    "how many rows with no refunds",
    "total sales over total net",
    "total sales by store with cashier",
    "which store has the highest sales and net?",
])
def test_what_it_does_not_understand_it_declines(session, shop, question):
    assert ask(session, shop, question).status in ("cannot_answer", "clarify")


def test_a_misspelt_value_gets_a_question_back(session, shop):
    answer = ask(session, shop, "total sales for store Sowth")
    assert answer.status == "clarify"
    assert "'Sowth' is not a value of 'store'. Closest: South" in answer.text
    negated = ask(session, shop, "total sales for store not Sowth")
    assert negated.status == "clarify"
    assert "'Sowth' is not a value of 'store'. Closest: South" in negated.text


def test_synonyms_from_the_profile_are_understood(session, shop):
    assert ask(session, shop, "total takings").status != "answered"
    shop.profile.column("sales").synonyms = ["takings"]
    assert ask(session, shop, "total takings").rows == [["910.75"]]


TWO_ROW = "Store,Q1,,Q2,\n,Sales,Cost,Sales,Cost\nAthens,743,670,677,863\nPatras,466,307,220,262\n"\
          "Volos,322,857,175,596\n"


def test_an_amount_that_two_columns_share_is_asked_about(session, tmp_path):
    report = session.load(write_csv(tmp_path, TWO_ROW))
    answer = ask(session, report, "total sales")
    assert answer.status == "clarify"
    assert "Q1 Sales" in answer.text and "Q2 Sales" in answer.text
    assert ask(session, report, "total q2 sales").rows == [[1072]]


def test_columns_with_the_very_same_name_are_asked_about(session, tmp_path):
    report = session.load(write_csv(tmp_path, "Store,Sales,Sales\nA,1,10\nB,2,20\n"))
    answer = ask(session, report, "total sales by store")
    assert answer.status == "clarify"
    assert "sales_2" in answer.text
    assert ask(session, report, "total sales_2").rows == [[30]]


def test_an_unknown_name_is_quoted_back_as_it_was_typed(session, shop):
    answer = ask(session, shop, "  total sales of Dogwood")
    assert answer.status == "cannot_answer"
    assert answer.text.startswith('I do not know "Dogwood": it is not a column or a value I recognise in this report.')
