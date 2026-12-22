"""Sheets that hold several tables, and headings the reader once lost: each read, none mixed."""

from __future__ import annotations

import pytest

from vera import cli, synth
from vera.core import SeveralTables
from vera.evals import grade_reading
from vera.memory import Memory
from vera.planner.baseline import BaselinePlanner
from vera.report import ingest, ingest_all
from vera.session import Session
from vera.store import Store

TWO = "Store,Sales\nA,10\nB,20\nC,5\n\nStaff\nName,Hours,Rate\nAnn,3,9\nBo,4,8\n"


@pytest.fixture
def two_tables(tmp_path):
    path = tmp_path / "two.csv"
    path.write_text(TWO, encoding="utf-8")
    return path


@pytest.mark.parametrize("family", list(synth.FAMILIES))
@pytest.mark.parametrize("variant", ["two_row", "three_row", "years", "year_blocks", "greek", "wide_heads"])
def test_harder_headings_are_read_right(tmp_path, family, variant):
    written = synth.write(synth.make(family, 3, n=45), variant, tmp_path, "r")
    store = Store()
    grades = grade_reading(store, ingest(store, written.path, use_library=False), written)
    assert all(grades.values()), grades


@pytest.mark.parametrize("family", list(synth.FAMILIES))
@pytest.mark.parametrize("variant", synth.SPLIT_LAYOUTS)
def test_two_tables_are_refused_together_and_read_apart(tmp_path, family, variant):
    written = synth.write(synth.make(family, 3, n=45), variant, tmp_path, "r")
    store = Store()
    with pytest.raises(SeveralTables, match="more than one table") as several:
        ingest(store, written.path, use_library=False)
    assert [t["rows"] for t in several.value.tables] == [45, len(synth.STAFF)]
    first, second = ingest_all(store, written.path, use_library=False)
    assert all(grade_reading(store, first, written).values())
    assert (first.id != second.id) and second.rows == len(synth.STAFF)


def test_each_table_answers_for_itself(two_tables):
    session = Session(BaselinePlanner())
    sales, staff = session.load_all(two_tables, use_library=False)
    assert session.ask(sales.id, "total sales").rows == [[35]]
    assert session.ask(staff.id, "total hours").rows == [[7]]
    assert session.ask(sales.id, "total hours").status == "cannot_answer"


def test_the_command_line_lists_the_tables_and_takes_one(two_tables, capsys):
    assert cli.main(["read", str(two_tables)]) == 2
    said = capsys.readouterr().err
    assert "--table 1  Store, Sales (3 rows" in said and "--table 2  Staff: Name, Hours, Rate" in said
    assert cli.main(["ask", str(two_tables), "total hours", "--table", "2", "--planner", "baseline"]) == 0
    assert "7" in capsys.readouterr().out


def test_memory_keeps_every_table_of_a_sheet(two_tables, tmp_path):
    memory = Memory(tmp_path / "m.duckdb")
    done = memory.remember(two_tables, use_library=False)
    assert [(d.sheet, d.rows) for d in done] == [("table 1", 3), ("table 2", 2)]
    assert [d.status for d in memory.remember(two_tables)] == ["known", "known"]
    memory.close()


def test_a_year_is_a_column_when_the_report_has_one(tmp_path):
    path = tmp_path / "y.csv"
    path.write_text("Region,2023,2024\nNorth,100,120\nSouth,200,220\n", encoding="utf-8")
    session = Session(BaselinePlanner())
    report = session.load(path, use_library=False)
    assert session.ask(report.id, "What is the total for 2024?").rows == [[340]]
    assert session.ask(report.id, "What is the total 2024 for North?").rows == [[120]]


def test_columns_that_share_a_heading_are_pointed_out(tmp_path):
    path = tmp_path / "s.csv"
    path.write_text("Store,Sales,Sales\nA,1,2\nB,3,4\n", encoding="utf-8")
    report = ingest(Store(), path, use_library=False)
    assert any("Columns B, C are all headed 'Sales'" in w for w in report.profile.warnings)
