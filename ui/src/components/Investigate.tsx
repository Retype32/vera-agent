import { useState } from "react";
import { api, ApiError } from "../api";
import { plural } from "../format";
import type { CaseFile, Cell, Report } from "../types";
import { DataTable } from "./DataTable";
import { RichText } from "./RichText";

interface Props {
  report: Report;
  caseFile: CaseFile | null;
  onCaseFile: (c: CaseFile) => void;
}

function starters(report: Report): string[] {
  const cols = report.profile.columns;
  const variance = cols.find((c) => /diff|variance|short|refund|discount/i.test(c.name) && c.role === "measure");
  const measure = variance ?? cols.find((c) => c.role === "measure" && c.total !== null && c.total !== "0");
  const group = cols.find((c) => c.role === "dimension" && c.distinct > 1);
  const name = (label: string) => label.toLowerCase().replace(/\.$/, "");
  const out: string[] = [];
  if (variance) {
    out.push(`Investigate what drives ${name(variance.label)}`);
  }
  if (measure) {
    out.push(`What drives total ${name(measure.label)}?`);
  }
  if (measure && group) {
    out.push(`Break down ${name(measure.label)} anomalies across ${name(group.label)}`);
  }
  if (out.length === 0) {
    out.push("Investigate key patterns and anomalies in this report");
  }
  return out;
}

export function Investigate({ report, caseFile, onCaseFile }: Props) {
  const [question, setQuestion] = useState("");
  const [budget, setBudget] = useState(4);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [evidence, setEvidence] = useState<{ columns: string[]; rows: Cell[][] } | null>(null);

  async function run(qText: string) {
    const trimmed = qText.trim();
    if (!trimmed || busy) return;
    setBusy(true);
    setError(null);
    setEvidence(null);
    try {
      const cf = await api.investigate(report.id, trimmed, budget);
      onCaseFile(cf);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="investigate-view">
      <section className="card">
        <h3>Bounded Multi-Step Investigation</h3>
        <p className="muted">
          Runs a capped sequence of verified query steps (plan → inspect result → drill-down → traceable source
          rows) to build an auditable Case File.
        </p>
        <form
          className="investigate-controls"
          onSubmit={(e) => {
            e.preventDefault();
            void run(question);
          }}
        >
          <input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask a diagnostic question (e.g., Investigate what drives total diff)…"
            aria-label="Investigation question"
          />
          <label className="budget">
            <span>Step budget</span>
            <select value={budget} onChange={(e) => setBudget(Number(e.target.value))}>
              <option value={2}>2 steps</option>
              <option value={3}>3 steps</option>
              <option value={4}>4 steps</option>
              <option value={6}>6 steps</option>
            </select>
          </label>
          <button className="primary" disabled={busy || !question.trim()}>
            {busy ? "Investigating…" : "Investigate"}
          </button>
        </form>
        {!caseFile && (
          <div className="starters" style={{ marginTop: 12, marginBottom: 0 }}>
            <p className="muted">Try a diagnostic question:</p>
            {starters(report).map((s) => (
              <button
                key={s}
                onClick={() => {
                  setQuestion(s);
                  void run(s);
                }}
              >
                {s}
              </button>
            ))}
          </div>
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

      {caseFile && (
        <section className="card">
          <div className="case-header">
            <div>
              <h3>Case File: {caseFile.question}</h3>
              <small>
                Planner: {caseFile.planner} · {caseFile.budget_used} / {caseFile.budget_max} verified steps ·{" "}
                {caseFile.seconds.toFixed(2)}s
              </small>
            </div>
            <span className={`verdict ${caseFile.status === "completed" ? "good" : "bad"}`}>
              {caseFile.status === "completed" ? "Completed" : caseFile.status}
            </span>
          </div>

          <RichText text={caseFile.conclusion} />

          {caseFile.source_rows.length > 0 && (
            <div style={{ marginTop: 10 }}>
              {!evidence ? (
                <button onClick={() => void api.rows(report.id, caseFile.source_rows).then(setEvidence)}>
                  Show {plural(caseFile.source_rows.length, "evidence row")} from the file
                </button>
              ) : (
                <DataTable
                  columns={evidence.columns.map((name) => ({ name }))}
                  rows={evidence.rows}
                  caption="Traceable evidence rows from the report file"
                />
              )}
            </div>
          )}

          <div className="timeline">
            {caseFile.steps.map((s) => (
              <article key={s.step} className="step-card">
                <div className="step-head">
                  <span className="step-badge">Step {s.step}</span>
                  <span className="muted">{s.status}</span>
                </div>
                <p>
                  <strong>{s.hypothesis}</strong>
                </p>
                <p className="muted">Query: “{s.question}”</p>
                {s.rows.length > 0 ? (
                  <DataTable columns={s.columns} rows={s.rows} limit={12} />
                ) : (
                  <p className="muted">{s.summary}</p>
                )}
                {(s.plan || s.trace.length > 0) && (
                  <details className="work">
                    <summary>Verified Plan &amp; SQL</summary>
                    {Boolean(s.plan) && <pre>{JSON.stringify(s.plan, null, 2)}</pre>}
                    {s.trace.map((t) => (
                      <div key={t.id}>
                        <h4>
                          Step “{t.id}” · {plural(t.row_count, "line")}
                        </h4>
                        <pre>{t.sql}</pre>
                      </div>
                    ))}
                  </details>
                )}
              </article>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
