import { describe, expect, it } from "vitest";
import { isAmount, plural, show } from "./format";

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
