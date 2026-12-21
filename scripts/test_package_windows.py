"""Regression test for portable archive timestamps and relocatable ZIP paths."""

from __future__ import annotations

import os
import zipfile
from pathlib import Path

from package_windows import make_zip


def test_archive_clamps_legacy_timestamps(tmp_path: Path) -> None:
    staging = tmp_path / "vera-windows-x64"
    staging.mkdir()
    old = staging / "old-runtime-file.txt"
    old.write_text("synthetic packaging test", encoding="utf-8")
    os.utime(old, (315532700, 315532700))  # Just before 1980.
    archive = make_zip(staging, tmp_path / "portable.zip")
    with zipfile.ZipFile(archive) as opened:
        assert opened.namelist() == ["vera-windows-x64/old-runtime-file.txt"]
        assert opened.read(opened.namelist()[0]).decode() == "synthetic packaging test"
        assert opened.getinfo(opened.namelist()[0]).date_time[0] >= 1980
