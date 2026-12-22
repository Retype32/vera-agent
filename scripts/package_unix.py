"""Assemble a folder for macOS or Linux that runs without installing Python, Rust or Node.

The Python inside is the relocatable build published by python-build-standalone, fetched
by `uv`: a Python taken from the system or from a virtual environment holds absolute
paths and stops working when the folder is moved. The core, the page and the rules are
the ones already built in this checkout.
"""

from __future__ import annotations

import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
from pathlib import Path

from build_demo import build
from package_windows import copy_notices

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "release"
PYTHON = "3.12"
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache", ".ruff_cache")

RUN = """#!/bin/sh
# Start Vera on this computer. Nothing is installed; delete the folder to remove it.
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
unset PYTHONHOME PYTHONPATH
PYTHONNOUSERSITE=1 PYTHONPATH="$here/agent" exec "$here/runtime/bin/python3" -m vera.launcher "$@"
"""


def bundle_name() -> str:
    """`vera-macos-arm64`, `vera-linux-x64`: the system and processor this machine has."""
    system = {"darwin": "macos", "linux": "linux"}[sys.platform]
    machine = platform.machine().lower()
    return f"vera-{system}-" + {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64"}.get(machine, machine)


def copy_python(runtime: Path) -> None:
    with tempfile.TemporaryDirectory() as folder:
        env = {**os.environ, "UV_PYTHON_INSTALL_DIR": folder}
        subprocess.run(["uv", "python", "install", "--no-bin", PYTHON], check=True, env=env)
        found = next(p for p in Path(folder).iterdir() if p.name.startswith("cpython-") and not p.is_symlink())
        shutil.copytree(found, runtime, symlinks=True, ignore=IGNORE)
    project = tomllib.loads((ROOT / "agent" / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    subprocess.run(["uv", "pip", "install", "--python", str(runtime / "bin" / "python3"), "--break-system-packages",
                    "--only-binary", ":all:", *project["dependencies"]], check=True)
    # The commands pip writes hold the path of this machine. Vera is started with `python -m`.
    for script in (runtime / "bin").iterdir():
        if not script.name.startswith("python"):
            script.unlink()


def main() -> None:
    if sys.platform not in ("darwin", "linux"):
        raise SystemExit("This builds the macOS and Linux folders. On Windows use package_windows.py.")
    name = bundle_name()
    stage = OUT / name
    if stage.exists():
        raise SystemExit("Release staging already exists; start with a clean checkout.")
    stage.mkdir(parents=True)
    copy_python(stage / "runtime")
    (stage / "bin").mkdir()
    shutil.copy2(ROOT / "core" / "target" / "release" / "vera-core", stage / "bin" / "vera-core")
    shutil.copytree(ROOT / "agent" / "vera", stage / "agent" / "vera", ignore=IGNORE)
    shutil.copytree(ROOT / "ui" / "dist", stage / "ui" / "dist")
    shutil.copytree(ROOT / "sql", stage / "sql")
    shutil.copy2(ROOT / "LICENSE", stage / "LICENSE")
    shutil.copy2(ROOT / "docs" / "install.md", stage / "START-HERE.md")
    copy_notices(stage)
    build(stage / "vera-demo.html")
    start = stage / "run_vera.sh"
    start.write_text(RUN, encoding="utf-8")
    start.chmod(0o755)
    archive = OUT / f"{name}.tar.gz"
    with tarfile.open(archive, "w:gz", compresslevel=6) as packed:
        packed.add(stage, arcname=name)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (OUT / f"{name}.sha256").write_text(f"{digest}  {archive.name}\n", encoding="ascii")
    print(f"Built {archive.name} ({archive.stat().st_size / 1024**2:.1f} MiB)")


if __name__ == "__main__":
    main()
