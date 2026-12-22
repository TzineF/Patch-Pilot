// Typed client for the FastAPI layer (api.py). Requests go to /api/*, which
// next.config.ts rewrites to the Python server (API_URL, default :8000).

export type Risk = "low" | "medium" | "high";
export type RunStatus = "queued" | "running" | "paused" | "done" | "failed" | "error";

export interface Review {
  risk: Risk;
  signals: string[];
  concerns: string[];
  points: number;
  source: string;
}

export interface PendingDiff {
  diff_id: string;
  file_path: string;
  unified_diff: string;
  rationale: string;
  review: Review;
}

export type Pending =
  | {
      type: "diff_review";
      iteration: number;
      forced: boolean;
      auto_approved: { file_path: string; risk: Risk }[];
      diffs: PendingDiff[];
    }
  | { type: "pr_confirm"; title: string; body: string; repo: string; branch: string; draft: boolean };

export interface ReviewLogEntry extends Review {
  diff_id: string;
  file_path: string;
  iteration: number;
  decision: "auto-approved" | "sent to human";
}

export interface AppliedDiff {
  diff_id: string;
  file_path: string;
  unified_diff: string;
  rationale: string;
  lines_added: number;
  lines_removed: number;
  approved_by: string;
  review?: Review;
}

export interface TestResult {
  passed: boolean;
  summary: string;
  stdout: string;
  command: string;
  iteration: number;
}

export interface RunEvent {
  ts: number;
  node: string;
  message: string;
}

export interface RunSummary {
  id: string;
  status: RunStatus;
  created_at: number;
  title: string;
  repo: string | null;
  iteration: number;
  pr_url: string | null;
}

export interface RunDetail extends RunSummary {
  error: string | null;
  current_node: string | null;
  completed_nodes: string[];
  nodes: string[];
  events: RunEvent[];
  pending: Pending | null;
  settings: Record<string, unknown>;
  issue: { number: number; title: string; url: string; full_name: string; body: string; labels: string[] } | null;
  branch: string | null;
  workspace_path: string | null;
  language: string | null;
  test_command: string | null;
  plan: string | null;
  coder_summary: string | null;
  review_log: ReviewLogEntry[];
  applied_diffs: AppliedDiff[];
  test_results: TestResult[];
  max_iterations: number;
  pr_skipped_reason: string | null;
}

export type Provider = "gemini" | "anthropic" | "openai" | "openai-compatible";

export interface ProviderInfo {
  id: Provider;
  label: string;
  default_model: string | null;
  has_key: boolean; // the server's .env already holds a key for it
}

export interface HarnessConfig {
  provider: Provider;
  model: string | null;
  base_url: string | null;
  providers: ProviderInfo[];
  thinking_level: string | null;
  max_iterations: number;
  force_human_review: boolean;
  auto_approve_max_risk: "none" | "low" | "medium";
  reviewer_use_llm: boolean;
  sandbox: string;
  open_pr: boolean;
  pr_draft: boolean;
  confirm_before_pr: boolean;
  keys: Record<string, boolean>;
  demo_objective: string;
}

export interface NewRun {
  issue_url?: string;
  provider?: Provider;
  api_key?: string; // write-only: used for this run, never returned
  base_url?: string;
  model?: string;
  test_command?: string;
  install_command?: string;
  thinking_level?: "minimal" | "low" | "medium" | "high";
  max_iterations?: number;
  force_human_review?: boolean;
  auto_approve_max_risk?: "none" | "low" | "medium";
  reviewer_use_llm?: boolean;
  open_pr?: boolean;
  pr_draft?: boolean;
  confirm_before_pr?: boolean;
}

export type Decisions = Record<string, { action: "approve" | "reject"; reason: string }>;

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {}
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  config: () => request<HarnessConfig>("/config"),
  runs: () => request<RunSummary[]>("/runs"),
  run: (id: string) => request<RunDetail>(`/runs/${id}`),
  createRun: (body: NewRun) => request<RunDetail>("/runs", { method: "POST", body: JSON.stringify(body) }),
  reviewDiffs: (id: string, decisions: Decisions) =>
    request<RunDetail>(`/runs/${id}/resume`, { method: "POST", body: JSON.stringify({ decisions }) }),
  confirmPr: (id: string, pr_action: "open" | "skip") =>
    request<RunDetail>(`/runs/${id}/resume`, { method: "POST", body: JSON.stringify({ pr_action }) }),
};
