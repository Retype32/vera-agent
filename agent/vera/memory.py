"""The memory: every report Vera has read, kept on disk, ready to be asked about again.

One DuckDB file (`work/memory.duckdb`) holds three things:

* each report's rows, one table per sheet, as loaded by the core;
* a catalogue: what each report is (file, sheet, rows, kind of report), its profile, its
  categories and its manager's brief, all worked out once when the report is remembered;
* a word index over titles, column names, the values in each column and the brief, so a
  question can find the report it is about without naming the file.

Why this shape, on a PC with 8 GB of memory and no GPU: one embedded database and no
server; nothing in it needs a model. The slow part of reading (the layout, the profile,
the brief) runs once per file; after that, the brief and any slice of rows come back
from an indexed table in milliseconds, and a file seen before is recognised by its
bytes and not read again. DuckDB's memory and threads are capped (`VERA_MEMORY_LIMIT`,
`VERA_THREADS`) so it shares the machine with a small model.

The word index is plain SQL over a table of terms, scored like a search engine scores
(rarer words count for more) with near spellings matched by Jaro-Winkler similarity. It
uses no DuckDB extension, because an extension has to be downloaded and the machine may
be offline.

The only SQL here is fixed in this module; identifiers come from the report's own
column names through `quote`, values are parameters.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import os
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from vera import core, insights
from vera import log as conversation_log
from vera.agent import Agent, Answer
from vera.categorize import REPORT_NAMES, Categories, categorize
from vera.core import CoreError
from vera.insights import Brief
from vera.paths import work_dir
from vera.planner.base import Planner, Turn
from vera.profile import Profile
from vera.report import Report, ingest_all, report_id
from vera.retrieve import MIN_DENSE_COSINE, Embedder, choose_embedder, rrf_fuse
from vera.store import Store, plain, quote

#: Values of a column put in the word index, at most.
INDEXED_VALUES = 1000
#: Distinct dimension values embedded into `mem_embeddings` per column, at most.
EMBEDDED_VALUES = 100
#: Rows handed back in one slice, at most.
MAX_SLICE = 5000
#: Files read as one unnamed sheet, without asking the core for a list of sheets.
_TEXT_FILES = {".csv", ".tsv", ".txt"}
#: How close a near spelling must be to count (Jaro-Winkler, 0 to 1).
NEAR = 0.92
#: How much a match counts, by where it was found.
WEIGHTS = {"report": 3.0, "column": 2.0, "value": 2.0, "fact": 1.0}

_STOP = frozenset("""
a an the and or of in on at to for from by per with is are was were be been has have had do does did how many much
what which who whose where when that this these those it its there their than as each every all any some more most
less over under show list give me tell about report reports total sum average our we us i my can you please
""".split())
_SIZE = re.compile(r"^\d+(\.\d+)?\s*(KB|MB|GB|KiB|MiB|GiB)$", re.IGNORECASE)

_SCHEMA = [
    """CREATE TABLE IF NOT EXISTS mem_reports (
        id VARCHAR PRIMARY KEY, file_digest VARCHAR, file_name VARCHAR, sheet VARCHAR, table_name VARCHAR,
        rows BIGINT,
        title VARCHAR, category VARCHAR, confidence DOUBLE, added_at TIMESTAMP, seconds DOUBLE,
        layout VARCHAR, profile VARCHAR, categories VARCHAR, brief VARCHAR)""",
    """CREATE TABLE IF NOT EXISTS mem_terms (
        term VARCHAR, report_id VARCHAR, kind VARCHAR, ref VARCHAR, text VARCHAR, weight DOUBLE)""",
    """CREATE TABLE IF NOT EXISTS mem_embeddings (
        report_id VARCHAR, kind VARCHAR, ref VARCHAR, text VARCHAR, model VARCHAR, vector VARCHAR)""",
]


def terms(text: str) -> list[str]:
    """The words of `text` worth indexing or searching for."""
    found = []
    for word in re.split(r"[\W_]+", str(text).lower()):
        if len(word) >= 2 and word not in _STOP and word not in found:
            found.append(word)
    return found


@dataclass
class Remembered:
    """What happened to one sheet when a file was remembered."""

    id: str | None
    file_name: str
    sheet: str | None
    #: "new", "known" (the same bytes were remembered before) or "skipped".
    status: str
    detail: str = ""
    rows: int = 0
    category: str = ""
    seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Hit:
    report_id: str
    file_name: str
    sheet: str | None
    #: "report", "column", "value" or "fact".
    kind: str
    #: The column (for "column" and "value") or the fact (for "fact") the words were found in.
    ref: str
    text: str
    score: float
    words: list[str] = field(default_factory=list)
    mode: str = "lexical"
    lexical_score: float = 0.0
    dense_score: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class Memory:
    def __init__(
        self,
        path: Path | str | None = None,
        embedder: Embedder | None = None,
        *,
        use_embeddings: bool = True,
    ) -> None:
        if path is None:
            path = work_dir() / "memory.duckdb"
        self.path = str(path)
        self.store = Store(path)
        limit = os.environ.get("VERA_MEMORY_LIMIT", "1GB")
        if _SIZE.match(limit):
            self.store.db.execute(f"SET memory_limit = '{limit}'")
        threads = os.environ.get("VERA_THREADS", "")
        if threads.isdigit() and int(threads) > 0:
            self.store.db.execute(f"SET threads = {int(threads)}")
        for statement in _SCHEMA:
            self.store.db.execute(statement)
        self.embedder: Embedder | None = (
            None if not use_embeddings else (embedder if embedder is not None else choose_embedder())
        )
        self._reports: dict[str, Report] = {}
        self._briefs: dict[str, Brief] = {}
        self._vec_cache: dict[str, list[tuple[str, str, str | None, str, str, str, list[float]]]] = {}
        self.history: dict[str, list[Turn]] = {}
        self.session_id: str = uuid.uuid4().hex[:10]
        self._turns: dict[str, int] = {}

    def close(self) -> None:
        self.store.db.close()

    # ------------------------------------------------------------ remember --

    def remember(self, path: Path, sheets: list[str] | None = None, use_library: bool = True) -> list[Remembered]:
        """Read every sheet of `path` (or the ones named) into memory. A file seen before is not read again."""
        path = Path(path)
        content = path.read_bytes()
        digest = report_id(content)
        if not sheets:
            # The same bytes seen before: nothing to read, not even the list of sheets.
            seen = self.store.query(
                "SELECT id, sheet, rows, category FROM mem_reports WHERE file_digest = ? ORDER BY id", [digest])[1]
            if seen:
                return [Remembered(r[0], path.name, r[1], "known", "remembered before", r[2], r[3]) for r in seen]
        if path.suffix.lower() in _TEXT_FILES:
            listed = [{"name": None, "filled": len(content.strip())}]
        else:
            try:
                listed = core.sheets(path)
            except CoreError as exc:
                return [Remembered(None, path.name, None, "skipped", str(exc))]
        if sheets:
            wanted = {s.lower() for s in sheets}
            missing = wanted - {(s["name"] or "").lower() for s in listed}
            if missing:
                names = ", ".join(s["name"] or "(csv)" for s in listed)
                raise ValueError(f"no sheet named {', '.join(sorted(missing))} in {path.name} (sheets: {names})")
            listed = [s for s in listed if (s["name"] or "").lower() in wanted]
        done = []
        for sheet in listed:
            name = sheet["name"]
            if not sheet["filled"]:
                done.append(Remembered(None, path.name, name, "skipped", "the sheet is empty"))
                continue
            key = report_id(content, name)
            known = self.store.query("SELECT rows, category FROM mem_reports WHERE id = ?", [key])[1]
            if known:
                done.append(Remembered(key, path.name, name, "known", "remembered before", known[0][0],
                                       known[0][1]))
                continue
            started = time.perf_counter()
            try:
                found = ingest_all(self.store, path, name, use_library, content=content)
            except CoreError as exc:
                done.append(Remembered(None, path.name, name, "skipped", str(exc)))
                continue
            for number, report in enumerate(found, start=1):
                part = name if len(found) == 1 else f"{name + ' ' if name else ''}table {number}"
                if not report.rows:
                    self.store.db.execute(f"DROP TABLE IF EXISTS {quote(report.table)}")
                    done.append(Remembered(None, path.name, part, "skipped", "no table with data rows was found"))
                    continue
                categories = categorize(report.profile, report.file_name)
                brief = insights.build(self.store, report, categories=categories)
                seconds = time.perf_counter() - started
                self._save(report, digest, part, categories, brief, seconds)
                done.append(Remembered(report.id, path.name, part, "new", "", report.rows, categories.report,
                                       round(seconds, 3)))
        return done

    def _save(self, report: Report, digest: str, sheet: str | None, categories: Categories, brief: Brief,
              seconds: float) -> None:
        entries, embed_rows = self._build_index(report, sheet, categories, brief)
        db = self.store.db
        db.execute("BEGIN")
        try:
            db.execute("DELETE FROM mem_terms WHERE report_id = ?", [report.id])
            db.execute("DELETE FROM mem_embeddings WHERE report_id = ?", [report.id])
            db.execute("DELETE FROM mem_reports WHERE id = ?", [report.id])
            db.execute(
                "INSERT INTO mem_reports VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [report.id, digest, report.file_name, sheet, report.table, report.rows, report.profile.title,
                 categories.report, categories.confidence, dt.datetime.now(), seconds,
                 json.dumps(report.layout), json.dumps(report.profile.to_dict()),
                 json.dumps(categories.to_dict()), json.dumps(brief.to_dict())])
            if entries:
                db.executemany("INSERT INTO mem_terms VALUES (?, ?, ?, ?, ?, ?)", entries)
            if embed_rows:
                db.executemany("INSERT INTO mem_embeddings VALUES (?, ?, ?, ?, ?, ?)", embed_rows)
            db.execute("COMMIT")
        except Exception:
            db.execute("ROLLBACK")
            raise
        self._reports[report.id] = report
        self._briefs[report.id] = brief
        self._vec_cache.clear()

    def _collect_index(self, report: Report, sheet: str | None, categories: Categories,
                       brief: Brief) -> tuple[list[tuple], list[tuple[str, str, str, str]]]:
        entries: list[tuple] = []
        descriptors: list[tuple[str, str, str, str]] = []
        seen: set[tuple[str, str, str]] = set()
        seen_desc: set[tuple[str, str, str]] = set()

        def add(text: str, kind: str, ref: str, shown: str | None = None, *, embed: bool = True) -> None:
            for term in terms(text):
                if (term, kind, ref) not in seen:
                    seen.add((term, kind, ref))
                    entries.append((term, report.id, kind, ref, shown or text, WEIGHTS[kind]))
            if embed and text.strip():
                display = shown or text
                key = (kind, ref, display)
                if key not in seen_desc:
                    seen_desc.add(key)
                    descriptors.append((kind, ref, display, text))

        about = " ".join(filter(None, [report.profile.title, report.file_name, sheet, categories.report,
                                       REPORT_NAMES[categories.report], report.profile.row_label]))
        add(about, "report", "", report.profile.title or report.file_name)
        for column in report.profile.columns:
            words = " ".join([column.name.replace("_", " "), column.header, column.label, *column.synonyms,
                              categories.of(column.name) or ""])
            add(words, "column", column.name, column.label or column.header)
            if column.role in ("dimension", "id", "text", "flag") and column.type == "text":
                q = quote(column.name)
                _, values = self.store.query(
                    f"SELECT DISTINCT {q} FROM {quote(report.table)} WHERE {q} IS NOT NULL LIMIT {INDEXED_VALUES}")
                embed_vals = column.role != "id" and len(values) <= EMBEDDED_VALUES
                for (value,) in values:
                    add(str(value), "value", column.name, str(value), embed=embed_vals)
        for fact in brief.facts:
            add(fact.text, "fact", fact.kind, fact.title)
        return entries, descriptors

    def _embed_descriptors(self, report_id_str: str,
                           descriptors: list[tuple[str, str, str, str]]) -> list[tuple]:
        if self.embedder is None or not descriptors:
            return []
        vectors = self.embedder.embed([d[3] for d in descriptors])
        return [
            (report_id_str, kind, ref, shown, self.embedder.name, json.dumps([round(x, 6) for x in vec]))
            for (kind, ref, shown, _), vec in zip(descriptors, vectors, strict=True)
        ]

    def _build_index(self, report: Report, sheet: str | None, categories: Categories,
                     brief: Brief) -> tuple[list[tuple], list[tuple]]:
        entries, descriptors = self._collect_index(report, sheet, categories, brief)
        return entries, self._embed_descriptors(report.id, descriptors)

    def _ensure_embeddings(self) -> None:
        if self.embedder is None:
            return
        rows = self.store.query(
            "SELECT r.id, r.sheet, r.table_name, r.file_name, r.layout, r.profile, r.categories, r.brief "
            "FROM mem_reports r "
            "WHERE NOT EXISTS (SELECT 1 FROM mem_embeddings e WHERE e.report_id = r.id AND e.model = ?)",
            [self.embedder.name],
        )[1]
        if not rows:
            return
        all_rows: list[tuple] = []
        for rid, sheet, table_name, file_name, layout_j, profile_j, cat_j, brief_j in rows:
            report = Report(
                id=rid, table=table_name, file_name=file_name,
                layout=json.loads(layout_j), profile=Profile.from_dict(json.loads(profile_j)), rows=0,
            )
            categories = Categories.from_dict(json.loads(cat_j))
            brief = Brief.from_dict(json.loads(brief_j))
            _, descriptors = self._collect_index(report, sheet, categories, brief)
            all_rows.extend(self._embed_descriptors(rid, descriptors))
        if all_rows:
            self.store.db.executemany("INSERT INTO mem_embeddings VALUES (?, ?, ?, ?, ?, ?)", all_rows)
            self._vec_cache.clear()

    # -------------------------------------------------------------- recall --

    def reports(self) -> list[dict[str, Any]]:
        names, rows = self.store.query(
            "SELECT id, file_name, sheet, title, category, rows, added_at FROM mem_reports ORDER BY added_at, id")
        return [{k: plain(v) for k, v in zip(names, row, strict=True)} for row in rows]

    def resolve(self, key: str) -> str:
        """A report id from an id, the start of one, a file name or `file:sheet`."""
        rows = self.store.query(
            "SELECT id FROM mem_reports WHERE id = ? OR starts_with(id, ?) OR lower(file_name) = lower(?) "
            "OR lower(file_name || ':' || coalesce(sheet, '')) = lower(?) ORDER BY id",
            [key, key, key, key])[1]
        found = sorted({r[0] for r in rows})
        if len(found) == 1:
            return found[0]
        if not found:
            known = ", ".join(f"{r['id']} ({r['file_name']}{':' + r['sheet'] if r['sheet'] else ''})"
                              for r in self.reports()[:8]) or "none yet"
            raise KeyError(f"No report '{key}' in memory. Remembered: {known}.")
        raise KeyError(f"'{key}' could mean {len(found)} reports: {', '.join(found)}. Give more of the id.")

    def _row(self, report_id: str, column: str) -> Any:
        found = self.store.query(f"SELECT {column} FROM mem_reports WHERE id = ?", [report_id])[1]
        if not found:
            raise KeyError(f"No report '{report_id}' in memory.")
        return found[0][0]

    def report(self, key: str) -> Report:
        """A remembered report, rebuilt from the catalogue without reading the file again."""
        report_id = self.resolve(key)
        if report_id not in self._reports:
            names, rows = self.store.query(
                "SELECT id, table_name, file_name, layout, profile, rows FROM mem_reports WHERE id = ?", [report_id])
            row = dict(zip(names, rows[0], strict=True))
            self._reports[report_id] = Report(
                id=row["id"], table=row["table_name"], file_name=row["file_name"], layout=json.loads(row["layout"]),
                profile=Profile.from_dict(json.loads(row["profile"])), rows=row["rows"])
        return self._reports[report_id]

    def brief(self, key: str) -> Brief:
        report_id = self.resolve(key)
        if report_id not in self._briefs:
            self._briefs[report_id] = Brief.from_dict(json.loads(self._row(report_id, "brief")))
        return self._briefs[report_id]

    def categories(self, key: str) -> Categories:
        return Categories.from_dict(json.loads(self._row(self.resolve(key), "categories")))

    def summary(self, key: str) -> dict[str, Any]:
        """What a report is, in one look: the catalogue entry, its kind and its headline."""
        report_id = self.resolve(key)
        names, rows = self.store.query(
            "SELECT id, file_name, sheet, title, category, confidence, rows, added_at, seconds "
            "FROM mem_reports WHERE id = ?", [report_id])
        data = {k: plain(v) for k, v in zip(names, rows[0], strict=True)}
        data["kind"] = REPORT_NAMES.get(data["category"], data["category"])
        data["headline"] = next((f.text for f in self.brief(report_id).facts if f.kind == "headline"), "")
        return data

    def columns(self, key: str) -> list[dict[str, Any]]:
        report = self.report(key)
        categories = self.categories(report.id)
        return [{"name": c.name, "label": c.label, "type": c.type, "role": c.role,
                 "category": categories.of(c.name), "total": c.total, "min": c.min, "max": c.max,
                 "distinct": c.distinct, "values": c.values, "note": c.note} for c in report.profile.columns]

    def rows(self, key: str, offset: int = 0, limit: int = 100, where: dict[str, str] | None = None,
             contains: str | None = None, columns: list[str] | None = None) -> dict[str, Any]:
        """A slice of a report's rows: by position, by column value, or rows holding some text."""
        report = self.report(key)
        known = {c.name: c for c in report.profile.columns}
        chosen = columns or list(known)
        for name in [*chosen, *(where or {})]:
            if name not in known:
                close = [n for n in known if n.startswith(name[:3])][:5] or list(known)[:5]
                raise ValueError(f"no column called '{name}' in {report.file_name} (columns include: "
                                 f"{', '.join(close)})")
        conditions, params = [], []
        for name, value in (where or {}).items():
            conditions.append(f"CAST({quote(name)} AS VARCHAR) = ?")
            params.append(str(value))
        if contains:
            texts = [quote(c.name) for c in report.profile.columns if c.type == "text"]
            if texts:
                conditions.append("(" + " OR ".join(f"{t} ILIKE ?" for t in texts) + ")")
                params += [f"%{contains}%"] * len(texts)
        sql_where = f" WHERE {' AND '.join(conditions)}" if conditions else ""
        table = quote(report.table)
        total = self.store.query(f"SELECT count(*) FROM {table}{sql_where}", params)[1][0][0]
        limit = max(0, min(int(limit), MAX_SLICE))
        names, rows = self.store.query(
            f"SELECT _row, {', '.join(quote(c) for c in chosen)} FROM {table}{sql_where} ORDER BY _row "
            f"LIMIT {limit} OFFSET {max(0, int(offset))}", params)
        return {"report_id": report.id, "columns": names, "rows": [[plain(v) for v in r] for r in rows],
                "offset": offset, "matching": total}

    def export(self, key: str, out: Path) -> int:
        """Every row of a report, as CSV. Returns the number of rows written."""
        report = self.report(key)
        names = ", ".join(quote(c.name) for c in report.profile.columns)
        self.store.db.execute(
            f"COPY (SELECT _row, {names} FROM {quote(report.table)} ORDER BY _row) TO '{_sql_path(out)}' "
            "(HEADER, DELIMITER ',')")
        return report.rows

    def _lexical_search(self, asked: list[str], limit: int) -> list[Hit]:
        rows = self.store.query(
            """
            WITH q AS (SELECT unnest(?::VARCHAR[]) AS asked),
            matched AS (
                SELECT q.asked, t.report_id, t.kind, t.ref, t.text, t.weight,
                       CASE WHEN t.term = q.asked THEN 1.0
                            WHEN starts_with(t.term, q.asked) THEN 0.8
                            ELSE 0.7 END AS closeness
                FROM q JOIN mem_terms t
                  ON t.term = q.asked
                  OR (length(q.asked) >= 4 AND (starts_with(t.term, q.asked)
                      OR jaro_winkler_similarity(t.term, q.asked) >= ?))),
            df AS (SELECT asked, count(DISTINCT report_id) AS df FROM matched GROUP BY asked),
            n AS (SELECT greatest(count(*), 1) AS n FROM mem_reports),
            best AS (
                SELECT asked, report_id, kind, ref, text, max(weight * closeness) AS w
                FROM matched GROUP BY ALL)
            SELECT b.report_id, r.file_name, r.sheet, b.kind, b.ref, b.text,
                   sum(b.w * ln(1 + n.n / df.df)) AS score, list(DISTINCT b.asked ORDER BY b.asked) AS words
            FROM best b JOIN df USING (asked) JOIN mem_reports r ON r.id = b.report_id, n
            GROUP BY ALL ORDER BY score DESC, b.report_id, b.kind, b.ref LIMIT ?
            """, [asked, NEAR, int(limit)])[1]
        return [
            Hit(
                r[0], r[1], r[2], r[3], r[4], r[5], round(float(r[6]), 4), list(r[7]),
                mode="lexical", lexical_score=round(float(r[6]), 4),
            )
            for r in rows
        ]

    def _dense_search(self, query_text: str, limit: int, words: list[str]) -> list[Hit]:
        if self.embedder is None or not query_text.strip():
            return []
        self._ensure_embeddings()
        model_name = self.embedder.name
        cached = self._vec_cache.get(model_name)
        if cached is None:
            rows = self.store.query(
                "SELECT e.report_id, r.file_name, r.sheet, e.kind, e.ref, e.text, e.vector "
                "FROM mem_embeddings e JOIN mem_reports r ON r.id = e.report_id WHERE e.model = ?",
                [model_name],
            )[1]
            cached = []
            for rid, fname, sheet, kind, ref, text, vec_json in rows:
                vec = json.loads(vec_json)
                norm = math.sqrt(sum(x * x for x in vec))
                if norm > 0.0:
                    cached.append((rid, fname, sheet, kind, ref, text, [x / norm for x in vec]))
            self._vec_cache[model_name] = cached
        if not cached:
            return []
        q_raw = self.embedder.embed([query_text])[0]
        q_norm = math.sqrt(sum(x * x for x in q_raw))
        if q_norm == 0.0:
            return []
        q_vec = [x / q_norm for x in q_raw]
        scored: list[Hit] = []
        for rid, fname, sheet, kind, ref, text, vec in cached:
            sim = sum(a * b for a, b in zip(q_vec, vec, strict=True))
            if sim < MIN_DENSE_COSINE:
                continue
            weighted = round(sim * (1.0 + 0.08 * WEIGHTS.get(kind, 1.0)), 4)
            scored.append(
                Hit(
                    rid, fname, sheet, kind, ref, text, weighted, list(words),
                    mode="dense", dense_score=round(sim, 4),
                )
            )
        scored.sort(key=lambda h: (-h.score, h.report_id, h.kind, h.ref, h.text))
        return scored[: int(limit)]

    def search(self, text: str, limit: int = 10, mode: str = "hybrid") -> list[Hit]:
        """Where in memory `text` matches: lexical, dense embeddings, or hybrid Reciprocal Rank Fusion."""
        if mode not in ("hybrid", "lexical", "dense"):
            raise ValueError(f"Unknown search mode '{mode}'. Choose hybrid, lexical, or dense.")
        asked = terms(text)
        if not asked:
            return []
        if mode == "lexical":
            return self._lexical_search(asked, limit)
        if mode == "dense":
            return self._dense_search(" ".join(asked), limit, asked)
        pool = max(int(limit) * 5, 50)
        lex = self._lexical_search(asked, pool)
        den = self._dense_search(" ".join(asked), pool, asked) if self.embedder is not None else []
        if not den:
            return lex[:limit]
        return rrf_fuse(lex, den, limit=int(limit))

    def best_report(self, text: str, mode: str = "hybrid") -> tuple[str | None, list[tuple[str, float]]]:
        """The report a question is most likely about, and every candidate with its score."""
        scores: dict[str, float] = {}
        for hit in self.search(text, limit=200, mode=mode):
            scores[hit.report_id] = scores.get(hit.report_id, 0.0) + hit.score
        ranked = sorted(scores.items(), key=lambda kv: -kv[1])
        if not ranked:
            everything = self.reports()
            return (everything[0]["id"] if len(everything) == 1 else None), []
        if len(ranked) > 1 and math.isclose(ranked[0][1], ranked[1][1], rel_tol=0.05):
            return None, ranked
        return ranked[0][0], ranked

    def forget(self, key: str) -> None:
        report_id = self.resolve(key)
        table = self._row(report_id, "table_name")
        db = self.store.db
        db.execute("DELETE FROM mem_terms WHERE report_id = ?", [report_id])
        db.execute("DELETE FROM mem_embeddings WHERE report_id = ?", [report_id])
        db.execute("DELETE FROM mem_reports WHERE id = ?", [report_id])
        db.execute(f"DROP TABLE IF EXISTS {quote(table)}")
        self._reports.pop(report_id, None)
        self._briefs.pop(report_id, None)
        self._vec_cache.clear()
        self.history.pop(report_id, None)
        self._turns.pop(report_id, None)

    # ----------------------------------------------------------------- ask --

    def ask(self, question: str, planner: Planner, key: str | None = None) -> Answer:
        """Answer a question about one remembered report: the one named, or the one the question is about."""
        if key is None:
            chosen, ranked = self.best_report(question)
            if chosen is None:
                if not ranked and not self.reports():
                    return Answer("cannot_answer", "Nothing is in memory yet. Remember a report first.",
                                  question, planner.name)
                options = ranked[:4] if ranked else [(r["id"], 0.0) for r in self.reports()[:4]]
                listed = "; ".join(f"{rid} ({self._describe(rid)})" for rid, _ in options)
                return Answer("clarify", f"Which report do you mean? {listed}.", question, planner.name)
        else:
            chosen = self.resolve(key)
        report = self.report(chosen)
        agent = Agent(self.store, planner, briefs=self._brief_for, wording_chat=getattr(planner, "chat", None))
        history = self.history.setdefault(report.id, [])
        prior = len(history)
        started = time.perf_counter()
        answer = agent.ask(report, question, history)
        elapsed = time.perf_counter() - started
        if answer.status in ("answered", "chat"):
            history.append(Turn(question, answer.plan, answer.text))
            del history[:-8]
        if key is None:
            answer.notes.insert(0, f"From {self._describe(report.id)}.")
        turn = self._turns.get(report.id, 0) + 1
        self._turns[report.id] = turn
        conversation_log.record_turn(
            report,
            answer,
            session_id=self.session_id,
            turn=turn,
            seconds=elapsed,
            source="memory",
            history_turns=prior,
        )
        return answer

    def _brief_for(self, report: Report, measure: str | None, groups: list[str]) -> Brief:
        """The stored brief when the question names nothing in particular; a fresh one narrowed to it otherwise."""
        stored = self.brief(report.id)
        if (measure is None or measure == stored.measure) and not groups:
            return stored
        return insights.build(self.store, report, measure, groups or None, self.categories(report.id))

    def _describe(self, report_id: str) -> str:
        found = self.store.query("SELECT file_name, sheet, category FROM mem_reports WHERE id = ?", [report_id])[1]
        if not found:
            return report_id
        file_name, sheet, category = found[0]
        return f"{file_name}{', sheet ' + sheet if sheet else ''}, {REPORT_NAMES.get(category, category)}"


def _sql_path(path: Path) -> str:
    """A file path as an SQL string literal's contents. COPY cannot take its target as a parameter."""
    text = str(Path(path).resolve())
    if "'" in text or "\0" in text:
        raise ValueError("the output path may not contain a quote")
    return text
