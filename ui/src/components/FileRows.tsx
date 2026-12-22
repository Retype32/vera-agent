import { useState } from "react";
import { api } from "../api";
import { fileColumns, message } from "../format";
import type { Cell, Report } from "../types";
import { DataTable } from "./DataTable";

interface Props {
  report: Report;
  rows: number[];
  /** What the button says. */
  label: string;
  caption?: string;
}

/** The report's own rows behind a figure, fetched when asked for. */
export function FileRows({ report, rows, label, caption = "From the file" }: Props) {
  const [found, setFound] = useState<{ columns: string[]; rows: Cell[][] } | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function fetchRows() {
    setError(null);
    try {
      setFound(await api.rows(report.id, rows));
    } catch (e) {
      setError(message(e));
    }
  }

  if (found) return <DataTable columns={fileColumns(report, found.columns)} rows={found.rows} caption={caption} />;
  return (
    <>
      <button onClick={() => void fetchRows()}>{label}</button>
      {error && (
        <p className="banner error" role="alert">
          {error}
        </p>
      )}
    </>
  );
}
