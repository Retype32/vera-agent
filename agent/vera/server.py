"""The web service behind the page. It listens on this machine only.

    POST /api/reports                  upload a report file → what it is
    GET  /api/reports                  the reports loaded in this session
    GET  /api/reports/{id}             one report: layout, profile, checks
    POST /api/reports/{id}/profile     a person's corrections; remembered for next time
    POST /api/reports/{id}/ask         {"question": …} → an answer with its work
    GET  /api/reports/{id}/audit       things worth a look
    GET  /api/reports/{id}/rows        ?rows=11,12 → those file rows, as loaded
    POST /api/reports/{id}/solve       {"column", "target", …} → rows adding up to a figure

    The memory: reports kept on disk between runs (see `vera.memory`).
    POST   /api/memory                 upload a workbook or CSV → every sheet remembered
    GET    /api/memory                 what is remembered
    GET    /api/memory/search?q=…      where words appear: reports, columns, values, brief
    POST   /api/memory/ask             {"question", "report"?} → an answer; the report is found if not named
    GET    /api/memory/{id}            one report in a look: kind, rows, headline
    GET    /api/memory/{id}/columns    its columns, roles and categories
    GET    /api/memory/{id}/brief      the manager's brief
    GET    /api/memory/{id}/rows       ?offset=&limit=&contains=&where=col:value → a slice of rows
    DELETE /api/memory/{id}            forget it
"""

from __future__ import annotations

import re
import tempfile
import threading
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from vera import audit as audits
from vera import core
from vera import profile as profiles
from vera.core import CoreError
from vera.investigate import investigate as run_investigation
from vera.memory import Memory
from vera.paths import REPO
from vera.session import Session
from vera.store import plain, quote

MAX_UPLOAD = 50 * 1024 * 1024
ALLOWED = {".xlsx", ".xlsm", ".xls", ".xlsb", ".ods", ".csv", ".tsv", ".txt"}


class Question(BaseModel):
    question: str = Field(max_length=2000)


class InvestigateRequest(BaseModel):
    question: str = Field(max_length=2000)
    max_steps: int = Field(default=4, ge=1, le=6)


class Edits(BaseModel):
    columns: dict[str, dict[str, Any]] = Field(default_factory=dict)
    row_label: str | None = None
    notes: str | None = None


class MemoryQuestion(BaseModel):
    question: str = Field(max_length=2000)
    report: str | None = Field(default=None, max_length=200)


class SolveRequest(BaseModel):
    column: str
    target: str
    tolerance: str | None = None
    max_items: int = Field(default=3, ge=1, le=4)


