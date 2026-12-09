"""Audit rules that know nothing about the report they run on."""

from __future__ import annotations

import random

from vera import audit
from vera.report import ingest
from vera.store import Store

from .conftest import write_csv


def findings(tmp_path, text):
    store = Store()
    report = ingest(store, write_csv(tmp_path, text), use_library=False)
    return {f.rule: f for f in audit.run(store, report)}


def ledger(extra: list[str]) -> str:
    rng = random.Random(4)
    lines = ["Ref,Wallet,Cashier,Day,Amount"]
    for i in range(60):
        wallet = i % 12
        lines.append(f"T{1000 + i},W{wallet:02d},Cashier {wallet % 4},2026-03-{1 + i % 20:02d},"
                     f"{rng.randrange(80, 140)}.00")
    return "\n".join(lines + extra) + "\n"


def test_identical_rows(tmp_path):
    text = ledger([])
    found = findings(tmp_path, text + text.splitlines()[1] + "\n")
    assert found["duplicate_rows"].rows == [2, 62]
    assert found["duplicate_rows"].severity == "high"


def test_rows_that_differ_only_by_their_reference(tmp_path):
    text = ledger([])
    _, wallet, cashier, day, amount = text.splitlines()[5].split(",")
    found = findings(tmp_path, text + f"T9999,{wallet},{cashier},{day},{amount}\n")
    assert found["repeated_entries"].rows == [6, 62]


def test_an_amount_far_from_usual(tmp_path):
    found = findings(tmp_path, ledger(["T9998,W03,Cashier 3,2026-03-28,9500.00"]))
    assert found["outliers"].rows == [62]
    assert found["outliers"].table["rows"][0][1:3] == ["amount", "9500"]


def test_a_wallet_used_by_two_cashiers(tmp_path):
    # Every wallet belongs to one cashier, except W05 on the last row.
    found = findings(tmp_path, ledger(["T9997,W05,Cashier 2,2026-03-28,101.00"]))
    pairing = found["broken_pairing"]
    assert pairing.columns == ["wallet", "cashier"]
    assert pairing.table["rows"][0][0] == "W05"
    assert 62 in pairing.rows


def test_a_clean_report_raises_nothing(tmp_path):
    assert findings(tmp_path, ledger([])) == {}
