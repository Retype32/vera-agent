from __future__ import annotations

from pathlib import Path

import pytest

from vera import synth
from vera.planner.baseline import BaselinePlanner
from vera.session import Session


@pytest.fixture(autouse=True)
def work_dir(tmp_path, monkeypatch):
    """Every test gets its own working folder: nothing is remembered between tests."""
    monkeypatch.setenv("VERA_WORK_DIR", str(tmp_path / "work"))
    return tmp_path / "work"


@pytest.fixture
def session() -> Session:
    return Session(BaselinePlanner())


@pytest.fixture
def deposits(tmp_path) -> synth.Written:
    return synth.write(synth.make("deposits", 1, n=60), "grouped", tmp_path, "deposits")


def write_csv(folder: Path, text: str, name: str = "report.csv") -> Path:
    path = folder / name
    path.write_text(text, encoding="utf-8")
    return path


SHOP = """Store,Cashier,Day,Sales,Refunds,Net
North,Ann,2026-03-02,100.00,0.00,100.00
North,Ann,2026-03-03,250.50,10.00,240.50
North,Bea,2026-03-03,80.00,0.00,80.00
South,Cal,2026-03-02,300.00,25.00,275.00
South,Cal,2026-04-01,120.00,0.00,120.00
East,Dee,2026-04-02,60.25,0.00,60.25
"""


@pytest.fixture
def shop(tmp_path, session):
    """A six-row table small enough to check every answer by eye."""
    return session.load(write_csv(tmp_path, SHOP))
