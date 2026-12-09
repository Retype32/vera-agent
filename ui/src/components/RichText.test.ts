import { describe, expect, it } from "vitest";
import { parseBlocks } from "./RichText";

describe("parseBlocks", () => {
  it("parses headings, paragraphs, and nested bullet lists cleanly", () => {
    const sample = [
      "### What you are seeing",
      "",
      "There are **1,655 rows** from one day.",
      "",
      "### What is worth a look",
      "- **Duplicate rows**: 1 set found.",
      "  - Why it matters: could double-count totals.",
      "- **Broken math**: 25 rows failed `diff = counted - declared`.",
    ].join("\n");

    const blocks = parseBlocks(sample);
    expect(blocks).toEqual([
      { kind: "heading", text: "What you are seeing" },
      { kind: "paragraph", text: "There are **1,655 rows** from one day." },
      { kind: "heading", text: "What is worth a look" },
      {
        kind: "list",
        items: [
          {
            text: "**Duplicate rows**: 1 set found.",
            sub: ["Why it matters: could double-count totals."],
          },
          {
            text: "**Broken math**: 25 rows failed `diff = counted - declared`.",
            sub: [],
          },
        ],
      },
    ]);
  });

  it("handles plain prose and empty input safely", () => {
    expect(parseBlocks("")).toEqual([]);
    expect(parseBlocks("Hi there! How can I help?")).toEqual([
      { kind: "paragraph", text: "Hi there! How can I help?" },
    ]);
  });
});
