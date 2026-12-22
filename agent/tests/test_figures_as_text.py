"""Layouts that were not read, or whose figures stayed text: read in full."""

from __future__ import annotations

import pytest

from vera import synth
from vera.evals import grade_reading
from vera.report import ingest
from vera.store import Store


@pytest.mark.parametrize("family", list(synth.FAMILIES))
@pytest.mark.parametrize("variant", ["numbered", "lone"])
def test_the_layout_is_read_right(tmp_path, family, variant):
    written = synth.write(synth.make(family, 5, n=45), variant, tmp_path, "r")
    store = Store()
    grades = grade_reading(store, ingest(store, written.path, use_library=False), written)
    assert all(grades.values()), grades
