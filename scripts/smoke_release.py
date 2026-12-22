"""Exercise the actual extracted portable distribution, on the system it is for, in a path with spaces."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def extract(base: Path) -> tuple[Path, Path]:
    """Unpack the archive built for this system; return its folder and its Python."""
    if sys.platform == "win32":
        with zipfile.ZipFile(ROOT / "release" / "vera-windows-x64.zip") as archive:
            refuse_private(archive.namelist())
            archive.extractall(base)
        return base / "vera-windows-x64", base / "vera-windows-x64" / "runtime" / "python.exe"
    from package_unix import bundle_name

    with tarfile.open(ROOT / "release" / f"{bundle_name()}.tar.gz") as archive:
        refuse_private(archive.getnames())
        archive.extractall(base, filter="tar")
    return base / bundle_name(), base / bundle_name() / "runtime" / "bin" / "python3"


def refuse_private(names: list[str]) -> None:
    for name in names:
        if any(part in {"work", ".git", ".env", ".venv", "node_modules"} for part in Path(name).parts):
            raise AssertionError(f"Unexpected private/build directory: {name}")


def check_runtime() -> None:
    with tempfile.TemporaryDirectory(prefix="Vera release smoke ") as tmp:
        base = Path(tmp)
        run, python = extract(base)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        env = os.environ.copy()
        for key in list(env):
            if key.startswith(("VERA_", "PYTHON")):
                del env[key]
        env.update({
            "PYTHONHOME": str(base / "does not exist"),
            "PYTHONPATH": str(base / "does not exist"),
            "VERA_CONVERSATION_LOG": "off",
        })
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        def get(path: str, body: dict | None = None):
            request = urllib.request.Request(
                url + path,
                data=json.dumps(body).encode() if body is not None else None,
                headers={"Content-Type": "application/json"} if body is not None else {},
            )
            with opener.open(request, timeout=15) as response:
                return response.read()

        # The start script on macOS and Linux; on Windows it waits for a key, so Python is called directly.
        command = [str(python), "-m", "vera.launcher"] if sys.platform == "win32" else [str(run / "run_vera.sh")]
        with (base / "server.log").open("w+", encoding="utf-8") as log:
            process = subprocess.Popen(
                [*command, "--planner", "baseline", "--no-browser", "--port", str(port)],
                cwd=base, env=env, stdout=log, stderr=subprocess.STDOUT,
            )
            try:
                for _ in range(120):
                    if process.poll() is not None:
                        raise RuntimeError("The extracted portable server exited early.")
                    try:
                        health = json.loads(get("/api/health"))
                        break
                    except (urllib.error.URLError, TimeoutError):
                        time.sleep(0.5)
                else:
                    raise RuntimeError("The extracted server did not start.")
                assert health["planner"] == "baseline"
                assert b'<div id="root">' in get("/")
                demo = json.loads(get("/api/demo", {}))
                rid = demo["report"]["id"]
                assert demo["report"]["rows"] == 12
                results = [json.loads(get(f"/api/reports/{rid}/ask", {"question": q})) for q in demo["questions"]]
                assert results[0]["rows"] == [["11100"]]
                assert results[1]["rows"] == [["Alder", "3920"], ["Birch", "4420"], ["Cedar", "2525"]]
                assert results[2]["rows"] == [["Birch", "4550"]]
                assert results[3]["status"] == "cannot_answer"
                assert results[0]["claims"] and results[0]["trace"]
                findings = json.loads(get(f"/api/reports/{rid}/audit"))
                assert any(f["rule"] == "duplicate_rows" and f["rows"] == [8, 9] for f in findings)
                assert (run / "vera-demo.html").exists()
                print("Extracted bundle: real server, UI, demo answers, evidence and audit all passed.")
            except Exception:
                log.seek(0)
                print(log.read())
                raise
            finally:
                process.terminate()
                process.wait(timeout=15)


if __name__ == "__main__":
    check_runtime()
