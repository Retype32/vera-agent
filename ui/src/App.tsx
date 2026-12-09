import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";
import { Ask } from "./components/Ask";
import { Audit } from "./components/Audit";
import { Investigate } from "./components/Investigate";
import { Memory } from "./components/Memory";
import { Reading } from "./components/Reading";
import { plural } from "./format";
import type { Answer, CaseFile, Report } from "./types";

type Mode = "workspace" | "library";
type Tab = "reading" | "ask" | "investigate" | "audit";

export function App() {
  const [mode, setMode] = useState<Mode>("workspace");
  const [reports, setReports] = useState<Report[]>([]);
  const [current, setCurrent] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("reading");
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
      const report = await api.upload(file);
      setReports((all) => [...all.filter((r) => r.id !== report.id), report]);
      setCurrent(report.id);
      setMode("workspace");
      setTab("reading");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  const report = reports.find((r) => r.id === current) ?? null;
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
            <p>Reads any report. Every figure is computed, never guessed.</p>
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
                  {r.file_name} · {plural(r.rows, "row")}
                </span>
              </button>
            ))}
            <button className="chip add" disabled={busy} onClick={() => picker.current?.click()}>
              {busy ? "Reading…" : reports.length ? "+ Add a report" : "Choose a report"}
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
              <h2>Drop a report here</h2>
              <p>
                Excel (.xlsx, .xls) or CSV, in whatever layout it was exported. Vera finds the table, works out what the
                columns are, and checks its reading against the report's own totals before answering anything.
              </p>
            </section>
          )}

          {report && (
            <main>
              <div className="tabs" role="tablist">
                {(
                  [
                    ["reading", "What I read"],
                    ["ask", "Ask"],
                    ["investigate", "Investigate"],
                    ["audit", "Worth a look"],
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
            </main>
          )}
        </>
      )}
    </div>
  );
}
