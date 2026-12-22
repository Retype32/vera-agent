"""Layouts that were not read, or whose figures stayed text: read in full, and answered."""

from __future__ import annotations

from decimal import Decimal

import pytest

from vera import synth
from vera.evals import grade_reading
from vera.report import ingest
from vera.store import Store

from .conftest import write_csv


@pytest.mark.parametrize("family", list(synth.FAMILIES))
@pytest.mark.parametrize("variant", ["marked", "numbered", "lone"])
def test_the_layout_is_read_right(tmp_path, family, variant):
    written = synth.write(synth.make(family, 5, n=45), variant, tmp_path, "r")
    store = Store()
    grades = grade_reading(store, ingest(store, written.path, use_library=False), written)
    assert all(grades.values()), grades


def test_figures_by_the_european_custom_add_up(tmp_path):
    path = write_csv(tmp_path, "Herb;Seeds;Price\nSorrel;1.204*;3,50\nLovage;2.350;12,25\nTansy;8.700;4,10\n"
                               "Total;12.254;19,85\n")
    store = Store()
    report = ingest(store, path, use_library=False)
    assert store.query(f'SELECT sum(seeds) FROM "{report.table}"')[1][0][0] == Decimal(12254)
    assert report.profile.checks_passed, "the printed total is read by the same custom as the rows"
