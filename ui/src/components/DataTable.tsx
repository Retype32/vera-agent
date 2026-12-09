import { isAmount, show } from "../format";
import type { Cell, ColumnType, Role } from "../types";

export interface TableColumn {
  name: string;
  label?: string;
  type?: ColumnType;
  role?: Role;
}

interface Props {
  columns: TableColumn[];
  rows: Cell[][];
  /** Show at most this many rows, with a note when there are more. */
  limit?: number;
  caption?: string;
}

/** A plain result table. `_row` is shown as "file row": where the line is in the report. */
export function DataTable({ columns, rows, limit = 100, caption }: Props) {
  const shown = rows.slice(0, limit);
  return (
    <div className="table-wrap">
      <table>
        {caption && <caption>{caption}</caption>}
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c.name} className={isAmount(c.type ?? "", c.role) ? "num" : undefined}>
                {c.name === "_row" ? "file row" : (c.label ?? c.name.replace(/_/g, " "))}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {shown.map((row, i) => (
            <tr key={i}>
              {columns.map((c, j) => (
                <td
                  key={c.name}
                  className={c.name === "_row" ? "rowno" : isAmount(c.type ?? "", c.role) ? "num" : undefined}
                >
                  {show(row[j] ?? null, c.name === "_row" ? "" : (c.type ?? ""), c.role)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {rows.length > shown.length && (
        <p className="more">
          {shown.length} of {rows.length} shown.
        </p>
      )}
    </div>
  );
}
