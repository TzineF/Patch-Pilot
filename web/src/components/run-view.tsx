"use client";

import { AlertTriangle, ExternalLink, GitBranch, GitPullRequest } from "lucide-react";

import { DiffView } from "@/components/diff-view";
import { HumanGate } from "@/components/human-gate";
import { Pipeline } from "@/components/pipeline";
import { PrConfirm } from "@/components/pr-confirm";
import { RiskBadge } from "@/components/risk-badge";
import { StatusBadge } from "@/components/status-badge";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import type { Decisions, RunDetail } from "@/lib/api";
import { cn } from "@/lib/utils";

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="space-y-2">
      <h3 className="text-muted-foreground text-xs font-medium tracking-wide uppercase">{title}</h3>
      {children}
    </div>
  );
}

export function RunView({
  run,
  onReview,
  onConfirmPr,
}: {
  run: RunDetail;
  onReview: (d: Decisions) => Promise<void>;
  onConfirmPr: (a: "open" | "skip") => Promise<void>;
}) {
  const auto = run.review_log.filter((r) => r.decision === "auto-approved").length;
  const human = run.review_log.length - auto;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1">
          <div className="flex items-center gap-3">
            <h2 className="text-xl font-semibold tracking-tight">{run.title}</h2>
            <StatusBadge status={run.status} />
          </div>
          <div className="text-muted-foreground flex flex-wrap items-center gap-3 text-sm">
            {run.repo && <span className="font-mono">{run.repo}</span>}
            {run.branch && (
              <span className="flex items-center gap-1 font-mono">
                <GitBranch className="size-3.5" />
                {run.branch}
              </span>
            )}
            {run.test_command && <span className="font-mono">$ {run.test_command}</span>}
            <span>
              iteration {run.iteration}/{run.max_iterations}
            </span>
          </div>
        </div>
        <div className="flex gap-2">
          {run.issue && (
            <Button variant="outline" size="sm" asChild>
              <a href={run.issue.url} target="_blank" rel="noreferrer">
                <ExternalLink /> Issue
              </a>
            </Button>
          )}
          {run.pr_url && (
            <Button size="sm" asChild>
              <a href={run.pr_url} target="_blank" rel="noreferrer">
                <GitPullRequest /> View PR
              </a>
            </Button>
          )}
        </div>
      </div>

      <Pipeline run={run} />

      {run.error && (
        <Alert variant="destructive">
          <AlertTriangle />
          <AlertTitle>Run failed</AlertTitle>
          <AlertDescription className="font-mono text-xs break-all">{run.error}</AlertDescription>
        </Alert>
      )}

      {run.status === "paused" && run.pending?.type === "diff_review" && (
        <HumanGate key={run.pending.diffs.map((d) => d.diff_id).join()} pending={run.pending} onSubmit={onReview} />
      )}
      {run.status === "paused" && run.pending?.type === "pr_confirm" && (
        <PrConfirm pending={run.pending} onAnswer={onConfirmPr} />
      )}

      {(run.status === "done" || run.status === "failed") && (
        <Alert className={cn(run.status === "done" ? "border-risk-low/40" : "border-risk-high/40")}>
          <AlertTitle>
            {run.status === "done" ? "Tests pass" : "Tests still fail"} after {run.iteration} iteration(s)
          </AlertTitle>
          <AlertDescription>
            The reviewer auto-approved {auto} diff(s) and sent {human} to you.
            {run.pr_url && " Pull request opened."}
            {run.pr_skipped_reason && ` No PR: ${run.pr_skipped_reason}.`}
          </AlertDescription>
        </Alert>
      )}

      <Tabs defaultValue="overview">
        <TabsList>
          <TabsTrigger value="overview">Overview</TabsTrigger>
          <TabsTrigger value="review">
            Reviewer <Badge variant="secondary">{run.review_log.length}</Badge>
          </TabsTrigger>
          <TabsTrigger value="changes">
            Changes <Badge variant="secondary">{run.applied_diffs.length}</Badge>
          </TabsTrigger>
          <TabsTrigger value="tests">
            Tests <Badge variant="secondary">{run.test_results.length}</Badge>
          </TabsTrigger>
          <TabsTrigger value="activity">Activity</TabsTrigger>
        </TabsList>

        <TabsContent value="overview">
          <Card>
            <CardContent className="space-y-6">
              {run.issue && (
                <Section title={`Issue #${run.issue.number}`}>
                  <div className="font-medium">{run.issue.title}</div>
                  <div className="flex flex-wrap gap-1">
                    {run.issue.labels.map((l) => (
                      <Badge key={l} variant="outline">
                        {l}
                      </Badge>
                    ))}
                  </div>
                  <pre className="text-muted-foreground max-h-60 overflow-auto text-sm whitespace-pre-wrap">
                    {run.issue.body || "(no description)"}
                  </pre>
                </Section>
              )}
              <Section title="Plan">
                <pre className="text-sm whitespace-pre-wrap">{run.plan || "Waiting for the planner…"}</pre>
              </Section>
              {run.coder_summary && (
                <Section title="Coder's summary">
                  <p className="text-sm">{run.coder_summary}</p>
                </Section>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="review">
          <Card>
            <CardHeader>
              <CardTitle>Reviewer agent</CardTitle>
              <CardDescription>
                Rule-based score, plus the LLM&apos;s opinion when enabled. The LLM can only raise a score.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {run.review_log.length === 0 ? (
                <p className="text-muted-foreground text-sm">No diffs reviewed yet.</p>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Iter.</TableHead>
                      <TableHead>File</TableHead>
                      <TableHead>Risk</TableHead>
                      <TableHead>Signals and concerns</TableHead>
                      <TableHead>Decision</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {run.review_log.map((r) => (
                      <TableRow key={r.diff_id}>
                        <TableCell className="font-mono">{r.iteration + 1}</TableCell>
                        <TableCell className="font-mono">{r.file_path}</TableCell>
                        <TableCell>
                          <RiskBadge risk={r.risk} />
                        </TableCell>
                        <TableCell className="max-w-md text-sm whitespace-normal">
                          {[...r.signals, ...r.concerns].join("; ")}
                        </TableCell>
                        <TableCell>
                          <Badge variant={r.decision === "auto-approved" ? "secondary" : "outline"}>
                            {r.decision}
                          </Badge>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="changes" className="space-y-4">
          {run.applied_diffs.length === 0 && (
            <p className="text-muted-foreground text-sm">No changes applied yet.</p>
          )}
          {run.applied_diffs.map((d) => (
            <Card key={d.diff_id} className="gap-3">
              <CardHeader>
                <CardTitle className="flex flex-wrap items-center gap-2 font-mono text-sm">
                  {d.file_path}
                  {d.review && <RiskBadge risk={d.review.risk} />}
                  <Badge variant="outline">approved by {d.approved_by}</Badge>
                  <span className="text-muted-foreground text-xs">
                    +{d.lines_added} / −{d.lines_removed}
                  </span>
                </CardTitle>
                {d.rationale && <CardDescription>{d.rationale}</CardDescription>}
              </CardHeader>
              <CardContent>
                <DiffView diff={d.unified_diff} />
              </CardContent>
            </Card>
          ))}
        </TabsContent>

        <TabsContent value="tests" className="space-y-4">
          {run.test_results.length === 0 && <p className="text-muted-foreground text-sm">No test runs yet.</p>}
          {[...run.test_results].reverse().map((t) => (
            <Card key={t.iteration} className={cn("gap-3", t.passed ? "border-risk-low/40" : "border-risk-high/40")}>
              <CardHeader>
                <CardTitle className="text-sm">
                  Iteration {t.iteration}: {t.passed ? "passed" : "failed"}
                </CardTitle>
                <CardDescription className="font-mono">
                  $ {t.command} · {t.summary}
                </CardDescription>
              </CardHeader>
              <CardContent>
                <pre className="bg-muted/40 max-h-80 overflow-auto rounded-md border p-3 font-mono text-xs whitespace-pre-wrap">
                  {t.stdout || "(no output)"}
                </pre>
              </CardContent>
            </Card>
          ))}
        </TabsContent>

        <TabsContent value="activity">
          <Card>
            <CardContent>
              <ol className="space-y-2">
                {run.events.map((e, i) => (
                  <li key={i} className="flex gap-3 text-sm">
                    <span className="text-muted-foreground w-20 shrink-0 font-mono text-xs leading-5">
                      {new Date(e.ts * 1000).toLocaleTimeString()}
                    </span>
                    <Badge variant="outline" className="w-24 shrink-0 justify-start font-mono">
                      {e.node}
                    </Badge>
                    <span>{e.message}</span>
                  </li>
                ))}
              </ol>
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
    </div>
  );
}
