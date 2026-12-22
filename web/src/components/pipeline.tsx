import { Check, Loader2, Pause } from "lucide-react";

import type { RunDetail } from "@/lib/api";
import { cn } from "@/lib/utils";

const STEPS: { node: string; label: string; hint: string }[] = [
  { node: "ingest", label: "Ingest", hint: "issue + clone" },
  { node: "planner", label: "Planner", hint: "scope work" },
  { node: "explorer", label: "Explorer", hint: "read code" },
  { node: "coder", label: "Coder", hint: "propose diffs" },
  { node: "reviewer", label: "Reviewer", hint: "score risk" },
  { node: "diff_review", label: "You", hint: "risky diffs only" },
  { node: "apply_diffs", label: "Apply", hint: "write files" },
  { node: "tester", label: "Tester", hint: "E2B tests" },
  { node: "create_pr", label: "Pull request", hint: "push + open" },
];

export function Pipeline({ run }: { run: RunDetail }) {
  const done = new Set(run.completed_nodes);
  const active = run.status === "running" || run.status === "paused" || run.status === "queued";
  return (
    <ol className="grid grid-cols-3 gap-2 sm:grid-cols-5 lg:grid-cols-9">
      {STEPS.map((step, i) => {
        const isCurrent = active && run.current_node === step.node;
        const waiting = isCurrent && run.status === "paused";
        const isDone = done.has(step.node) && !isCurrent;
        return (
          <li
            key={step.node}
            className={cn(
              "rounded-lg border px-3 py-2 transition-colors",
              isDone && "border-risk-low/30 bg-risk-low/5",
              isCurrent && !waiting && "border-sky-500/50 bg-sky-500/10",
              waiting && "border-risk-medium/60 bg-risk-medium/10",
            )}
          >
            <div className="text-muted-foreground flex items-center justify-between font-mono text-[10px]">
              {String(i + 1).padStart(2, "0")}
              {isDone && <Check className="text-risk-low size-3.5" />}
              {isCurrent && !waiting && <Loader2 className="size-3.5 animate-spin text-sky-400" />}
              {waiting && <Pause className="text-risk-medium size-3.5" />}
            </div>
            <div className="mt-1 text-sm font-medium">{step.label}</div>
            <div className="text-muted-foreground text-xs">{step.hint}</div>
          </li>
        );
      })}
    </ol>
  );
}
