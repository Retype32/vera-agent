from __future__ import annotations

from vera.answer import check_figures, render, show, word_with_model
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


def test_word_with_model_never_touches_raw_rows_and_checks_every_number():
    class FakeChat:
        def __init__(self, reply: str) -> None:
            self.reply = reply
            self.called = False

        def chat(self, messages, schema=None):
            self.called = True
            return self.reply

    raw_rows = result([("_row", "int"), ("store", "text"), ("sales", "decimal")], [[2, "North", "100.00"]], "rows")
    chat = FakeChat("Row 2 is North with 100.00.")
    assert word_with_model(chat, "show North", raw_rows) is None
    assert not chat.called

    summary = result([("total_sales", "decimal")], [["910.75"]], "summary")
    assert word_with_model(FakeChat("Total sales come to 910.75."), "total sales?", summary) == (
        "Total sales come to 910.75."
    )
    assert word_with_model(FakeChat("Total sales come to 911.00."), "total sales?", summary) is None
