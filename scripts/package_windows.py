"""Assemble a relocatable Windows x64 ZIP from the CI Python, Rust and UI builds."""

from __future__ import annotations

import hashlib
import json
import shutil
import struct
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

from build_demo import build

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "release"
NAME = "vera-windows-x64"
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache", ".ruff_cache", "site-packages")


def copy_python(runtime: Path) -> None:
    base = Path(sys.base_prefix)
    version = f"{sys.version_info.major}{sys.version_info.minor}"
    runtime.mkdir()
    for name in ("python.exe", "python3.dll", f"python{version}.dll", "LICENSE.txt"):
        shutil.copy2(base / name, runtime / name)
    for dll in base.glob("vcruntime*.dll"):
        shutil.copy2(dll, runtime / dll.name)
    shutil.copytree(base / "DLLs", runtime / "DLLs", ignore=IGNORE)
    shutil.copytree(base / "Lib", runtime / "Lib", ignore=IGNORE)
    site = runtime / "Lib" / "site-packages"
    site.mkdir()
    projects = tomllib.loads((ROOT / "agent" / "pyproject.toml").read_text(encoding="utf-8"))
    subprocess.run(
        [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--only-binary=:all:",
         "--no-compile", "--target", str(site), *projects["project"]["dependencies"]],
        check=True,
    )
    # pip target installs console-script wrappers in bin/ that point to the CI interpreter.
    # The bundle launches via python -m, so keep only the importable package files.
    for scripts in ("bin", "Scripts"):
        shutil.rmtree(site / scripts, ignore_errors=True)
    # Windows path isolation resolves everything relative to the extracted runtime.
    (runtime / f"python{version}._pth").write_text(
        ".\nDLLs\nLib\nLib/site-packages\n../agent\nimport site\n", encoding="ascii",
    )
    frozen = subprocess.check_output(
        [sys.executable, "-m", "pip", "list", "--path", str(site), "--format=freeze"],
        text=True,
    )
    (runtime / "THIRD-PARTY-PYTHON.txt").write_text(frozen, encoding="utf-8")


def make_zip(stage: Path, archive: Path) -> Path:
    """Clamp old Python/toolchain file timestamps to ZIP's supported date range."""
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=6, strict_timestamps=False) as output:
        for path in sorted(stage.rglob("*")):
            if path.is_file():
                output.write(path, path.relative_to(stage.parent).as_posix())
    return archive


def copy_notices(stage: Path) -> None:
    """The licences of what the folder carries: the page's packages and the core's crates."""
    # Keep licenses of bundled frontend dependencies, where present.
    notices = stage / "third-party"
    notices.mkdir()
    for package in ("react", "react-dom", "scheduler"):
        for license_path in (ROOT / "ui" / "node_modules" / package).glob("LICENSE*"):
            shutil.copy2(license_path, notices / f"{package}-{license_path.name}")
    # Preserve licenses supplied by the Rust dependencies from the build registry.
    metadata = json.loads(subprocess.check_output(
        ["cargo", "metadata", "--locked", "--format-version", "1",
         "--manifest-path", str(ROOT / "core" / "Cargo.toml")], text=True,
    ))
    for package in metadata["packages"]:
        if package.get("source") is None:
            continue
        folder = Path(package["manifest_path"]).parent
        for path in folder.iterdir():
            if path.is_file() and path.name.upper().startswith(("LICENSE", "COPYING", "NOTICE")):
                shutil.copy2(path, notices / f"{package['name']}-{package['version']}-{path.name}")


def main() -> None:
    if sys.platform != "win32" or struct.calcsize("P") != 8:
        raise SystemExit("Build this package on a Windows x64 runner.")
    OUT.mkdir(exist_ok=True)
    stage = OUT / NAME
    if stage.exists():
        raise SystemExit("Release staging already exists; start with a clean checkout.")
    stage.mkdir()
    copy_python(stage / "runtime")
    (stage / "bin").mkdir()
    shutil.copy2(ROOT / "core" / "target" / "release" / "vera-core.exe", stage / "bin" / "vera-core.exe")
    shutil.copytree(ROOT / "agent" / "vera", stage / "agent" / "vera", ignore=IGNORE)
    shutil.copytree(ROOT / "ui" / "dist", stage / "ui" / "dist")
    shutil.copytree(ROOT / "sql", stage / "sql")
    for filename in ("LICENSE", "README.md", "run_vera.bat"):
        shutil.copy2(ROOT / filename, stage / filename)
    shutil.copy2(ROOT / "docs" / "install.md", stage / "START-HERE.md")
    copy_notices(stage)
    build(OUT / "vera-demo.html")
    shutil.copy2(OUT / "vera-demo.html", stage / "vera-demo.html")
    archive = make_zip(stage, OUT / f"{NAME}.zip")
    assets = [archive, OUT / "vera-demo.html"]
    (OUT / "SHA256SUMS.txt").write_text("".join(
        f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n" for path in assets
    ), encoding="ascii", newline="\n")
    print(f"Built {archive.name} ({archive.stat().st_size / 1024**2:.1f} MiB)")


if __name__ == "__main__":
    main()
