import { useState } from "react";
import { api } from "../api";
import { message, plannerWords, plural } from "../format";
import type { CaseFile, Report } from "../types";
import { DataTable } from "./DataTable";
import { FileRows } from "./FileRows";
import { RichText } from "./RichText";

interface Props {
  report: Report;
  caseFile: CaseFile | null;
  onCaseFile: (c: CaseFile) => void;
}

const OUTCOMES: Record<string, string> = {
  completed: "All steps ran",
  partial: "Some steps ran",
  cannot_answer: "Not answered",
};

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

  async function run(qText: string) {
    const trimmed = qText.trim();
    if (!trimmed || busy) return;
    setBusy(true);
    setError(null);
    try {
      const cf = await api.investigate(report.id, trimmed, budget);
      onCaseFile(cf);
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="investigate-view">
      <section className="card">
        <h3>What is behind a figure?</h3>
        <p className="muted">
          Name an amount. I run a few checked queries one after another: its total, who leads it, what is behind the
          leader, and the rows in the file. Every step shows its query.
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
            placeholder="What drives the total?"
            aria-label="Investigation question"
          />
          <label className="budget">
            <span>Steps at most</span>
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
        <div className="starters" style={{ marginTop: 12, marginBottom: 0 }}>
          <p className="muted">For example:</p>
          {starters(report).map((s) => (
            <button
              key={s}
              disabled={busy}
              onClick={() => {
                setQuestion(s);
                void run(s);
              }}
            >
              {s}
            </button>
          ))}
        </div>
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
              <h3>{caseFile.question}</h3>
              <small>
                {plural(caseFile.budget_used, "checked step")} · {plannerWords(caseFile.planner)} ·{" "}
                {caseFile.seconds.toFixed(2)} s
              </small>
            </div>
            <span className={`verdict ${caseFile.status === "completed" ? "good" : "bad"}`}>
              {OUTCOMES[caseFile.status] ?? caseFile.status}
            </span>
          </div>

          <RichText text={caseFile.conclusion} />

          {caseFile.source_rows.length > 0 && (
            <div style={{ marginTop: 10 }}>
              <FileRows
                key={`${caseFile.question} ${caseFile.source_rows.join(",")}`}
                report={report}
                rows={caseFile.source_rows}
                label={`Show ${plural(caseFile.source_rows.length, "row")} from the file`}
              />
            </div>
          )}

          <div className="timeline">
            {caseFile.steps.map((s) => (
              <article key={s.step} className="step-card">
                <div className="step-head">
                  <span className="step-badge">Step {s.step}</span>
                  {s.status !== "answered" && <span className="tag">Not answered</span>}
                </div>
                <p>
                  <strong>{s.hypothesis}</strong>
                </p>
                <p className="muted">Asked: “{s.question}”</p>
                {s.rows.length > 0 ? (
                  <DataTable columns={s.columns} rows={s.rows} limit={12} />
                ) : (
                  <p className="muted">{s.summary}</p>
                )}
                {(s.plan || s.trace.length > 0) && (
                  <details className="work">
                    <summary>The checked plan and its SQL</summary>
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
