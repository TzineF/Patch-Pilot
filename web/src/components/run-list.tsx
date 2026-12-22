import { StatusBadge } from "@/components/status-badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { RunSummary } from "@/lib/api";
import { cn } from "@/lib/utils";

export function RunList({
  runs,
  selected,
  onSelect,
}: {
  runs: RunSummary[];
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  return (
    <Card className="gap-3">
      <CardHeader>
        <CardTitle>Runs</CardTitle>
      </CardHeader>
      <CardContent className="space-y-1 px-3">
        {runs.length === 0 && <p className="text-muted-foreground px-3 text-sm">No runs yet.</p>}
        {runs.map((run) => (
          <button
            key={run.id}
            type="button"
            onClick={() => onSelect(run.id)}
            className={cn(
              "hover:bg-accent w-full rounded-md px-3 py-2 text-left transition-colors",
              selected === run.id && "bg-accent",
            )}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="truncate text-sm font-medium">{run.title}</span>
              <StatusBadge status={run.status} />
            </div>
            <div className="text-muted-foreground mt-0.5 truncate font-mono text-xs">
              {run.repo ?? "sample_workspace"} · {new Date(run.created_at * 1000).toLocaleTimeString()}
            </div>
          </button>
        ))}
      </CardContent>
    </Card>
  );
}
