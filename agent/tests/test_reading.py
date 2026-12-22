"""Reading reports the agent was never told about, in every layout."""

from __future__ import annotations

import pytest

from vera import cli, core, synth
from vera.core import CoreError
from vera.evals import grade_reading
from vera.report import ingest
from vera.store import Store

from .conftest import write_csv


@pytest.mark.parametrize("family", list(synth.FAMILIES))
@pytest.mark.parametrize("variant", synth.VARIANTS)
def test_every_kind_of_report_in_every_layout_is_read_right(tmp_path, family, variant):
    written = synth.write(synth.make(family, 3, n=45), variant, tmp_path, "r")
    store = Store()
    report = ingest(store, written.path, use_library=False)
    grades = grade_reading(store, report, written)
    assert all(grades.values()), grades


def test_rows_keep_their_place_in_the_file(tmp_path):
    written = synth.write(synth.make("ledger", 5, n=12), "preamble", tmp_path, "r")
    store = Store()
    report = ingest(store, written.path, use_library=False)
    _, rows = store.query(f'SELECT _row FROM "{report.table}" ORDER BY _row')
    assert [r[0] for r in rows] == list(range(written.header_row + 1, written.header_row + 13))


def test_the_printed_totals_check_the_reading(tmp_path):
    written = synth.write(synth.make("expenses", 2, n=30), "grouped", tmp_path, "r")
    report = ingest(Store(), written.path, use_library=False)
    kinds = [c.kind for c in report.profile.checks]
    assert "grand_total" in kinds and "subtotal" in kinds
    assert report.profile.checks_passed


def test_a_total_that_does_not_add_up_is_reported(tmp_path):
    path = write_csv(tmp_path, "Item,Qty,Cost\nA,1,10.00\nB,2,20.00\nC,3,30.00\nTotal,6,99.00\n")
    report = ingest(Store(), path, use_library=False)
    failed = [c for c in report.profile.checks if not c.ok]
    assert len(failed) == 1
    assert "cost: rows add up to 60, the report prints 99" in failed[0].detail


def test_a_file_with_no_table_is_refused(tmp_path):
    with pytest.raises(CoreError, match="no table found"):
        core.layout(write_csv(tmp_path, "nothing here\nat all\n"), tmp_path / "out.csv")
    with pytest.raises(CoreError, match="unsupported file type"):
        core.layout(write_csv(tmp_path, "x", "notes.pdf"), tmp_path / "out.csv")


@pytest.mark.parametrize("family", list(synth.FAMILIES))
def test_a_header_of_two_rows_is_read_right(tmp_path, family):
    written = synth.write(synth.make(family, 3, n=45), "two_row", tmp_path, "r")
    store = Store()
    report = ingest(store, written.path, use_library=False)
    grades = grade_reading(store, report, written)
    assert all(grades.values()), grades


@pytest.mark.parametrize("family", list(synth.FAMILIES))
@pytest.mark.parametrize("variant", synth.REFUSED_LAYOUTS)
def test_a_sheet_of_two_tables_is_refused_with_the_reason(tmp_path, family, variant):
    written = synth.write(synth.make(family, 3, n=45), variant, tmp_path, "r")
    with pytest.raises(CoreError, match="more than one table"):
        ingest(Store(), written.path, use_library=False)


def test_the_command_line_says_why_a_file_was_refused(tmp_path, capsys):
    written = synth.write(synth.make("sales", 3, n=45), "stacked", tmp_path, "r")
    assert cli.main(["ask", str(written.path), "total revenue", "--planner", "baseline"]) == 2
    said = capsys.readouterr()
    assert "more than one table" in said.err and "Traceback" not in said.err
