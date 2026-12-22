import { Badge } from "@/components/ui/badge";
import type { RunStatus } from "@/lib/api";
import { cn } from "@/lib/utils";

const LABEL: Record<RunStatus, string> = {
  queued: "Queued",
  running: "Running",
  paused: "Needs you",
  done: "Tests pass",
  failed: "Tests fail",
  error: "Error",
};
const STYLE: Record<RunStatus, string> = {
  queued: "text-muted-foreground",
  running: "border-sky-500/40 bg-sky-500/10 text-sky-400",
  paused: "border-risk-medium/40 bg-risk-medium/10 text-risk-medium",
  done: "border-risk-low/40 bg-risk-low/10 text-risk-low",
  failed: "border-risk-high/40 bg-risk-high/10 text-risk-high",
  error: "border-risk-high/40 bg-risk-high/10 text-risk-high",
};

export function StatusBadge({ status }: { status: RunStatus }) {
  return (
    <Badge variant="outline" className={cn(STYLE[status])}>
      {LABEL[status]}
    </Badge>
  );
}
