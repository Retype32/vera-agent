import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api";
import { plural } from "../format";
import type { Answer, Cell, Report } from "../types";
import { DataTable } from "./DataTable";
import { RichText } from "./RichText";

interface Props {
  report: Report;
  answers: Answer[];
  demoQuestions?: string[];
  onAnswer: (a: Answer) => void;
}

function suggestions(report: Report): string[] {
  const cols = report.profile.columns;
  const measure = cols.find((c) => c.role === "measure" && c.total !== null && c.total !== "0");
  const group = cols.find((c) => c.role === "dimension" && c.distinct > 1);
  const name = (label: string) => label.toLowerCase().replace(/\.$/, "");
  const out = [
    "What do you see on this report?",
    `How many ${report.profile.row_label === "row" ? "rows" : `${report.profile.row_label}s`} are there?`,
  ];
  if (measure) out.push(`What is the total ${name(measure.label)}?`);
  if (measure && group) {
    out.push(`Total ${name(measure.label)} by ${name(group.label)}`);
    out.push(`Which ${name(group.label)} has the highest total ${name(measure.label)}?`);
  }
  return out;
}

/** One answer: the words, the table, and on request everything that produced them. */
function AnswerCard({ report, answer }: { report: Report; answer: Answer }) {
  const [evidence, setEvidence] = useState<{ columns: string[]; rows: Cell[][] } | null>(null);
  const longText = answer.planner === "briefing" || answer.text.includes("\n");
  const single =
    !longText && answer.status === "answered" && answer.rows.length === 1 && answer.trace.at(-1)?.shape === "summary";
  const final = answer.trace.at(-1);
  const repaired = answer.attempts.filter((a) => a.errors.length > 0);
  const systemNotes = answer.notes.filter((n) => n.startsWith("A manager's question ("));
  const visibleNotes = answer.notes.filter((n) => !n.startsWith("A manager's question ("));

  return (
    <article className={`answer ${answer.status}`}>
      <p className="question">{answer.question}</p>
      {answer.read_as && <p className="read-as">Read as: {answer.read_as}</p>}
      {answer.status === "chat" ? (
        <RichText text={answer.text} />
      ) : answer.status !== "answered" ? (
        <p className="declined">
          <span className="tag">{answer.status === "clarify" ? "I need to check" : "Not answered"}</span>
          {answer.text}
        </p>
      ) : single ? (
        <p className="figure">{answer.text}</p>
      ) : answer.rows.length === 0 ? (
        longText ? <RichText text={answer.text} /> : <p className="figure">{answer.text}</p>
      ) : (
        <>
          {answer.text && !answer.text.includes(" | ") && <RichText text={answer.text} />}
          <DataTable columns={answer.columns} rows={answer.rows} limit={50} />
        </>
      )}
      {visibleNotes.map((n, i) => (
        <p key={i} className="muted">
          {n}
        </p>
      ))}
      {answer.status === "answered" && (
        <details className="work">
          <summary>
            How I got this
            {final && ` · ${plural(final.row_count, "result line")}`}
            {repaired.length > 0 && ` · ${plural(repaired.length, "plan")} corrected first`}
          </summary>
          {systemNotes.map((n, i) => (
            <p key={i} className="muted">
              {n}
            </p>
          ))}
          <p className="muted">
            {answer.plan ? (
              <>
                The question was turned into the plan below by <strong>{answer.planner}</strong>. The plan was checked
                against this report's columns, compiled to SQL, and run. Query results are rendered directly from the computed cells.
              </>
            ) : (
              <>
                Answered using the report's brief and audit rules (<strong>{answer.planner}</strong>). Narrative prose is
                screened for unexpected numbers, but check its factual associations against the evidence.
              </>
            )}
          </p>
          {Boolean(answer.plan) && (
            <>
              <h4>Plan</h4>
              <pre>{JSON.stringify(answer.plan, null, 2)}</pre>
            </>
          )}
          {!!answer.claims?.length && (
            <>
              <h4>Numeric cell evidence</h4>
              <p className="muted">Each claim is bound to the actual query result row, metric and companion values.</p>
              <DataTable
                columns={[{ name: "Step" }, { name: "Result row" }, { name: "Metric" }, { name: "Value" },
                  { name: "Row context" }]}
                rows={answer.claims.map((claim) => [claim.step_id, claim.result_row + 1, claim.column,
                  claim.value, Object.entries(claim.context).map(([k, v]) => `${k}: ${v ?? "—"}`).join("; ")])}
                limit={50}
              />
            </>
          )}
          {answer.trace.map((step) => (
            <div key={step.id}>
              <h4>
                Step “{step.id}” · {plural(step.row_count, "line")}
              </h4>
              <pre>{step.sql}</pre>
              {step.params.length > 0 && <p className="muted">Values passed: {JSON.stringify(step.params)}</p>}
            </div>
          ))}
          {repaired.map((a, i) => (
            <div key={i}>
              <h4>A plan that was refused</h4>
              <ul>
                {a.errors.map((e, j) => (
                  <li key={j}>{e.message}</li>
                ))}
              </ul>
            </div>
          ))}
          {answer.source_rows.length > 0 && !evidence && (
            <button onClick={() => void api.rows(report.id, answer.source_rows).then(setEvidence)}>
              Show these {plural(answer.source_rows.length, "row")} as they are in the file
            </button>
          )}
          {evidence && (
            <DataTable columns={evidence.columns.map((name) => ({ name }))} rows={evidence.rows} caption="From the file" />
          )}
        </details>
      )}
      {answer.status !== "answered" && repaired.length > 0 && (
        <details className="work">
          <summary>What I tried</summary>
          <ul>
            {repaired.flatMap((a) => a.errors).map((e, j) => (
              <li key={j}>{e.message}</li>
            ))}
          </ul>
        </details>
      )}
    </article>
  );
}

export function Ask({ report, answers, demoQuestions, onAnswer }: Props) {
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [answers.length, busy]);

  async function ask(text: string) {
    const q = text.trim();
    if (!q || busy) return;
    setBusy(true);
    setError(null);
    setQuestion("");
    try {
      onAnswer(await api.ask(report.id, q));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
      setQuestion(q);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="ask">
      {!report.profile.checks_passed && (
        <p className="banner warn">
          Some checks on my reading of this file failed (see “What I read”). Answers may be affected.
        </p>
      )}
      {(answers.length === 0 || demoQuestions) && (
        <div className="starters">
          <p className="muted">{demoQuestions ? "Try a guided question:" : "Ask anything this report can answer. For example:"}</p>
          {(demoQuestions ?? suggestions(report)).map((s) => (
            <button key={s} disabled={busy} onClick={() => void ask(s)}>
              {s}
            </button>
          ))}
        </div>
      )}
      <div className="thread">
        {answers.map((a, i) => (
          <AnswerCard key={i} report={report} answer={a} />
        ))}
        {busy && <p className="muted thinking">Thinking through the report…</p>}
        <div ref={end} />
      </div>
      {error && (
        <p className="banner error" role="alert">
          {error}
        </p>
      )}
      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault();
          void ask(question);
        }}
      >
        <input
          autoFocus
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Chat, ask for more detail, or ask a question about this report…"
          aria-label="Your message or question"
        />
        <button className="primary" disabled={busy || !question.trim()}>
          Send
        </button>
      </form>
    </div>
  );
}
