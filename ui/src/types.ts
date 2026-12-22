// The shapes the service sends. They mirror the Python dataclasses in agent/vera.

export type ColumnType = "int" | "decimal" | "date" | "datetime" | "bool" | "text";
export type Role = "measure" | "id" | "dimension" | "date" | "flag" | "text";
export type Cell = string | number | boolean | null | Cell[];

export interface ColumnProfile {
  name: string;
  header: string;
  type: ColumnType;
  role: Role;
  non_null: number;
  distinct: number;
  min: string | null;
  max: string | null;
  total: string | null;
  samples: string[];
  values: string[] | null;
  label: string;
  synonyms: string[];
  note: string;
}

export interface Relation {
  kind: "difference" | "sum" | "equal";
  target: string;
  parts: string[];
  holds: number;
  rows: number;
  text: string;
  exact: boolean;
}

export interface Check {
  kind: "grand_total" | "subtotal" | "relation";
  subject: string;
  ok: boolean;
  detail: string;
}

export interface Profile {
  fingerprint: string;
  title: string | null;
  columns: ColumnProfile[];
  relations: Relation[];
  checks: Check[];
  warnings: string[];
  status: "new" | "known" | "confirmed";
  row_label: string;
  notes: string;
  checks_passed: boolean;
}

export interface Layout {
  source: { file: string; format: string; sheet: string | null; table?: number; rows: number; cols: number };
  title: string | null;
  metadata: { key: string; value: string; row: number }[];
  header_row: number;
  header_confidence: number;
  row_counts: { data: number; subtotal: number; total: number; section: number; note: number };
}

export interface Report {
  id: string;
  file_name: string;
  rows: number;
  layout: Layout;
  profile: Profile;
}

export interface ResultColumn {
  name: string;
  type: ColumnType;
  label?: string;
  role?: Role;
}

export interface TraceStep {
  id: string;
  shape: "rows" | "summary";
  sql: string;
  params: Cell[];
  columns: ResultColumn[];
  rows: Cell[][];
  row_count: number;
  truncated: boolean;
}

export interface Attempt {
  action: string;
  plan: unknown;
  message: string;
  errors: { code: string; at: string; message: string }[];
}

export interface CellClaim {
  step_id: string;
  result_row: number;
  column: string;
  value: Cell;
  context: Record<string, Cell>;
}

export interface Answer {
  status: "answered" | "chat" | "cannot_answer" | "clarify" | "error";
  text: string;
  question: string;
  planner: string;
  columns: ResultColumn[];
  rows: Cell[][];
  truncated: boolean;
  source_rows: number[];
  plan: unknown;
  trace: TraceStep[];
  attempts: Attempt[];
  notes: string[];
  claims?: CellClaim[];
  /** What was computed, in words, so that a misread question can be seen. */
  read_as?: string;
}

export interface Finding {
  rule: string;
  severity: "high" | "medium" | "low";
  title: string;
  detail: string;
  columns: string[];
  rows: number[];
  table: { columns: string[]; rows: Cell[][] } | null;
  why?: string;
}

export interface Solution {
  ids: number[];
  sum: string;
  off_by: string;
}

export interface SolveResult {
  solutions: Solution[];
  truncated: boolean;
  notes: string[];
}

export interface ProfileEdits {
  columns: Record<string, Partial<Pick<ColumnProfile, "role" | "label" | "synonyms" | "note">>>;
  row_label?: string;
  notes?: string;
}

export interface MemoryInfo {
  embedder: string;
  reports: number;
}

export interface RememberedReport {
  id: string;
  file_name: string;
  sheet: string | null;
  title: string | null;
  category: string;
  rows: number;
  added_at: string;
}

export interface RememberOutcome {
  id: string | null;
  file_name: string;
  sheet: string | null;
  status: "new" | "known" | "skipped";
  detail: string;
  rows: number;
  category: string;
  seconds: number;
}

export interface MemoryHit {
  report_id: string;
  file_name: string;
  sheet: string | null;
  kind: "report" | "column" | "value" | "fact";
  ref: string;
  text: string;
  score: number;
  words: string[];
  mode?: "hybrid" | "lexical" | "dense";
  lexical_score?: number;
  dense_score?: number;
}

export interface MemoryColumn {
  name: string;
  label: string;
  type: ColumnType;
  role: Role;
  category: string | null;
  total: string | null;
  min: string | null;
  max: string | null;
  distinct: number;
  values: string[] | null;
  note: string;
}

export interface MemoryBriefFact {
  kind: string;
  title: string;
  text: string;
  sql: string;
  params: Cell[];
  columns: ResultColumn[];
  rows: Cell[][];
}

export interface MemoryBrief {
  report_id: string;
  measure: string | null;
  facts: MemoryBriefFact[];
}

export interface InvestigationStep {
  step: number;
  hypothesis: string;
  question: string;
  status: string;
  summary: string;
  columns: ResultColumn[];
  rows: Cell[][];
  plan: unknown;
  trace: TraceStep[];
  source_rows: number[];
}

export interface CaseFile {
  question: string;
  report_id: string;
  file_name: string;
  planner: string;
  status: "completed" | "partial" | "cannot_answer";
  conclusion: string;
  steps: InvestigationStep[];
  source_rows: number[];
  findings: Finding[];
  budget_used: number;
  budget_max: number;
  seconds: number;
}


export type ChangeKind = "new" | "missing" | "changed" | "moved";

export interface Change {
  kind: ChangeKind;
  key: Cell[];
  before: string | null;
  after: string | null;
  effect: string;
  before_row: number | null;
  after_row: number | null;
  other: [string, Cell, Cell][];
}

export interface Comparison {
  before: string;
  after: string;
  measure: string;
  key: string[];
  total_before: string;
  total_after: string;
  change: string;
  parts: Record<ChangeKind, { rows: number; effect: string }>;
  unchanged: number;
  changes: Change[];
  by: string | null;
  groups: Cell[][];
  notes: string[];
}
