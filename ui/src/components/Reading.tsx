import { useState } from "react";
import { api, ApiError } from "../api";
import { plural, show } from "../format";
import type { ColumnProfile, ProfileEdits, Report, Role } from "../types";

const ROLES: [Role, string][] = [
  ["measure", "amount to add up"],
  ["dimension", "group"],
  ["id", "identifier"],
  ["date", "date"],
  ["flag", "yes / no"],
  ["text", "free text"],
];

interface Draft {
  role: Role;
  label: string;
  synonyms: string;
  note: string;
}

function draftOf(c: ColumnProfile): Draft {
  return { role: c.role, label: c.label, synonyms: c.synonyms.join(", "), note: c.note };
}

/** What the agent made of the file, for a person to confirm or correct. */
export function Reading({ report, onSaved }: { report: Report; onSaved: (r: Report) => void }) {
  const { layout, profile } = report;
  const [drafts, setDrafts] = useState<Record<string, Draft>>(() =>
    Object.fromEntries(profile.columns.map((c) => [c.name, draftOf(c)])),
  );
  const [rowLabel, setRowLabel] = useState(profile.row_label);
  const [notes, setNotes] = useState(profile.notes);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const edit = (name: string, change: Partial<Draft>) =>
    setDrafts((d) => ({ ...d, [name]: { ...d[name]!, ...change } }));

  async function save() {
    setSaving(true);
    setMessage(null);
    const edits: ProfileEdits = { columns: {}, row_label: rowLabel, notes };
    for (const c of profile.columns) {
      const d = drafts[c.name]!;
      edits.columns[c.name] = {
        role: d.role,
        label: d.label,
        note: d.note,
        synonyms: d.synonyms
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
      };
    }
    try {
      onSaved(await api.saveProfile(report.id, edits));
      setMessage("Saved. The next report with these columns will be read the same way.");
    } catch (e) {
      setMessage(e instanceof ApiError ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  }

  const counts = layout.row_counts;
  const failed = profile.checks.filter((c) => !c.ok);
  return (
    <div className="reading">
      <section className="card summary">
        <h2>{profile.title ?? report.file_name}</h2>
        <p>
          The table starts on <strong>row {layout.header_row}</strong>
          {layout.source.sheet ? ` of sheet “${layout.source.sheet}”` : ""}: {plural(counts.data, "data row")}
          {counts.subtotal > 0 && `, ${plural(counts.subtotal, "subtotal row")}`}
          {counts.total > 0 && `, ${plural(counts.total, "total row")}`}
          {counts.section > 0 && `, ${plural(counts.section, "section label")}`}
          {counts.note > 0 && `, ${plural(counts.note, "other line")} left out`}.
        </p>
        {layout.metadata.filter((m) => m.key).length > 0 && (
          <dl className="meta">
            {layout.metadata
              .filter((m) => m.key)
              .map((m) => (
                <div key={m.row}>
                  <dt>{m.key}</dt>
                  <dd>{m.value}</dd>
                </div>
              ))}
          </dl>
        )}
        <p className={`state ${profile.status}`}>
          {profile.status === "new" && "I have not seen a report with these columns before. Please check my reading."}
          {profile.status === "known" && "I have seen this kind of report before and applied what was confirmed then."}
          {profile.status === "confirmed" && "You confirmed this reading."}
        </p>
      </section>

      <section className="card">
        <h3>Does my reading hold up?</h3>
        {profile.checks.length === 0 ? (
          <p className="muted">
            This report prints no totals and no column is computed from others, so I could not check my reading against
            the report itself.
          </p>
        ) : (
          <>
            <p className={failed.length ? "verdict bad" : "verdict good"}>
              {failed.length
                ? `${failed.length} of ${profile.checks.length} checks failed. My reading of this file may be wrong.`
                : `All ${profile.checks.length} checks pass: the rows I read add up to what the report prints.`}
            </p>
            <ul className="checks">
              {profile.checks.map((c, i) => (
                <li key={i} className={c.ok ? "ok" : "fail"}>
                  <span aria-hidden>{c.ok ? "✓" : "✗"}</span>
                  <div>
                    <strong>
                      {c.kind === "relation" ? c.subject : `${c.kind === "grand_total" ? "Total" : "Subtotal"} ${c.subject}`}
                    </strong>
                    <small>{c.detail}</small>
                  </div>
                </li>
              ))}
            </ul>
          </>
        )}
        {profile.warnings.map((w, i) => (
          <p key={i} className="banner warn">
            {w}
          </p>
        ))}
      </section>

      <section className="card">
        <h3>Columns</h3>
        <p className="muted">
          Correct anything I got wrong. “Also called” teaches me your words for a column (for example “takings” for
          Revenue).
        </p>
        <div className="table-wrap">
          <table className="columns">
            <thead>
              <tr>
                <th>In the report</th>
                <th>It is</th>
                <th>Call it</th>
                <th>Also called</th>
                <th>What I found</th>
              </tr>
            </thead>
            <tbody>
              {profile.columns.map((c) => {
                const d = drafts[c.name]!;
                return (
                  <tr key={c.name}>
                    <td>
                      <strong>{c.header || c.name}</strong>
                      <small>
                        {c.type} · {plural(c.distinct, "value")}
                      </small>
                    </td>
                    <td>
                      <select value={d.role} onChange={(e) => edit(c.name, { role: e.target.value as Role })}>
                        {ROLES.filter(([r]) => r !== "measure" || c.type === "int" || c.type === "decimal").map(
                          ([r, label]) => (
                            <option key={r} value={r}>
                              {label}
                            </option>
                          ),
                        )}
                      </select>
                    </td>
                    <td>
                      <input value={d.label} onChange={(e) => edit(c.name, { label: e.target.value })} />
                    </td>
                    <td>
                      <input
                        value={d.synonyms}
                        placeholder="other words, comma separated"
                        onChange={(e) => edit(c.name, { synonyms: e.target.value })}
                      />
                    </td>
                    <td className="found">
                      {c.total !== null && <span>total {show(c.total, c.type, "measure")}</span>}
                      {c.role !== "measure" && c.samples.length > 0 && <span>e.g. {c.samples.slice(0, 2).join(", ")}</span>}
                      {c.min !== null && c.role === "date" && (
                        <span>
                          {c.min} to {c.max}
                        </span>
                      )}
                      {c.note && <em>{c.note}</em>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <div className="confirm">
          <label>
            Each row is one
            <input value={rowLabel} onChange={(e) => setRowLabel(e.target.value)} placeholder="deposit, sale, claim…" />
          </label>
          <label className="wide">
            Anything else I should know about this report
            <input value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="optional" />
          </label>
          <button className="primary" disabled={saving} onClick={() => void save()}>
            {saving ? "Saving…" : "Confirm this reading"}
          </button>
        </div>
        {message && <p className="muted">{message}</p>}
      </section>
    </div>
  );
}
