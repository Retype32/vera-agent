import type { Cell, Check, ColumnProfile, ColumnType, Report, ResultColumn, Role } from "./types";

/** Group the whole part of a plain decimal string in thousands: "1234567.5" → "1,234,567.5". */
function grouped(whole: string): string {
  return whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

/**
 * A value as a person writes it. Amounts get thousands separators and two decimals;
 * identifiers and group codes are shown as written, however numeric they look.
 * Works on the decimal *text* the service sends, so no figure passes through a float.
 */
export function show(value: Cell, type: ColumnType | "", role?: Role): string {
  if (value === null || value === undefined) return "—";
  if (Array.isArray(value)) return value.map((v) => show(v, "")).join(", ");
  if (typeof value === "boolean") return value ? "yes" : "no";
  const numeric = type === "int" || type === "decimal";
  if (!numeric || (role !== undefined && role !== "measure")) return String(value);
  const text = String(value);
  const match = /^(-?)(\d+)(?:\.(\d+))?$/.exec(text);
  if (!match) return text;
  const [, sign = "", whole = "0", fraction = ""] = match;
  if (type === "int" || fraction === "") return `${sign}${grouped(whole)}${type === "decimal" ? ".00" : ""}`;
  const places = fraction.length <= 2 ? 2 : Math.min(fraction.length, 4);
  return `${sign}${grouped(whole)}.${fraction.padEnd(places, "0").slice(0, places)}`;
}

/** Is this column right-aligned as a number? */
export function isAmount(type: ColumnType | "", role?: Role): boolean {
  return (type === "int" || type === "decimal") && (role === undefined || role === "measure");
}

export function plural(count: number, noun: string): string {
  return `${count.toLocaleString("en")} ${noun}${count === 1 ? "" : "s"}`;
}

const TYPE_WORDS: Record<ColumnType, string> = {
  int: "whole number",
  decimal: "number",
  date: "date",
  datetime: "date and time",
  bool: "yes / no",
  text: "text",
};

export function typeWord(type: ColumnType): string {
  return TYPE_WORDS[type] ?? type;
}

/** What a column is for, in words. */
export const ROLES: [Role, string][] = [
  ["measure", "amount to add up"],
  ["dimension", "group"],
  ["id", "identifier"],
  ["date", "date"],
  ["flag", "yes / no"],
  ["text", "free text"],
];

export function roleWord(role: string): string {
  return ROLES.find(([r]) => r === role)?.[1] ?? role;
}

/** What turned the question into a query, for someone who does not know the planners by name. */
export function plannerWords(planner: string): string {
  if (planner === "baseline") return "rules, no language model";
  if (planner.startsWith("auto:")) return `rules first, then a local model (${planner.slice(5).replace("llm:", "")})`;
  if (planner.startsWith("llm:")) return `a local model (${planner.slice(4)})`;
  return planner;
}

/** What the passed or failed checks prove, and no more: only a printed total checks the rows themselves. */
export function verdict(checks: Check[]): string {
  const failed = checks.filter((c) => !c.ok).length;
  if (failed) return `${failed} of ${plural(checks.length, "check")} failed. My reading of this file may be wrong.`;
  const totals = checks.some((c) => c.kind !== "relation");
  const relations = checks.some((c) => c.kind === "relation");
  const passed = checks.length === 1 ? "The check passes" : `All ${checks.length} checks pass`;
  if (totals && relations) {
    return `${passed}: the rows I read add up to the totals the report prints, and its columns agree with each other.`;
  }
  if (totals) return `${passed}: the rows I read add up to the totals the report prints.`;
  return `${passed}: the columns agree with each other. The report prints no totals, so I could not check for missing rows.`;
}

/** Column names inside a sentence, written as the report writes them: "eur_50 + eur_20" → "EUR 50 + EUR 20". */
export function withHeaders(text: string, columns: Pick<ColumnProfile, "name" | "header">[]): string {
  const headers = new Map(columns.filter((c) => c.header).map((c) => [c.name, c.header]));
  return text.replace(/[\p{L}\p{N}_]+/gu, (word) => headers.get(word) ?? word);
}

/** Rows taken from the file, with each column's type, so that its amounts are written as amounts. */
export function fileColumns(report: Report, names: string[]): (Pick<ResultColumn, "name"> & Partial<ResultColumn>)[] {
  return names.map((name) => {
    const known = report.profile.columns.find((c) => c.name === name);
    return known ? { name, type: known.type, role: known.role, label: known.header || known.label } : { name };
  });
}

/** Questions this report can answer, built from its own columns. */
export function suggestions(report: Report): string[] {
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

/** What a report holds, said when a question asked for something it does not. */
export function holds(report: Report): string {
  const named = (role: Role) => report.profile.columns.filter((c) => c.role === role).map((c) => c.label || c.header);
  const some = (labels: string[]) =>
    labels.slice(0, 6).join(", ") + (labels.length > 6 ? ` and ${labels.length - 6} more` : "");
  const parts = [
    ["amounts", named("measure")],
    ["groups", named("dimension")],
    ["dates", named("date")],
  ] as const;
  return parts
    .filter(([, labels]) => labels.length > 0)
    .map(([kind, labels]) => `${kind}: ${some(labels)}`)
    .join(" · ");
}

export function message(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}
