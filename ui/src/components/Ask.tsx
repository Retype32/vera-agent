import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { holds, message, plannerWords, plural, suggestions } from "../format";
import type { Answer, Report } from "../types";
import { DataTable } from "./DataTable";
import { FileRows } from "./FileRows";
import { RichText } from "./RichText";

interface Props {
  report: Report;
  answers: Answer[];
  demoQuestions?: string[];
  onAnswer: (a: Answer) => void;
}

/** One answer: the words, the table, and on request everything that produced them. */
function AnswerCard({ report, answer }: { report: Report; answer: Answer }) {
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
        <>
          <p className="declined">
            <span className="tag">{answer.status === "clarify" ? "I need to check" : "Not answered"}</span>
            {answer.text}
          </p>
          {answer.status === "cannot_answer" && holds(report) && (
            <p className="muted">This report has {holds(report)}.</p>
          )}
        </>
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
                The question became the plan below (by <strong>{plannerWords(answer.planner)}</strong>). The plan was
                checked against this report's columns, turned into SQL and run. The figures above are the cells of that
                result; no model wrote them.
              </>
            ) : (
              <>
                Answered from fixed queries over the whole report and the checks in “Worth a look”. If a local model
                worded it, its figures were compared with the results, but check what it says about them.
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
              <h4>Where each figure comes from</h4>
              <p className="muted">Every figure in the answer, with the line of the result it was taken from.</p>
              <DataTable
                columns={[{ name: "Step" }, { name: "Result row" }, { name: "Column" }, { name: "Value" },
                  { name: "On the same line" }]}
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
          {answer.source_rows.length > 0 && (
            <FileRows
              report={report}
              rows={answer.source_rows}
              label={`Show ${plural(answer.source_rows.length, "row")} as in the file`}
            />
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
  const thread = useRef<HTMLDivElement>(null);
  const seen = useRef(answers.length);

  // Show a new answer from its first line. Opening the tab moves nothing.
  useEffect(() => {
    if (answers.length > seen.current) {
      thread.current?.lastElementChild?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
    seen.current = answers.length;
  }, [answers.length]);

  async function ask(text: string) {
    const q = text.trim();
    if (!q || busy) return;
    setBusy(true);
    setError(null);
    setQuestion("");
    try {
      onAnswer(await api.ask(report.id, q));
    } catch (e) {
      setError(message(e));
      setQuestion(q);
    } finally {
      setBusy(false);
    }
  }

  const offered = demoQuestions ?? suggestions(report);
  return (
    <div className="ask">
      {!report.profile.checks_passed && (
        <p className="banner warn">
          Some checks on my reading of this file failed (see “What I read”). Answers may be affected.
        </p>
      )}
      <div className="starters">
        <p className="muted">
          {demoQuestions ? "Try these. The last one has no answer in this report:" : "Questions this report can answer:"}
        </p>
        {offered.map((s) => (
          <button key={s} disabled={busy} onClick={() => void ask(s)}>
            {s}
          </button>
        ))}
      </div>
      <div className="thread" ref={thread} aria-live="polite">
        {answers.map((a, i) => (
          <AnswerCard key={i} report={report} answer={a} />
        ))}
      </div>
      {busy && <p className="muted thinking">Working it out…</p>}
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
          placeholder="Ask a question about this report…"
          aria-label="Your question"
        />
        <button className="primary" disabled={busy || !question.trim()}>
          Ask
        </button>
      </form>
    </div>
  );
}
