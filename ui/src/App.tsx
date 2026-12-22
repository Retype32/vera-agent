import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";
import { Ask } from "./components/Ask";
import { Audit } from "./components/Audit";
import { Compare } from "./components/Compare";
import { Investigate } from "./components/Investigate";
import { Memory } from "./components/Memory";
import { Reading } from "./components/Reading";
import { plural } from "./format";
import type { Answer, CaseFile, Report } from "./types";

type Mode = "workspace" | "library";
type Tab = "reading" | "ask" | "investigate" | "audit" | "compare";

export function App() {
  const [mode, setMode] = useState<Mode>("workspace");
  const [reports, setReports] = useState<Report[]>([]);
  const [current, setCurrent] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("reading");
  const [demoQuestions, setDemoQuestions] = useState<Record<string, string[]>>({});
  const [planner, setPlanner] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  // Conversations and investigations live here so that switching tabs does not lose them.
  const [conversations, setConversations] = useState<Record<string, Answer[]>>({});
  const [caseFiles, setCaseFiles] = useState<Record<string, CaseFile | null>>({});
  const picker = useRef<HTMLInputElement>(null);

  useEffect(() => {
    api.health().then((h) => setPlanner(h.planner)).catch((e: ApiError) => setError(e.message));
  }, []);

  async function load(file: File) {
    setBusy(true);
    setError(null);
    try {
      const { others = [], ...report } = await api.upload(file);
      const found = [report, ...others];
      setReports((all) => [...all.filter((r) => found.every((f) => f.id !== r.id)), ...found]);
      setCurrent(report.id);
      setMode("workspace");
      setTab("reading");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function loadDemo() {
    setBusy(true);
    setError(null);
    try {
      const { report: sample, questions } = await api.demo();
      setReports((all) => [...all.filter((r) => r.id !== sample.id), sample]);
      setDemoQuestions((all) => ({ ...all, [sample.id]: questions }));
      setCurrent(sample.id);
      setMode("workspace");
      setTab("reading");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  const report = reports.find((r) => r.id === current) ?? null;
  const isDemo = report !== null && Boolean(demoQuestions[report.id]);
  const replace = (updated: Report) => setReports((all) => all.map((r) => (r.id === updated.id ? updated : r)));

  return (
    <div
      className={`app${dragging ? " dragging" : ""}`}
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        const file = e.dataTransfer.files[0];
        if (file) void load(file);
      }}
    >
      <header className="top">
        <div className="brand">
          <span className="mark">V</span>
          <div>
            <h1>Vera</h1>
            <p>Local report analysis with checked query results.</p>
          </div>
        </div>
        <div className="status">
          <div className="mode-switch" role="tablist" aria-label="Workspace mode">
            <button role="tab" aria-selected={mode === "workspace"} onClick={() => setMode("workspace")}>
              Workspace
            </button>
            <button role="tab" aria-selected={mode === "library"} onClick={() => setMode("library")}>
              Library (Memory)
            </button>
          </div>
          <span className="pill local" title="Nothing leaves this computer">
            On this machine only
          </span>
          {planner && (
            <span className="pill" title="What turns a question into a query">
              {planner === "baseline" ? "No language model (rules)" : planner.replace("llm:", "Model: ")}
            </span>
          )}
        </div>
      </header>

      {mode === "library" ? (
        <Memory />
      ) : (
        <>
          <nav className="reports">
            {reports.map((r) => (
              <button key={r.id} className={r.id === current ? "chip on" : "chip"} onClick={() => setCurrent(r.id)}>
                <strong>{r.profile.title ?? r.file_name}</strong>
                <span>
                  {r.file_name}
                  {r.layout.source.table ? ` · table ${r.layout.source.table}` : ""} · {plural(r.rows, "row")}
                </span>
              </button>
            ))}
            <button className="chip add" disabled={busy} onClick={() => picker.current?.click()}>
              {busy ? "Reading…" : reports.length ? "+ Add a report" : "Choose a report"}
            </button>
            <button className="chip add demo-chip" disabled={busy} onClick={() => void loadDemo()}>
              Try synthetic demo
            </button>
            <input
              ref={picker}
              type="file"
              hidden
              accept=".xlsx,.xlsm,.xls,.xlsb,.ods,.csv,.tsv,.txt"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) void load(file);
                e.target.value = "";
              }}
            />
          </nav>

          {error && (
            <div className="banner error" role="alert">
              {error}
              <button onClick={() => setError(null)} aria-label="Dismiss">
                ×
              </button>
            </div>
          )}

          {!report && (
            <section className="empty">
              <h2>Analyse a report</h2>
              <p>
                Excel (.xlsx, .xls) or CSV, in whatever layout it was exported. Vera finds the table, works out what the
                columns are, and checks its reading against the report's own totals before answering anything.
              </p>
              <div className="demo-intro">
                <h3>Explore Vera in two minutes</h3>
                <p>Load a fictional retail report, ask questions, inspect the checked SQL and identify a duplicate.
                  No uploads or language model required.</p>
                <button className="primary" disabled={busy} onClick={() => void loadDemo()}>
                  {busy ? "Loading…" : "Start interactive demo"}
                </button>
              </div>
            </section>
          )}

          {report && (
            <main>
              {isDemo && (
                <section className="demo-guide" aria-label="Synthetic report walkthrough">
                  <div>
                    <span className="demo-label">Synthetic data · {report.rows} rows</span>
                    <h2>Explore the evidence</h2>
                    <p>Follow the report from ingestion to checked answers and audit findings.</p>
                  </div>
                  <div className="demo-steps">
                    <button className={tab === "reading" ? "on" : ""} onClick={() => setTab("reading")}>
                      Inspect report
                    </button>
                    <button className={tab === "ask" ? "on" : ""} onClick={() => setTab("ask")}>
                      Ask & verify
                    </button>
                    <button className={tab === "audit" ? "on" : ""} onClick={() => setTab("audit")}>
                      Find the duplicate
                    </button>
                  </div>
                  <small>In Ask, choose a suggested question and expand “How I got this”. Try the profit question:
                    this report does not include profit.</small>
                </section>
              )}
              <div className="tabs" role="tablist">
                {(
                  [
                    ["reading", "What I read"],
                    ["ask", "Ask"],
                    ["investigate", "Investigate"],
                    ["audit", "Worth a look"],
                    ["compare", "Compare"],
                  ] as const
                ).map(([key, label]) => (
                  <button key={key} role="tab" aria-selected={tab === key} onClick={() => setTab(key)}>
                    {label}
                  </button>
                ))}
              </div>
              {tab === "reading" && <Reading key={report.id} report={report} onSaved={replace} />}
              {tab === "ask" && (
                <Ask
                  key={report.id}
                  report={report}
                  demoQuestions={demoQuestions[report.id]}
                  answers={conversations[report.id] ?? []}
                  onAnswer={(a) => setConversations((c) => ({ ...c, [report.id]: [...(c[report.id] ?? []), a] }))}
                />
              )}
              {tab === "investigate" && (
                <Investigate
                  key={report.id}
                  report={report}
                  caseFile={caseFiles[report.id] ?? null}
                  onCaseFile={(cf) => setCaseFiles((c) => ({ ...c, [report.id]: cf }))}
                />
              )}
              {tab === "audit" && <Audit key={report.id} report={report} />}
              {tab === "compare" && (
                <Compare key={report.id} report={report} others={reports.filter((r) => r.id !== report.id)} />
              )}
            </main>
          )}
        </>
      )}
    </div>
  );
}
