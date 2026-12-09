import type { Cell, ColumnType, Role } from "./types";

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