def create_app(session: Session | None = None, memory: Memory | None = None) -> FastAPI:
    session = session or Session()
    app = FastAPI(title="Vera", docs_url=None, redoc_url=None, openapi_url=None)
    kept: dict[str, Memory] = {"memory": memory} if memory else {}
    mem_lock = threading.RLock()
    session_lock = threading.RLock()

    def mem() -> Memory:
        """The memory is opened on first use, so a session that never uses it never touches the disk."""
        with mem_lock:
            if "memory" not in kept:
                kept["memory"] = Memory()
            return kept["memory"]

    async def received(file: UploadFile) -> tuple[str, bytes]:
        name = Path(file.filename or "report").name
        suffix = Path(name).suffix.lower()
        if suffix not in ALLOWED:
            raise HTTPException(415, f"'{suffix}' files are not supported. Use Excel (.xlsx, .xls) or CSV.")
        content = await file.read(MAX_UPLOAD + 1)
        if len(content) > MAX_UPLOAD:
            raise HTTPException(413, "The file is larger than 50 MB.")
        return re.sub(r"[^A-Za-z0-9._ -]", "_", name) or f"report{suffix}", content

    def report_or_404(report_id: str):
        report = session.reports.get(report_id)
        if report is None:
            raise HTTPException(404, "No such report in this session.")
        return report

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "planner": session.planner.name, "reports": len(session.reports)}

    @app.post("/api/reports")
    async def upload(file: UploadFile = File(...)) -> dict[str, Any]:  # noqa: B008
        safe, content = await received(file)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / safe
            path.write_bytes(content)
            with session_lock:
                try:
                    report = session.load(path)
                except CoreError as exc:
                    raise HTTPException(422, f"I could not read a table from that file: {exc}") from exc
                return report.to_dict()

    @app.get("/api/reports")
    def reports() -> list[dict[str, Any]]:
        return [{"id": r.id, "file_name": r.file_name, "title": r.profile.title, "rows": r.rows}
                for r in session.reports.values()]

    @app.get("/api/reports/{report_id}")
    def report(report_id: str) -> dict[str, Any]:
        return report_or_404(report_id).to_dict()

    @app.post("/api/reports/{report_id}/profile")
    def edit_profile(report_id: str, edits: Edits) -> dict[str, Any]:
        with session_lock:
            report = report_or_404(report_id)
            try:
                profiles.apply_edits(report.profile, edits.model_dump(exclude_none=True))
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            profiles.remember(report.profile)
            return report.to_dict()

    @app.post("/api/reports/{report_id}/ask")
    def ask(report_id: str, body: Question) -> dict[str, Any]:
        with session_lock:
            report_or_404(report_id)
            return session.ask(report_id, body.question).to_dict()

    @app.post("/api/reports/{report_id}/investigate")
    def investigate_report(report_id: str, body: InvestigateRequest) -> dict[str, Any]:
        with session_lock:
            rep = report_or_404(report_id)
            case = run_investigation(
                session.store, rep, body.question, session.planner,
                max_steps=body.max_steps, wording_chat=getattr(session.planner, "chat", None),
            )
            return case.to_dict()

    @app.get("/api/reports/{report_id}/audit")
    def audit(report_id: str) -> list[dict[str, Any]]:
        with session_lock:
            return [f.to_dict() for f in audits.run(session.store, report_or_404(report_id))]

    @app.get("/api/reports/{report_id}/rows")
    def rows(report_id: str, rows: str) -> dict[str, Any]:
        with session_lock:
            report = report_or_404(report_id)
            try:
                wanted = [int(r) for r in rows.split(",") if r.strip()][:200]
            except ValueError as exc:
                raise HTTPException(422, "rows must be numbers separated by commas") from exc
            if not wanted:
                return {"columns": [], "rows": []}
            marks = ", ".join("?" for _ in wanted)
            names, found = session.store.query(
                f"SELECT * FROM {quote(report.table)} WHERE _row IN ({marks}) ORDER BY _row", wanted)
            return {"columns": names, "rows": [[plain(v) for v in row] for row in found]}

    @app.post("/api/reports/{report_id}/solve")
    def solve(report_id: str, body: SolveRequest) -> dict[str, Any]:
        with session_lock:
            report = report_or_404(report_id)
            column = report.profile.column(body.column)
            if column is None or column.type not in ("int", "decimal"):
                raise HTTPException(422, "Choose a column of amounts.")
            _, found = session.store.query(
                f"SELECT _row, {quote(column.name)} FROM {quote(report.table)} WHERE {quote(column.name)} IS NOT NULL")
            items = [{"id": row[0], "amount": f"{row[1]:.2f}"} for row in found]
            try:
                return core.solve(items, body.target.replace(",", ""), body.tolerance, body.max_items)
            except CoreError as exc:
                raise HTTPException(422, str(exc)) from exc

    # ------------------------------------------------------------ memory --

    def known(report_id: str) -> str:
        with mem_lock:
            try:
                return mem().resolve(report_id)
            except KeyError as exc:
                raise HTTPException(404, exc.args[0]) from exc

    @app.post("/api/memory")
    async def remember(file: UploadFile = File(...)) -> list[dict[str, Any]]:  # noqa: B008
        safe, content = await received(file)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / safe
            path.write_bytes(content)
            with mem_lock:
                return [r.to_dict() for r in mem().remember(path)]

    @app.get("/api/memory")
    def remembered() -> list[dict[str, Any]]:
        with mem_lock:
            return mem().reports()

    @app.get("/api/memory/info")
    def memory_info() -> dict[str, Any]:
        with mem_lock:
            m = mem()
            return {"embedder": m.embedder.name if m.embedder else "none", "reports": len(m.reports())}

    @app.get("/api/memory/search")
    def search(
        q: str = Query(max_length=500),
        limit: int = Query(default=10, ge=1, le=100),
        mode: str = Query(default="hybrid", pattern="^(hybrid|lexical|dense)$"),
    ) -> list[dict[str, Any]]:
        with mem_lock:
            return [h.to_dict() for h in mem().search(q, limit, mode=mode)]

    @app.post("/api/memory/ask")
    def ask_memory(body: MemoryQuestion) -> dict[str, Any]:
        with mem_lock:
            report_id = known(body.report) if body.report else None
            return mem().ask(body.question, session.planner, report_id).to_dict()

    @app.get("/api/memory/{report_id}")
    def remembered_one(report_id: str) -> dict[str, Any]:
        with mem_lock:
            return mem().summary(known(report_id))

    @app.get("/api/memory/{report_id}/columns")
    def remembered_columns(report_id: str) -> list[dict[str, Any]]:
        with mem_lock:
            return mem().columns(known(report_id))

    @app.get("/api/memory/{report_id}/brief")
    def remembered_brief(report_id: str) -> dict[str, Any]:
        with mem_lock:
            return mem().brief(known(report_id)).to_dict()

    @app.get("/api/memory/{report_id}/rows")
    def remembered_rows(report_id: str, offset: int = Query(default=0, ge=0),
                        limit: int = Query(default=100, ge=0, le=5000), contains: str | None = None,
                        where: list[str] = Query(default=[])) -> dict[str, Any]:  # noqa: B008
        pairs = {}
        for item in where:
            column, sep, value = item.partition(":")
            if not sep:
                raise HTTPException(422, f"where takes column:value, not '{item}'")
            pairs[column] = value
        with mem_lock:
            try:
                return mem().rows(known(report_id), offset, limit, pairs or None, contains)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc

    @app.delete("/api/memory/{report_id}")
    def forget(report_id: str) -> dict[str, Any]:
        with mem_lock:
            mem().forget(known(report_id))
            return {"ok": True}

    @app.exception_handler(CoreError)
    async def core_failed(_, exc: CoreError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=500)

    dist = REPO / "ui" / "dist"
    if dist.exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/")
        def index() -> FileResponse:
            return FileResponse(dist / "index.html")
    else:
        @app.get("/")
        def not_built() -> JSONResponse:
            return JSONResponse({"detail": "The page is not built. Run `npm install && npm run build` in ui/."})

    return app
