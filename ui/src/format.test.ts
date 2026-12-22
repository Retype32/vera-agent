import { describe, expect, it } from "vitest";
import { fileColumns, holds, isAmount, plannerWords, plural, show, verdict, withHeaders } from "./format";
import type { Check, ColumnProfile, Report } from "./types";

describe("show", () => {
  it("writes amounts with separators and two decimals", () => {
    expect(show("1234.5", "decimal")).toBe("1,234.50");
    expect(show("430", "decimal")).toBe("430.00");
    expect(show("-1234567.891", "decimal")).toBe("-1,234,567.891");
    expect(show("77795.76925", "decimal")).toBe("77,795.7692");
    expect(show(4107835, "int")).toBe("4,107,835");
  });

  it("keeps large figures exact, never through a float", () => {
    expect(show("9007199254740993.01", "decimal")).toBe("9,007,199,254,740,993.01");
  });

  it("shows identifiers and groups as written", () => {
    expect(show(900103, "int", "dimension")).toBe("900103");
    expect(show("2026-03-01", "date")).toBe("2026-03-01");
    expect(show("North", "text")).toBe("North");
  });

  it("shows empty, yes/no and lists", () => {
    expect(show(null, "decimal")).toBe("—");
    expect(show(true, "bool")).toBe("yes");
    expect(show([2, 62], "")).toBe("2, 62");
  });
});

describe("helpers", () => {
  it("knows which columns are amounts", () => {
    expect(isAmount("decimal", "measure")).toBe(true);
    expect(isAmount("int", "id")).toBe(false);
    expect(isAmount("text")).toBe(false);
  });
  it("counts in words", () => {
    expect(plural(1, "row")).toBe("1 row");
    expect(plural(1200, "row")).toBe("1,200 rows");
  });
});

const check = (kind: Check["kind"], ok = true): Check => ({ kind, ok, subject: "", detail: "" });

describe("verdict", () => {
  it("does not claim printed totals that the report does not have", () => {
    const text = verdict([check("relation")]);
    expect(text).toContain("The check passes: the columns agree with each other.");
    expect(text).toContain("prints no totals");
  });

  it("says what totals prove, and counts failures", () => {
    expect(verdict([check("grand_total"), check("relation")])).toMatch(/^All 2 checks pass: .*totals the report prints, and/);
    expect(verdict([check("subtotal"), check("grand_total", false)])).toMatch(/^1 of 2 checks failed/);
  });
});

const column = (name: string, header: string, role: ColumnProfile["role"], type: ColumnProfile["type"]) =>
  ({ name, header, label: header, role, type }) as ColumnProfile;
const columns = [
  column("eur_5", "EUR 5", "measure", "int"),
  column("eur_50", "EUR 50", "measure", "decimal"),
  column("shop", "Shop", "dimension", "text"),
];
const report = { profile: { columns } } as Report;

describe("words for a reader of the report", () => {
  it("writes column names as the report does", () => {
    expect(withHeaders("counted = eur_50 + eur_5", columns)).toBe("counted = EUR 50 + EUR 5");
  });

  it("gives rows from the file their types", () => {
    expect(fileColumns(report, ["_row", "eur_50"])).toEqual([
      { name: "_row" },
      { name: "eur_50", type: "decimal", role: "measure", label: "EUR 50" },
    ]);
  });

  it("lists what a report holds", () => {
    expect(holds(report)).toBe("amounts: EUR 5, EUR 50 · groups: Shop");
  });

  it("names the planner in words", () => {
    expect(plannerWords("baseline")).toBe("rules, no language model");
    expect(plannerWords("auto:llm:qwen3.5:4b")).toBe("rules first, then a local model (qwen3.5:4b)");
  });
});
