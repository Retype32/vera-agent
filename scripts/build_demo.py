"""Generate a self-contained, interactive replay of real synthetic Vera engine results."""

from __future__ import annotations

import argparse
import csv
import io
import json
import tempfile
from pathlib import Path

from vera import audit
from vera.agent import Agent
from vera.compare import compare
from vera.demo import DEMO_CLEANED, DEMO_CSV, DEMO_LATER, DEMO_QUESTIONS, load_demo
from vera.planner.baseline import BaselinePlanner
from vera.session import Session

ROOT = Path(__file__).resolve().parents[1]


def compared(session: Session) -> dict:
    """The cleaned report against the version sent a week later."""
    with tempfile.TemporaryDirectory() as folder:
        reports = []
        for name, text in (("retail-week-1.csv", DEMO_CLEANED), ("retail-week-2.csv", DEMO_LATER)):
            path = Path(folder) / name
            path.write_text(text, encoding="utf-8")
            reports.append(session.load(path, use_library=False))
        return compare(session.store, *reports, measure="net", by="store").to_dict()


def build(output: Path) -> None:
    session = Session(BaselinePlanner())
    try:
        report = load_demo(session)
        agent = Agent(session.store, session.planner)
        answers = [agent.ask(report, question).to_dict() for question in DEMO_QUESTIONS]
        findings = [finding.to_dict() for finding in audit.run(session.store, report)]
        reader = csv.reader(io.StringIO(DEMO_CSV))
        headers = next(reader)
        data = {
            "file": report.file_name,
            "columns": headers,
            "rows": list(reader),
            "checks": report.profile.to_dict()["checks"],
            "answers": answers,
            "findings": findings,
            "comparison": compared(session),
        }
        if [a["status"] for a in answers] != ["answered", "answered", "answered", "cannot_answer"]:
            raise RuntimeError("The live demo no longer produces the expected answer/refusal sequence.")
        if not any(f["rule"] == "duplicate_rows" for f in findings):
            raise RuntimeError("The seeded duplicate was not detected.")
        if data["comparison"]["change"] != "375":
            raise RuntimeError("The two versions of the demo report no longer differ by the planted amount.")
        # Prevent any data string from ending the application/json script element.
        payload = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
        template = (ROOT / "scripts" / "demo_template.html").read_text(encoding="utf-8")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(template.replace("<!-- DEMO_DATA -->", payload), encoding="utf-8")
    finally:
        session.store.db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "vera-demo.html")
    args = parser.parse_args()
    build(args.out)
