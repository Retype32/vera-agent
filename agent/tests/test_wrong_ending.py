"""An old workbook saved under the ending of a new one is read as what it is."""

from __future__ import annotations

from vera import synth
from vera.evals import grade_reading
from vera.report import ingest
from vera.store import Store


def test_an_old_workbook_named_xlsx_is_read(tmp_path):
    written = synth.write(synth.make("stock", 4, n=30), "grouped", tmp_path, "r")
    assert written.path.suffix == ".xls"
    written.path = written.path.rename(tmp_path / "r.xlsx")
    store = Store()
    grades = grade_reading(store, ingest(store, written.path, use_library=False), written)
    assert all(grades.values()), grades
