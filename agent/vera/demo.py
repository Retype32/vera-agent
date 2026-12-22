"""Small, completely invented retail report and guided questions for the portfolio demo."""

from __future__ import annotations

import tempfile
from pathlib import Path

from vera.report import Report, report_id
from vera.session import Session

DEMO_FILENAME = "vera-synthetic-retail.csv"
# The duplicate Birch row is intentional; the audit should flag it without altering totals.
DEMO_CSV = """Store,Day,Sales,Refunds,Net
Alder,2026-03-01,1200.00,50.00,1150.00
Alder,2026-03-02,900.00,20.00,880.00
Alder,2026-03-03,1100.00,0.00,1100.00
Alder,2026-03-04,800.00,10.00,790.00
Birch,2026-03-01,1300.00,40.00,1260.00
Birch,2026-03-02,1450.00,50.00,1400.00
Birch,2026-03-03,900.00,20.00,880.00
Birch,2026-03-03,900.00,20.00,880.00
Cedar,2026-03-01,600.00,10.00,590.00
Cedar,2026-03-02,750.00,0.00,750.00
Cedar,2026-03-03,500.00,5.00,495.00
Cedar,2026-03-04,700.00,10.00,690.00
"""
#: The same report once the double entry was taken out, and as it was sent again a week later:
#: a late day for Birch, a corrected refund, and a day that is gone.
DEMO_CLEANED = "".join(line for i, line in enumerate(DEMO_CSV.splitlines(keepends=True)) if i != 8)
DEMO_LATER = (DEMO_CLEANED.replace("Alder,2026-03-02,900.00,20.00,880.00", "Alder,2026-03-02,900.00,120.00,780.00")
              .replace("Cedar,2026-03-03,500.00,5.00,495.00\n", "")
              + "Birch,2026-03-04,1000.00,30.00,970.00\n")
DEMO_QUESTIONS = (
    "What is the total sales?",
    "Total net by store",
    "Which store has the highest total sales?",
    "What is the total profit?",
)


def load_demo(session: Session) -> Report:
    """Load one idempotent synthetic report in the existing session, without reading saved profiles."""
    content = DEMO_CSV.encode("utf-8")
    existing = session.reports.get(report_id(content))
    if existing is not None and existing.file_name == DEMO_FILENAME:
        return existing
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / DEMO_FILENAME
        path.write_bytes(content)
        return session.load(path, use_library=False)
