"""Start the local browser application; the portable bundle needs no system Python."""

from __future__ import annotations

import argparse
import errno
import logging
import threading
import webbrowser

import uvicorn

from vera.server import create_app
from vera.session import Session, choose_planner


class _PortWords(logging.Filter):
    """Says in words what the web server logs as an operating system error when it cannot listen."""

    def __init__(self, host: str, port: int) -> None:
        super().__init__()
        self.host, self.port = host, port

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, OSError):
            record.msg = port_problem(record.msg, self.host, self.port)
        return True


def port_problem(exc: OSError, host: str, port: int) -> str:
    """Why Vera cannot listen there, and what to do about it."""
    if exc.errno == errno.EADDRINUSE:
        other = port + 1 if port < 65535 else port - 1
        return (f"Port {port} is already in use, perhaps by a Vera that is still running: try "
                f"http://127.0.0.1:{port} in your browser. To start another one, add --port {other}.")
    return f"Vera cannot listen on {host}, port {port}: {exc.strerror or exc}. Try another one with --port."


def explain_port_problems(host: str, port: int) -> None:
    logging.getLogger("uvicorn.error").addFilter(_PortWords(host, port))


def main() -> int:
    parser = argparse.ArgumentParser(description="Start Vera on this computer.")
    parser.add_argument("--planner", choices=("baseline", "auto", "llm"), default="baseline")
    parser.add_argument("--model", default=None, help="Local Ollama model tag (optional)")
    parser.add_argument("--port", type=int, default=8756)
    parser.add_argument("--no-browser", action="store_true", help="Run without opening the default browser")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")

    explain_port_problems("127.0.0.1", args.port)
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
