from __future__ import annotations

from vera.answer import check_figures, render, show, summary_claims
from vera.engine import StepResult


def result(columns, rows, shape="summary"):
    return StepResult("a", shape, [{"name": n, "type": t} for n, t in columns], rows, False, "", [])


def test_values_as_a_person_writes_them():
    assert show("1234.5", "decimal") == "1,234.50"
    assert show(1234, "int") == "1,234"
    assert show("77795.7692", "decimal") == "77,795.7692"
    assert show(None) == "—"
    assert show("2026-03-01", "date") == "2026-03-01"
    assert show(900103, "text") == "900103"


def test_one_figure_is_a_sentence_and_many_are_a_table():
    assert render(result([("total", "decimal")], [["910.75"]])) == "total: 910.75."
    text = render(result([("store", "text"), ("total", "decimal")], [["North", "430.5"], ["East", "60.25"]]))
    assert text.splitlines() == ["store | total", "North | 430.50", "East | 60.25"]
    assert render(result([("_row", "int"), ("store", "text")], [], "rows")) == "No rows match."


def test_every_figure_in_worded_text_must_come_from_the_result():
    results = [result([("store", "text"), ("total", "decimal"), ("n", "int")], [["North", "430.5", 3]])]
    assert check_figures("North took 430.50 over 3 sales.", results) == []
    assert check_figures("North took 431 over 3 sales.", results) == ["431"]
    assert check_figures("Up 12% on last week, at 430.5.", results) == ["12"]
    assert check_figures("Of the top 5, North took 430.5.", results, allowed="top 5 stores") == []
    assert check_figures("North took 1,430.50.", results) == ["1430.50"]


def test_summary_claims_bind_values_to_their_actual_row_and_metric():
    summary = result([("store", "text"), ("period", "date"), ("sales", "decimal"), ("refunds", "decimal")],
                     [["North", "2026-03-01", "50000", "100"], ["South", "2026-04-01", "80000", "200"]])
    claims = summary_claims(summary)
    north_sales = claims[0]
    assert north_sales.step_id == "a" and north_sales.result_row == 0
    assert north_sales.column == "sales" and north_sales.value == "50000"
    assert north_sales.context == {"store": "North", "period": "2026-03-01", "refunds": "100"}
    assert claims[2].context["store"] == "South" and claims[2].value == "80000"
    assert claims[3].column == "refunds" and claims[3].value == "200"
    summary.shape = "rows"
    assert summary_claims(summary) == []
