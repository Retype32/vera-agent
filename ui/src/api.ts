import type {
  Answer,
  CaseFile,
  Cell,
  Comparison,
  Finding,
  MemoryBrief,
  MemoryColumn,
  MemoryHit,
  MemoryInfo,
  ProfileEdits,
  RememberedReport,
  RememberOutcome,
  Report,
  SolveResult,
} from "./types";

/** A refusal from the service, in the service's own words. */
export class ApiError extends Error {}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch {
    throw new ApiError("Vera is not answering. The program behind this page may have stopped: start it again, then reload the page.");
  }
  if (!response.ok) {
    let detail = `The service answered ${response.status}.`;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      // keep the status line
    }
    throw new ApiError(detail);
  }
  return (await response.json()) as T;
}

function json(body: unknown): RequestInit {
  return { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

export const api = {
  health: () => call<{ ok: boolean; planner: string; reports: number }>("/api/health"),
  demo: () => call<{ report: Report; questions: string[] }>("/api/demo", { method: "POST" }),
  demoVersions: () =>
    call<{ before: Report; after: Report; measure: string; by: string }>("/api/demo/versions", { method: "POST" }),
  reports: () => call<{ id: string; file_name: string }[]>("/api/reports"),
  report: (id: string) => call<Report>(`/api/reports/${id}`),
  upload: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return call<Report & { others?: Report[] }>("/api/reports", { method: "POST", body: form });
  },
  ask: (id: string, question: string) => call<Answer>(`/api/reports/${id}/ask`, json({ question })),
  investigate: (id: string, question: string, maxSteps = 4) =>
    call<CaseFile>(`/api/reports/${id}/investigate`, json({ question, max_steps: maxSteps })),
  audit: (id: string) => call<Finding[]>(`/api/reports/${id}/audit`),
  rows: (id: string, rows: number[]) =>
    call<{ columns: string[]; rows: Cell[][] }>(`/api/reports/${id}/rows?rows=${rows.slice(0, 200).join(",")}`),
  saveProfile: (id: string, edits: ProfileEdits) => call<Report>(`/api/reports/${id}/profile`, json(edits)),
  solve: (id: string, column: string, target: string, tolerance: string, maxItems: number) =>
    call<SolveResult>(
      `/api/reports/${id}/solve`,
      json({ column, target, tolerance: tolerance || null, max_items: maxItems }),
    ),
  compare: (before: string, after: string, key: string[], measure: string, by: string) =>
    call<Comparison>(
      "/api/compare",
      json({ before, after, key: key.length ? key : null, measure: measure || null, by: by || null }),
    ),
  memoryInfo: () => call<MemoryInfo>("/api/memory/info"),
  memoryList: () => call<RememberedReport[]>("/api/memory"),
  memoryUpload: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return call<RememberOutcome[]>("/api/memory", { method: "POST", body: form });
  },
  memorySearch: (q: string, mode: "hybrid" | "lexical" | "dense" = "hybrid", limit = 12) =>
    call<MemoryHit[]>(`/api/memory/search?q=${encodeURIComponent(q)}&mode=${mode}&limit=${limit}`),
  memoryAsk: (question: string, report?: string) =>
    call<Answer>("/api/memory/ask", json({ question, report: report || null })),
  memoryBrief: (id: string) => call<MemoryBrief>(`/api/memory/${id}/brief`),
  memoryColumns: (id: string) => call<MemoryColumn[]>(`/api/memory/${id}/columns`),
  memoryForget: (id: string) => call<{ ok: boolean }>(`/api/memory/${id}`, { method: "DELETE" }),
};
