import { useEffect, useState } from "react";
import { api, ApiError } from "../api";
import { plural } from "../format";
import type { Cell, Finding, Report, SolveResult } from "../types";
import { DataTable } from "./DataTable";

function FindingCard({ report, finding }: { report: Report; finding: Finding }) {
  const [rows, setRows] = useState<{ columns: string[]; rows: Cell[][] } | null>(null);
  return (
    <details className={`finding ${finding.severity}`}>
      <summary>
        <span className="tag">{finding.severity}</span>
        <strong>{finding.title}</strong>
        <small>{finding.detail}</small>
      </summary>
      {finding.why && <p className="muted">{finding.why}</p>}
      {finding.table && <DataTable columns={finding.table.columns.map((name) => ({ name }))} rows={finding.table.rows} />}
      {!rows ? (
        <button onClick={() => void api.rows(report.id, finding.rows).then(setRows)}>
          Show {plural(finding.rows.length, "row")} from the file
        </button>
      ) : (
        <DataTable columns={rows.columns.map((name) => ({ name }))} rows={rows.rows} caption="From the file" />
      )}
    </details>
  );
}

/** "Which rows add up to this figure?": the search an auditor does by hand. */
function AddsUpTo({ report }: { report: Report }) {
  const measures = report.profile.columns.filter((c) => c.role === "measure");
  const [column, setColumn] = useState(measures[0]?.name ?? "");
  const [target, setTarget] = useState("");
  const [tolerance, setTolerance] = useState("");
  const [maxItems, setMaxItems] = useState(3);
  const [result, setResult] = useState<SolveResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (measures.length === 0) return null;

  async function search() {
    setBusy(true);
    setError(null);
    try {
      setResult(await api.solve(report.id, column, target.trim(), tolerance.trim(), maxItems));
    } catch (e) {
      setResult(null);
      setError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card">
      <h3>Which rows add up to a figure?</h3>
      <p className="muted">
        Looking for a missing or unexplained amount: find every combination of rows whose amounts come to exactly that.
      </p>
      <form
        className="solve"
        onSubmit={(e) => {
          e.preventDefault();
          void search();
        }}
      >
        <label>
          Column
          <select value={column} onChange={(e) => setColumn(e.target.value)}>
            {measures.map((m) => (
              <option key={m.name} value={m.name}>
                {m.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Adds up to
          <input value={target} onChange={(e) => setTarget(e.target.value)} placeholder="350.00" inputMode="decimal" />
        </label>
        <label>
          Give or take
          <input value={tolerance} onChange={(e) => setTolerance(e.target.value)} placeholder="0.00" inputMode="decimal" />
        </label>
        <label>
          Rows at most
          <select value={maxItems} onChange={(e) => setMaxItems(Number(e.target.value))}>
            {[1, 2, 3, 4].map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
        </label>
        <button className="primary" disabled={busy || !target.trim()}>
          {busy ? "Searching…" : "Search"}
        </button>
      </form>
      {error && <p className="banner error">{error}</p>}
      {result && result.solutions.length === 0 && <p className="muted">No combination of rows comes to that figure.</p>}
      {result && result.solutions.length > 0 && (
        <>
          <DataTable
            columns={[{ name: "file rows" }, { name: "sum", type: "decimal" }, { name: "off by", type: "decimal" }]}
            rows={result.solutions.map((s) => [s.ids.join(" + "), s.sum, s.off_by])}
          />
          {result.notes.map((n, i) => (
            <p key={i} className="muted">
              {n}
            </p>
          ))}
        </>
      )}
    </section>
  );
}

export function Audit({ report }: { report: Report }) {
  const [findings, setFindings] = useState<Finding[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.audit(report.id).then(setFindings).catch((e: ApiError) => setError(e.message));
  }, [report.id]);

  return (
    <div className="audit">
      <section className="card">
        <h3>Things in this report worth a look</h3>
        <p className="muted">
          These checks know nothing about this kind of report. They run on what I worked out about its columns: repeated
          rows, amounts far from usual, pairings that hold everywhere but once. A finding is a place to look, not a
          verdict.
        </p>
        {error && <p className="banner error">{error}</p>}
        {!findings && !error && <p className="muted">Looking…</p>}
        {findings && findings.length === 0 && <p className="verdict good">Nothing stood out.</p>}
        {findings?.map((f, i) => <FindingCard key={i} report={report} finding={f} />)}
      </section>
      <AddsUpTo report={report} />
    </div>
  );
}
