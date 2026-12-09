"""How fast the memory is: remembering a large made-up report, then getting it back.

Run `vera speed --rows 100000` on the machine Vera is meant for (8 GB, no GPU) and
record the result in docs/memory.md. The report is made up by `vera.synth`.
"""

from __future__ import annotations

import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from vera import synth
from vera.memory import Memory
from vera.planner.baseline import BaselinePlanner


def _timed(action: Callable[[], Any], repeat: int = 5) -> float:
    """The best of `repeat` runs, in milliseconds: what a warm memory costs."""
    best = float("inf")
    for _ in range(repeat):
        started = time.perf_counter()
        action()
        best = min(best, time.perf_counter() - started)
    return best * 1000


def _peak_mb() -> float | None:
    """The process's peak resident memory, where the system says (not on Windows)."""
    try:
        import resource
    except ImportError:
        return None
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / (1024 * 1024) if sys.platform == "darwin" else peak / 1024


def run_speed(rows: int = 100_000, variant: str = "plain") -> str:
    with tempfile.TemporaryDirectory() as folder:
        written = synth.write(synth.make("sales", 1, n=rows), variant, Path(folder), "big_sales")
        memory = Memory(Path(folder) / "memory.duckdb")
        started = time.perf_counter()
        (done,) = memory.remember(written.path)
        remembered = time.perf_counter() - started
        again = _timed(lambda: memory.remember(written.path), repeat=1)
        memory.close()
        opened_at = time.perf_counter()
        memory = Memory(Path(folder) / "memory.duckdb")
        memory.summary(done.id)
        cold = (time.perf_counter() - opened_at) * 1000
        planner = BaselinePlanner()
        store = written.truth.rows[0]["Store"]
        measures = [
            ("open the memory and read one summary (cold)", cold),
            ("summary of a report", _timed(lambda: memory.summary(done.id))),
            ("the manager's brief (stored)", _timed(lambda: memory.brief(done.id))),
            ("100 rows from the middle", _timed(lambda: memory.rows(done.id, done.rows // 2, 100))),
            ("rows of one store (first 100)", _timed(lambda: memory.rows(done.id, 0, 100, {"store": store}))),
            ("rows containing a word (first 100)", _timed(lambda: memory.rows(done.id, 0, 100, contains="kettle"))),
            ("search the memory for two words", _timed(lambda: memory.search("revenue kettle"))),
            ("question: total revenue by region", _timed(lambda: memory.ask("total revenue by region", planner,
                                                                             done.id))),
            ("question: how are we doing?", _timed(lambda: memory.ask("how are we doing?", planner, done.id))),
            ("every row out to CSV", _timed(lambda: memory.export(done.id, Path(folder) / "out.csv"), repeat=1)),
        ]
        size = (Path(folder) / "memory.duckdb").stat().st_size / (1024 * 1024)
        source = written.path.stat().st_size / (1024 * 1024)
        memory.close()
    lines = [f"Made-up sales report, {done.rows:,} rows, {written.path.suffix} ({source:.1f} MB).", "",
             "| step | time |", "|---|---|",
             f"| remember it (read, profile, categorise, brief, index) | {remembered:.1f} s |",
             f"| remember the same file again | {again:.0f} ms |"]
    lines += [f"| {name} | {ms:.1f} ms |" for name, ms in measures]
    peak = _peak_mb()
    lines += ["", f"Memory file: {size:.1f} MB."
              + (f" Peak memory of the process: {peak:.0f} MB." if peak is not None else "")]
    return "\n".join(lines)
