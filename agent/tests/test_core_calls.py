"""Calling the core: a file it cannot finish must not hold up the caller."""

from __future__ import annotations

import subprocess
import sys

import pytest

from vera import core


def test_a_core_that_takes_too_long_is_a_plain_error(monkeypatch, tmp_path):
    slow = tmp_path / "slow.py"
    slow.write_text("import time; time.sleep(30)")
    real = subprocess.run
    monkeypatch.setattr(core, "TIME_LIMIT", 0.5)
    monkeypatch.setattr(core.subprocess, "run", lambda args, **kw: real([sys.executable, str(slow)], **kw))
    with pytest.raises(core.CoreError, match="took longer than"):
        core.sheets(tmp_path / "any.csv")
