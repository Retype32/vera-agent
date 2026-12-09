import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api";
import { plural } from "../format";
import type {
  Answer,
  MemoryBrief,
  MemoryColumn,
  MemoryHit,
  MemoryInfo,
  RememberedReport,
  RememberOutcome,
} from "../types";
import { DataTable } from "./DataTable";
import { RichText } from "./RichText";

type SearchMode = "hybrid" | "lexical" | "dense";

export function Memory() {
  const [info, setInfo] = useState<MemoryInfo | null>(null);
  const [reports, setReports] = useState<RememberedReport[]>([]);
  const [outcomes, setOutcomes] = useState<RememberOutcome[]>([]);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [brief, setBrief] = useState<MemoryBrief | null>(null);
  const [columns, setColumns] = useState<MemoryColumn[]>([]);
  const [loadingInspector, setLoadingInspector] = useState(false);

  const [query, setQuery] = useState("");
  const [mode, setMode] = useState<SearchMode>("hybrid");
  const [hits, setHits] = useState<MemoryHit[]>([]);
  const [searching, setSearching] = useState(false);
  const [searchedQuery, setSearchedQuery] = useState<string | null>(null);

  const [question, setQuestion] = useState("");
  const [targetReport, setTargetReport] = useState("");
  const [asking, setAsking] = useState(false);
  const [answers, setAnswers] = useState<Answer[]>([]);

  const picker = useRef<HTMLInputElement>(null);

  async function refresh() {
    try {
      const [meta, list] = await Promise.all([api.memoryInfo(), api.memoryList()]);
      setInfo(meta);
      setReports(list);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }

  useEffect(() => {
    void refresh();
  }, []);

  async function handleUpload(file: File) {
    setUploading(true);
    setError(null);
    try {
      const res = await api.memoryUpload(file);
      setOutcomes(res);
      await refresh();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setUploading(false);
    }
  }

  async function toggleInspect(id: string) {
    if (selectedId === id) {
      setSelectedId(null);
      setBrief(null);
      setColumns([]);
      return;
    }
    setSelectedId(id);
    setLoadingInspector(true);
    setError(null);
    try {
      const [b, cols] = await Promise.all([api.memoryBrief(id), api.memoryColumns(id)]);
      setBrief(b);
      setColumns(cols);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setLoadingInspector(false);
    }
  }

  async function handleForget(id: string) {
    setError(null);
    try {
      await api.memoryForget(id);
      if (selectedId === id) {
        setSelectedId(null);
        setBrief(null);
        setColumns([]);
      }
      if (targetReport === id) setTargetReport("");
      await refresh();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }

  async function runSearch(qText: string, selectedMode: SearchMode = mode) {
    const trimmed = qText.trim();
    if (!trimmed) return;
    setSearching(true);
    setError(null);
    try {
      const res = await api.memorySearch(trimmed, selectedMode, 10);
      setHits(res);
      setSearchedQuery(trimmed);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setSearching(false);
    }
  }

  async function runAsk(qText: string) {
    const trimmed = qText.trim();
    if (!trimmed || asking) return;
    setAsking(true);
    setError(null);
    setQuestion("");
    try {
      const ans = await api.memoryAsk(trimmed, targetReport || undefined);
      setAnswers((prev) => [...prev, ans]);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
      setQuestion(trimmed);
    } finally {
      setAsking(false);
    }
  }

  const inspected = reports.find((r) => r.id === selectedId) ?? null;

  return (
    <div className="memory-view">
      <section className="card memory-head">
        <div className="memory-head-row">
          <div>
            <h2>Report Library &amp; Hybrid RAG</h2>
            <p className="muted">
              Remember multi-sheet workbooks in DuckDB, search schemas and values via lexical + vector RRF, and
              auto-route questions with verified plans.
            </p>
          </div>
          <div className="memory-actions">
            {info && (
              <span className="pill" title="Active vector embedder for dense and hybrid search">
                Embedder: {info.embedder}
              </span>
            )}
            <span className="pill">{plural(reports.length, "remembered sheet")}</span>
            <button className="primary" disabled={uploading} onClick={() => picker.current?.click()}>
              {uploading ? "Indexing…" : "+ Remember workbook / CSV"}
            </button>
            <input
              ref={picker}
              type="file"
              hidden
              accept=".xlsx,.xlsm,.xls,.xlsb,.ods,.csv,.tsv,.txt"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void handleUpload(f);
                e.target.value = "";
              }}
            />
          </div>
        </div>
        {outcomes.length > 0 && (
          <ul className="outcome-list">
            {outcomes.map((o, idx) => (
              <li key={idx} className={`outcome ${o.status}`}>
                <span className="tag">{o.status}</span>
                <strong>{o.sheet ? `${o.file_name} · ${o.sheet}` : o.file_name}</strong>
                <span className="muted">
                  {o.status === "skipped"
                    ? o.detail
                    : `${plural(o.rows, "row")} · ${o.category}${o.seconds ? ` · ${o.seconds}s` : ""}`}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      {error && (
        <div className="banner error" role="alert">
          {error}
          <button onClick={() => setError(null)} aria-label="Dismiss">
            ×
          </button>
        </div>
      )}

      <div className="memory-grid">
        <section className="card">
          <h3>Remembered sheets</h3>
          {reports.length === 0 ? (
            <p className="muted">No sheets remembered yet. Upload an Excel workbook or CSV above to build your library.</p>
          ) : (
            <ul className="mem-list">
              {reports.map((r) => (
                <li key={r.id} className={`mem-item${selectedId === r.id ? " active" : ""}`}>
                  <div className="mem-item-main">
                    <strong>{r.title || r.file_name}</strong>
                    <small>
                      {r.file_name}
                      {r.sheet ? ` · sheet: ${r.sheet}` : ""} · {plural(r.rows, "row")}
                    </small>
                  </div>
                  <div className="mem-item-actions">
                    <span className="pill">{r.category}</span>
                    <button onClick={() => void toggleInspect(r.id)}>
                      {selectedId === r.id ? "Hide" : "Inspect"}
                    </button>
                    <button onClick={() => void handleForget(r.id)} title="Remove from memory">
                      Forget
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="card">
          <div className="search-head">
            <h3>Hybrid Search</h3>
            <div className="mode-toggle" role="group" aria-label="Retrieval mode">
              {(
                [
                  ["hybrid", "Hybrid (RRF)"],
                  ["lexical", "Lexical"],
                  ["dense", "Dense"],
                ] as const
              ).map(([m, label]) => (
                <button
                  key={m}
                  className={mode === m ? "on" : ""}
                  onClick={() => {
                    setMode(m);
                    if (searchedQuery) void runSearch(searchedQuery, m);
                  }}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
          <form
            className="inline-form"
            onSubmit={(e) => {
              e.preventDefault();
              void runSearch(query);
            }}
          >
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search titles, columns, values, or brief facts…"
              aria-label="Search remembered reports"
            />
            <button className="primary" disabled={searching || !query.trim()}>
              {searching ? "Searching…" : "Search"}
            </button>
          </form>
          {searchedQuery !== null && (
            <div className="hits">
              {hits.length === 0 ? (
                <p className="muted">No remembered report matched “{searchedQuery}”.</p>
              ) : (
                hits.map((h, i) => (
                  <div key={`${h.report_id}-${h.kind}-${h.ref}-${i}`} className="hit">
                    <div className="hit-top">
                      <strong>{h.sheet ? `${h.file_name} · ${h.sheet}` : h.file_name}</strong>
                      <span className="pill">
                        {h.kind}
                        {h.ref ? `: ${h.ref}` : ""}
                      </span>
                      <span className="score-pill">
                        {h.score.toFixed(mode === "hybrid" ? 4 : 2)}
                        {mode === "hybrid" &&
                          ` (lex ${(h.lexical_score ?? 0).toFixed(1)} · vec ${(h.dense_score ?? 0).toFixed(2)})`}
                      </span>
                    </div>
                    <p className="muted">{h.text}</p>
                  </div>
                ))
              )}
            </div>
          )}
        </section>
      </div>

      {inspected && (
        <section className="card">
          <h3>
            Brief &amp; Schema: {inspected.title || inspected.file_name}
            {inspected.sheet ? ` (${inspected.sheet})` : ""}
          </h3>
          {loadingInspector ? (
            <p className="muted">Loading stored brief…</p>
          ) : (
            <>
              {brief && (
                <ul className="brief-facts">
                  {brief.facts.map((f, i) => (
                    <li key={i}>
                      <strong>{f.title}:</strong> {f.text}
                    </li>
                  ))}
                </ul>
              )}
              {columns.length > 0 && (
                <DataTable
                  columns={[
                    { name: "name", type: "text", label: "Column" },
                    { name: "role", type: "text", label: "Role" },
                    { name: "type", type: "text", label: "Type" },
                    { name: "category", type: "text", label: "Category" },
                    { name: "total", type: "decimal", label: "Total" },
                    { name: "distinct", type: "int", label: "Distinct" },
                  ]}
                  rows={columns.map((c) => [c.label || c.name, c.role, c.type, c.category ?? "—", c.total, c.distinct])}
                  limit={30}
                />
              )}
            </>
          )}
        </section>
      )}

      <section className="card">
        <div className="ask-lib-head">
          <div>
            <h3>Ask Across Library</h3>
            <p className="muted">
              Leave target set to Auto-route to retrieve the right sheet automatically via Hybrid RRF, or pin one
              sheet.
            </p>
          </div>
          <label className="scope-select">
            <span>Target sheet</span>
            <select value={targetReport} onChange={(e) => setTargetReport(e.target.value)}>
              <option value="">Auto-route across library</option>
              {reports.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.file_name}
                  {r.sheet ? ` · ${r.sheet}` : ""} ({r.category})
                </option>
              ))}
            </select>
          </label>
        </div>

        <form
          className="inline-form"
          onSubmit={(e) => {
            e.preventDefault();
            void runAsk(question);
          }}
        >
          <input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask a question across your remembered reports (e.g., Total stock value by warehouse)…"
            aria-label="Question across report library"
          />
          <button className="primary" disabled={asking || !question.trim() || reports.length === 0}>
            {asking ? "Querying…" : "Ask library"}
          </button>
        </form>

        {answers.length > 0 && (
          <div className="lib-answers">
            {answers.map((a, idx) => (
              <article key={idx} className={`answer ${a.status}`}>
                <p className="question">{a.question}</p>
                {a.status !== "answered" ? (
                  <p className="declined">
                    <span className="tag">{a.status === "clarify" ? "Which report?" : "Not answered"}</span>
                    {a.text}
                  </p>
                ) : a.rows.length === 0 ? (
                  <RichText text={a.text} />
                ) : (
                  <>
                    {a.text && !a.text.includes(" | ") && <RichText text={a.text} />}
                    <DataTable columns={a.columns} rows={a.rows} limit={50} />
                  </>
                )}
                {a.notes.map((n, i) => (
                  <p key={i} className="muted">
                    {n}
                  </p>
                ))}
                {a.status === "answered" && a.trace.length > 0 && (
                  <details className="work">
                    <summary>How I got this · {plural(a.trace.at(-1)?.row_count ?? 0, "result line")}</summary>
                    {Boolean(a.plan) && <pre>{JSON.stringify(a.plan, null, 2)}</pre>}
                    {a.trace.map((step) => (
                      <div key={step.id}>
                        <h4>Step “{step.id}”</h4>
                        <pre>{step.sql}</pre>
                      </div>
                    ))}
                  </details>
                )}
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
