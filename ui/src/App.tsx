import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { Ask } from "./components/Ask";
import { Audit } from "./components/Audit";
import { Compare, type Preset } from "./components/Compare";
import { Investigate } from "./components/Investigate";
import { Memory } from "./components/Memory";
import { Reading } from "./components/Reading";
import { message, plannerWords, plural } from "./format";
import type { Answer, CaseFile, Report } from "./types";

type Mode = "workspace" | "library";
type Tab = "reading" | "ask" | "investigate" | "audit" | "compare";

const DEMO_FILE = "vera-synthetic-retail.csv";
const DEMO_LATER = "retail-week-2.csv";

/** The walkthrough: a tab to open, and what to notice there. */
const STEPS: [Tab, string, string][] = [
  ["reading", "1. Check the reading", "What I took each column to be, and whether the figures agree with each other."],
  ["ask", "2. Ask", "Choose a question, then open “How I got this” to see the query. The report has no profit, so I decline that one."],
  ["audit", "3. Find the double entry", "One row was entered twice on purpose. Open the finding to see both rows."],
  [
    "compare",
    "4. Explain a change",
    "The same report a week later, with the double entry taken out. The net total is 375 higher, and three rows explain it.",
  ],
];

export function App() {
  const [mode, setMode] = useState<Mode>("workspace");
  const [reports, setReports] = useState<Report[]>([]);
  const [current, setCurrent] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("reading");
  const [demoQuestions, setDemoQuestions] = useState<Record<string, string[]>>({});
  const [versions, setVersions] = useState<{ after: string; preset: Preset } | null>(null);
  const [planner, setPlanner] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  // Conversations and investigations live here so that switching tabs does not lose them.
  const [conversations, setConversations] = useState<Record<string, Answer[]>>({});
  const [caseFiles, setCaseFiles] = useState<Record<string, CaseFile | null>>({});
  const picker = useRef<HTMLInputElement>(null);

  useEffect(() => {
    async function resume() {
      try {
        setPlanner((await api.health()).planner);
        // The service keeps its reports when the page is reloaded, so show them again.
        const kept = await api.reports();
        if (kept.length === 0) return;
        const found = await Promise.all(kept.map((r) => api.report(r.id)));
        if (kept.some((r) => r.file_name === DEMO_FILE)) {
          const { report: sample, questions } = await api.demo();
          setDemoQuestions({ [sample.id]: questions });
          if (kept.some((r) => r.file_name === DEMO_LATER)) {
            const { before, after, measure, by } = await api.demoVersions();
            setVersions({ after: after.id, preset: { before: before.id, measure, by } });
          }
        }
        setReports((all) => [...found.filter((f) => all.every((r) => r.id !== f.id)), ...all]);
        setCurrent((id) => id ?? found.at(-1)!.id);
      } catch (e) {
        setError(message(e));
      }
    }
    void resume();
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
      setError(message(e));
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
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }

  async function openStep(step: Tab) {
    const sample = Object.keys(demoQuestions)[0];
    if (step !== "compare") {
      if (sample) setCurrent(sample);
      setTab(step);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const { before, after, measure, by } = await api.demoVersions();
      setReports((all) => [...all.filter((r) => r.id !== before.id && r.id !== after.id), before, after]);
      setVersions({ after: after.id, preset: { before: before.id, measure, by } });
      setCurrent(after.id);
      setTab("compare");
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }

  const report = reports.find((r) => r.id === current) ?? null;
  const demoLoaded = Object.keys(demoQuestions).length > 0;
  const inDemo =
    report !== null && demoLoaded &&
    (Boolean(demoQuestions[report.id]) || report.id === versions?.after || report.id === versions?.preset.before);
  const hint = STEPS.find(([key]) => key === tab)?.[2];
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
            <p>Ask a spreadsheet a question and get a figure you can check.</p>
          </div>
        </div>
        <div className="status">
          <div className="mode-switch" role="tablist" aria-label="Workspace mode">
            <button role="tab" aria-selected={mode === "workspace"} onClick={() => setMode("workspace")}>
              Workspace
            </button>
            <button role="tab" aria-selected={mode === "library"} onClick={() => setMode("library")}>
              Library
            </button>
          </div>
          <span className="pill local" title="Nothing leaves this computer">
            On this machine only
          </span>
          {planner && (
            <span className="pill" title="What turns a question into a query">
              {planner === "baseline" ? "Rules only, no language model" : `Uses ${plannerWords(planner)}`}
            </span>
          )}
        </div>
      </header>

      {mode === "library" ? (
        <Memory />
      ) : (
        <>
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
          <nav className="reports" aria-label="Reports" hidden={!reports.length}>
            {reports.map((r) => (
              <button key={r.id} className={r.id === current ? "chip on" : "chip"} onClick={() => setCurrent(r.id)}>
                <strong>{r.profile.title ?? r.file_name}</strong>
                <span>
                  {[
                    r.profile.title && r.file_name,
                    r.layout.source.table && `table ${r.layout.source.table}`,
                    plural(r.rows, "row"),
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </span>
              </button>
            ))}
            <button className="chip add" disabled={busy} onClick={() => picker.current?.click()}>
              {busy ? "Reading…" : "+ Add a report"}
            </button>
            {!demoLoaded && (
              <button className="chip add" disabled={busy} onClick={() => void loadDemo()}>
                Try the made-up report
              </button>
            )}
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
              <h2>What would you like to know from your report?</h2>
              <p>
                Give me an Excel or CSV file in whatever layout it was exported. I find the table, check my reading
                against the report's own figures, and show the query behind every answer. When I cannot answer, I say so.
              </p>
              <div className="actions">
                <button className="primary" disabled={busy} onClick={() => void loadDemo()}>
                  {busy ? "Reading…" : "Start interactive demo"}
                </button>
                <button disabled={busy} onClick={() => picker.current?.click()}>
                  Choose a report
                </button>
              </div>
              <p className="fine">
                The demo is a made-up shop report and takes about two minutes. You can also drop a file anywhere on this
                page. Nothing leaves this computer.
              </p>
            </section>
          )}

          {report && (
            <main>
              {inDemo && (
                <section className="demo-guide" aria-label="Walkthrough of a made-up report">
                  <h2>A made-up shop report, in four steps</h2>
                  <div className="demo-steps">
                    {STEPS.map(([key, label]) => (
                      <button
                        key={key}
                        className={tab === key ? "on" : ""}
                        aria-current={tab === key ? "step" : undefined}
                        disabled={busy}
                        onClick={() => void openStep(key)}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                  {hint && <p>{hint}</p>}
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
                <Compare
                  key={report.id}
                  report={report}
                  others={reports.filter((r) => r.id !== report.id)}
                  preset={report.id === versions?.after ? versions.preset : undefined}
                  onAdd={() => picker.current?.click()}
                  onDemo={() => void openStep("compare")}
                />
              )}
            </main>
          )}
        </>
      )}
    </div>
  );
}
