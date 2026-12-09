"""Working out what the columns are, and remembering what a person confirmed."""

from __future__ import annotations

import pytest

from vera import audit, synth
from vera import profile as profiles
from vera.report import ingest
from vera.store import Store

from .conftest import write_csv


def relations(report) -> set[str]:
    return {r.text() for r in report.profile.relations}


def test_computed_columns_are_found_from_the_rows(session, deposits):
    report = session.load(deposits.path, use_library=False)
    found = relations(report)
    assert "diff = counted − declared" in found
    assert "counted = eur_50 + eur_20 + eur_10 + eur_5" in found
    assert report.profile.column("diff").note == "diff = counted − declared"


def test_roles(session, deposits):
    report = session.load(deposits.path, use_library=False)
    roles = {c.name: c.role for c in report.profile.columns}
    assert roles["rule"] == "dimension"
    assert roles["seal"] == "id"
    assert roles["date"] == "date"
    assert roles["counted"] == roles["diff"] == roles["eur_50"] == "measure"
    assert report.profile.column("rule").values is not None
    assert len(report.profile.column("location").values) == 7


def test_zero_columns_do_not_fake_relations(tmp_path):
    # b and c are nearly always zero; a ≈ d. Nothing here is computed from anything.
    lines = ["a,b,c,d"] + [f"{100 + i},0,0,{100 + i}" for i in range(30)] + ["5,1,0,7", "6,0,2,9"]
    report = ingest(Store(), write_csv(tmp_path, "\n".join(lines) + "\n"), use_library=False)
    assert [r for r in report.profile.relations if r.kind != "equal"] == []


def test_a_relation_broken_on_one_row_is_a_finding_not_a_failed_check(tmp_path):
    lines = ["Ref,Declared,Counted,Difference"]
    for i in range(40):
        declared, counted = 100 + i * 3, 100 + i * 3 + (5 if i % 7 == 0 else 0)
        lines.append(f"R{i:03d},{declared}.00,{counted}.00,{counted - declared}.00")
    lines[20] = "R019,157.00,157.00,40.00"  # the difference column is wrong on this row
    store = Store()
    report = ingest(store, write_csv(tmp_path, "\n".join(lines) + "\n"), use_library=False)
    relation = next(r for r in report.profile.relations if r.kind == "difference")
    assert (relation.holds, relation.rows) == (39, 40)
    assert report.profile.checks_passed
    finding = next(f for f in audit.run(store, report) if f.rule == "relation_breaks")
    assert finding.rows == [21]


def test_corrections_are_remembered_for_the_next_report_of_the_kind(tmp_path, session):
    first = session.load(synth.write(synth.make("sales", 1, n=30), "plain", tmp_path, "a").path)
    assert first.profile.status == "new"
    profiles.apply_edits(first.profile, {
        "columns": {"revenue": {"label": "Takings", "synonyms": ["takings", "sales income"]}},
        "row_label": "sale",
    })
    profiles.remember(first.profile)
    second = session.load(synth.write(synth.make("sales", 2, n=30), "preamble", tmp_path, "b").path)
    assert second.profile.status == "known"
    assert second.profile.column("revenue").synonyms == ["takings", "sales income"]
    assert second.profile.row_label == "sale"


def test_a_report_missing_a_column_still_matches_its_kind(tmp_path, session):
    text = "Store,Day,Sales,Refunds,Net\nA,2026-03-01,10,0,10\nB,2026-03-02,20,5,15\nC,2026-03-03,5,0,5\n"
    first = session.load(write_csv(tmp_path, text, "a.csv"))
    profiles.apply_edits(first.profile, {"columns": {"sales": {"synonyms": ["takings"]}}})
    profiles.remember(first.profile)
    fewer = "Store,Day,Sales,Net\nA,2026-03-01,10,10\nB,2026-03-02,20,20\nC,2026-03-03,5,5\n"
    second = session.load(write_csv(tmp_path, fewer, "b.csv"))
    assert second.profile.fingerprint != first.profile.fingerprint
    assert second.profile.column("sales").synonyms == ["takings"]


def test_corrections_are_validated(session, shop):
    with pytest.raises(ValueError, match="no column"):
        profiles.apply_edits(shop.profile, {"columns": {"nope": {"label": "x"}}})
    with pytest.raises(ValueError, match="not a role"):
        profiles.apply_edits(shop.profile, {"columns": {"store": {"role": "king"}}})
    with pytest.raises(ValueError, match="cannot be added up"):
        profiles.apply_edits(shop.profile, {"columns": {"store": {"role": "measure"}}})
