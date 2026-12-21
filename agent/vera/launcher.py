"""Start the local browser application; the portable bundle needs no system Python."""

from __future__ import annotations

import argparse
import threading
import webbrowser

import uvicorn

from vera.server import create_app
from vera.session import Session, choose_planner


def main() -> int:
    parser = argparse.ArgumentParser(description="Start Vera on this computer.")
    parser.add_argument("--planner", choices=("baseline", "auto", "llm"), default="baseline")
    parser.add_argument("--model", default=None, help="Local Ollama model tag (optional)")
    parser.add_argument("--port", type=int, default=8756)
    parser.add_argument("--no-browser", action="store_true", help="Run without opening the default browser")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")

    url = f"http://127.0.0.1:{args.port}"
    session = Session(choose_planner(args.planner, model=args.model))
    server = uvicorn.Server(uvicorn.Config(
        create_app(session), host="127.0.0.1", port=args.port, log_level="warning",
    ))
    stopped = threading.Event()

    def open_when_ready() -> None:
        # A failed bind will never open an unrelated service on that port.
        while not stopped.wait(0.1):
            if server.started:
                try:
                    webbrowser.open(url)
                except (OSError, webbrowser.Error):
                    print(f"Open {url} in your browser.", flush=True)
                return

    print(f"Vera: {session.planner.name}. Open {url}. Close this window or press Ctrl+C to stop.", flush=True)
    if not args.no_browser:
        threading.Thread(target=open_when_ready, daemon=True).start()
    try:
        server.run()
    finally:
        stopped.set()
        session.store.db.close()
    return 0 if server.started else 1


if __name__ == "__main__":
    raise SystemExit(main())
