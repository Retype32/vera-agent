"""Where things live: the repository's SQL files, the core binary, the working folder."""

from __future__ import annotations

import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SQL_DIR = Path(os.environ.get("VERA_SQL_DIR", REPO / "sql"))


def work_dir() -> Path:
    """The folder for stored reports, learned profiles and logs. Never committed."""
    path = Path(os.environ.get("VERA_WORK_DIR", REPO / "work"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def core_binary() -> Path:
    """The `vera-core` binary: `VERA_CORE`, else the newest build in `core/target`."""
    name = "vera-core.exe" if sys.platform == "win32" else "vera-core"
    override = os.environ.get("VERA_CORE")
    if override:
        return Path(override)
    built = [p for kind in ("release", "debug") if (p := REPO / "core" / "target" / kind / name).exists()]
    packaged = REPO / "bin" / name
    if packaged.exists():
        built.append(packaged)
    if not built:
        raise FileNotFoundError(
            "The core is not built. Run `cargo build --release` in core/, or set VERA_CORE to the binary."
        )
    return max(built, key=lambda p: p.stat().st_mtime)
