"use client";

import { useCallback, useEffect, useState } from "react";
import { ArrowRight, Bot, CircleDot, FlaskConical, GitPullRequest, ShieldCheck, User } from "lucide-react";

import { PatchPilotLogo } from "@/components/logo";
import { NewRunForm } from "@/components/new-run-form";
import { RunList } from "@/components/run-list";
import { RunView } from "@/components/run-view";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { api, type Decisions, type HarnessConfig, type NewRun, type RunDetail, type RunSummary } from "@/lib/api";

const ACTIVE = new Set(["queued", "running"]);
const WORKFLOW = [
  { label: "Issue", Icon: CircleDot },
  { label: "LLM Crew", Icon: Bot },
  { label: "Reviewer Agent", Icon: ShieldCheck },
  { label: "You", Icon: User },
  { label: "E2B Tests", Icon: FlaskConical },
  { label: "Pull Request", Icon: GitPullRequest },
];

export function HarnessConsole() {
  const [config, setConfig] = useState<HarnessConfig | null>(null);
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [run, setRun] = useState<RunDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refreshRuns = useCallback(async () => {
    try {
      setRuns(await api.runs());
    } catch {}
  }, []);

  useEffect(() => {
    api
      .config()
      .then(setConfig)
      .catch((e: Error) => setError(`Can't reach the Patch Pilot API: ${e.message}. Is \`uvicorn api:app\` running?`));
    const first = setTimeout(refreshRuns, 0);
    const t = setInterval(refreshRuns, 3000);
    return () => {
      clearTimeout(first);
      clearInterval(t);
    };
  }, [refreshRuns]);

  // Poll the selected run while it is working.
  useEffect(() => {
    if (!selected) return;
    let stop = false;
    let timer: ReturnType<typeof setTimeout>;
    const tick = async () => {
      try {
        const detail = await api.run(selected);
        if (stop) return;
        setRun(detail);
        if (ACTIVE.has(detail.status)) timer = setTimeout(tick, 1200);
      } catch (e) {
        if (!stop) setError((e as Error).message);
      }
    };
    tick();
    return () => {
      stop = true;
      clearTimeout(timer);
    };
  }, [selected, run?.status]);

  async function act(fn: () => Promise<RunDetail>) {
    setError(null);
    try {
      const detail = await fn();
      setRun(detail);
      setSelected(detail.id);
      refreshRuns();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  const start = (body: NewRun) => act(() => api.createRun(body));
  const review = (d: Decisions) => act(() => api.reviewDiffs(run!.id, d));
  const confirmPr = (a: "open" | "skip") => act(() => api.confirmPr(run!.id, a));

  return (
    <div className="flex min-h-screen flex-col">
      <header className="flex flex-wrap items-center justify-between gap-4 border-b px-6 py-4">
        <h1>
          <PatchPilotLogo tagline="From bugs to merged, with you in charge." />
        </h1>
        <nav aria-label="Workflow" className="max-w-full overflow-x-auto">
          <ol className="flex items-center gap-2 whitespace-nowrap">
            {WORKFLOW.map(({ label, Icon }, i) => (
              <li key={label} className="flex items-center gap-2">
                {i > 0 && <ArrowRight aria-hidden className="text-muted-foreground size-3.5 shrink-0" />}
                <Badge variant="outline" className="text-risk-low">
                  <Icon aria-hidden />
                  {label}
                </Badge>
              </li>
            ))}
          </ol>
        </nav>
      </header>

      <div className="grid flex-1 gap-6 p-6 lg:grid-cols-[22rem_1fr]">
        <aside className="space-y-6">
          <NewRunForm config={config} onStart={start} />
          <RunList runs={runs} selected={selected} onSelect={setSelected} />
        </aside>
        <main className="min-w-0 space-y-6">
          {error && (
            <Alert variant="destructive">
              <AlertTitle>Something went wrong</AlertTitle>
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}
          {run && run.id === selected ? (
            <RunView run={run} onReview={review} onConfirmPr={confirmPr} />
          ) : (
            <div className="text-muted-foreground flex h-80 items-center justify-center rounded-xl border border-dashed text-sm">
              Start a run or pick one from the list.
            </div>
          )}
        </main>
      </div>

      <footer className="text-muted-foreground border-t px-6 py-4 text-center text-xs">
        Developed by <span className="text-foreground font-medium">Tahmid</span>
      </footer>
    </div>
  );
}
