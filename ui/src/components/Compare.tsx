import { useEffect, useState } from "react";
import { api } from "../api";
import { message, plural, show } from "../format";
import type { ChangeKind, Comparison, Report } from "../types";
import { DataTable } from "./DataTable";

const KIND_WORDS: Record<ChangeKind, string> = {
  new: "new",
  missing: "missing",
  changed: "amount changed",
  moved: "other details changed",
};

/** The report added before this one with the same columns, else with any. */
function likelyEarlier(report: Report, others: Report[]): Report | undefined {
  return [...others].reverse().find((r) => r.profile.fingerprint === report.profile.fingerprint) ?? others.at(-1);
}

const KINDS: [ChangeKind, string][] = [
  ["new", "New rows"],
  ["missing", "Missing rows"],
  ["changed", "Amount changed"],
  ["moved", "Other details changed"],
];

/** A comparison to open with: the walkthrough's two versions, already chosen. */
export interface Preset {
  before: string;
  measure: string;
  by: string;
}

interface Props {
  report: Report;
  others: Report[];
  preset?: Preset;
  onAdd: () => void;
  onDemo: () => void;
}

/** Two versions of a report: why the total is not what it was. */
export function Compare({ report, others, preset, onAdd, onDemo }: Props) {
  const columns = report.profile.columns;
  const [before, setBefore] = useState(preset?.before ?? likelyEarlier(report, others)?.id ?? "");
  const [measure, setMeasure] = useState(preset?.measure ?? "");
  const [key, setKey] = useState("");
  const [second, setSecond] = useState("");
  const [by, setBy] = useState(preset?.by ?? "");
  const [result, setResult] = useState<Comparison | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (preset) void run();
    // Only when the walkthrough opens this comparison; after that the person chooses.
  }, []);

  if (others.length === 0) {
    return (
      <section className="card">
        <h3>What changed since the last version?</h3>
        <p className="muted">
          Add the earlier version of this report. I match the two row by row and name each new, missing and changed row,
          so that together they explain the change in the total.
        </p>
        <div className="actions">
          <button className="primary" onClick={onAdd}>
            Add the earlier version
          </button>
          <button onClick={onDemo}>See it on two made-up versions</button>
        </div>
      </section>
    );
  }

  async function run() {
    setBusy(true);
    setError(null);
    try {
      setResult(await api.compare(before, report.id, [key, second].filter(Boolean), measure, by));
    } catch (e) {
      setResult(null);
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }

  const choose = (label: string, value: string, set: (v: string) => void, none: string, only?: string) => (
    <label>
      {label}
      <select value={value} onChange={(e) => set(e.target.value)}>
        <option value="">{none}</option>
        {columns
          .filter((c) => (only ? c.role === only : c.role !== "measure"))
          .map((c) => (
            <option key={c.name} value={c.name}>
              {c.label}
            </option>
          ))}
      </select>
    </label>
  );

  return (
    <section className="card">
      <h3>What changed since the last version?</h3>
      <p className="muted">
        Every row is matched with the earlier report. The parts add up exactly to the change in the total.
      </p>
      <form
        className="solve"
        onSubmit={(e) => {
          e.preventDefault();
          void run();
        }}
      >
        <label>
          Earlier version
          <select value={before} onChange={(e) => setBefore(e.target.value)}>
            {others.map((r) => (
              <option key={r.id} value={r.id}>
                {r.file_name}
                {r.layout.source.table ? ` · table ${r.layout.source.table}` : ""}
              </option>
            ))}
          </select>
        </label>
        {choose("Amount", measure, setMeasure, "Main amount", "measure")}
        {choose("Rows are named by", key, setKey, "Find it for me")}
        {key && choose("together with", second, setSecond, "Nothing else")}
        {choose("Split by", by, setBy, "Do not split")}
        <button className="primary" disabled={busy}>
          {busy ? "Comparing…" : "Compare"}
        </button>
      </form>
      {error && (
        <p className="banner error" role="alert">
          {error}
        </p>
      )}
      {result && <Outcome result={result} />}
    </section>
  );
}

function Outcome({ result }: { result: Comparison }) {
  const amount = { type: "decimal" } as const;
  return (
    <>
      <p className="verdict">
        Total {result.measure.replace(/_/g, " ")}: {show(result.total_before, "decimal")} before,{" "}
        {show(result.total_after, "decimal")} now. Change: {show(result.change, "decimal")}.
      </p>
      <DataTable
        columns={[{ name: "what happened" }, { name: "rows", type: "int" }, { name: "effect on the total", ...amount }]}
        rows={[
          ...KINDS.map(([kind, label]) => [label, result.parts[kind].rows, result.parts[kind].effect]),
          ["As before", result.unchanged, "0"],
        ]}
      />
      {result.by && (
        <DataTable
          caption={`By ${result.by.replace(/_/g, " ")}`}
          columns={[{ name: result.by }, ...["before", "after", "change", "new", "missing", "changed", "moved"].map(
            (name) => ({ name, ...amount }),
          )]}
          rows={result.groups}
        />
      )}
      {result.changes.length > 0 && (
        <DataTable
          caption={`${plural(result.changes.length, "row")} matched by ${result.key.join(" and ").replace(/_/g, " ")}`}
          columns={[
            { name: "what" },
            { name: "row" },
            { name: "before", ...amount },
            { name: "now", ...amount },
            { name: "effect", ...amount },
            { name: "file row before" },
            { name: "file row now" },
            { name: "other differences" },
          ]}
          rows={result.changes.map((c) => [
            KIND_WORDS[c.kind],
            c.key.join(" / "),
            c.before,
            c.after,
            c.effect,
            c.before_row,
            c.after_row,
            c.other.map(([name, was, now]) => `${name}: ${show(was, "")} to ${show(now, "")}`).join("; "),
          ])}
        />
      )}
      {result.notes.map((note) => (
        <p key={note} className="muted">
          {note}
        </p>
      ))}
    </>
  );
}
