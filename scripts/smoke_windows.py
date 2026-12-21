"""Exercise the actual extracted portable Windows distribution in a path with spaces."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "release" / "vera-windows-x64.zip"


def check_runtime() -> None:
    with tempfile.TemporaryDirectory(prefix="Vera release smoke ") as tmp:
        base = Path(tmp)
        with zipfile.ZipFile(ARCHIVE) as archive:
            for name in archive.namelist():
                parts = Path(name).parts
                if any(part in {"work", ".git", ".env", ".venv", "node_modules"} for part in parts):
                    raise AssertionError(f"Unexpected private/build directory: {name}")
            archive.extractall(base)
        run = base / "vera-windows-x64"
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

        with (base / "server.log").open("w+", encoding="utf-8") as log:
            process = subprocess.Popen(
                [str(run / "runtime" / "python.exe"), "-m", "vera.launcher",
                 "--planner", "baseline", "--no-browser", "--port", str(port)],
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
                print("Extracted Windows bundle: real server, UI, demo answers, evidence and audit all passed.")
            except Exception:
                log.seek(0)
                print(log.read())
                raise
            finally:
                process.terminate()
                process.wait(timeout=15)


if __name__ == "__main__":
    check_runtime()
