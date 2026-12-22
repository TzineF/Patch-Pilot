"use client";

import { useState } from "react";
import { Check, Hand, Loader2, X } from "lucide-react";

import { DiffView } from "@/components/diff-view";
import { RiskBadge } from "@/components/risk-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import type { Decisions, Pending } from "@/lib/api";
import { cn } from "@/lib/utils";

type DiffPending = Extract<Pending, { type: "diff_review" }>;

export function HumanGate({
  pending,
  onSubmit,
}: {
  pending: DiffPending;
  onSubmit: (decisions: Decisions) => Promise<void>;
}) {
  const [decisions, setDecisions] = useState<Decisions>({});
  const [submitting, setSubmitting] = useState(false);
  const allDecided = pending.diffs.every((d) => decisions[d.diff_id]);

  const set = (id: string, action: "approve" | "reject") =>
    setDecisions((prev) => ({ ...prev, [id]: { action, reason: prev[id]?.reason ?? "" } }));
  const setReason = (id: string, reason: string) =>
    setDecisions((prev) => ({ ...prev, [id]: { action: "reject", reason } }));

  async function submit() {
    setSubmitting(true);
    try {
      await onSubmit(decisions);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Card className="border-risk-medium/50">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Hand className="text-risk-medium size-5" />
          Your review is needed
        </CardTitle>
        <CardDescription>
          Iteration {pending.iteration + 1}.{" "}
          {pending.forced
            ? "Force human review is on, so every diff comes to you."
            : "The reviewer agent flagged these diffs as too risky to approve on its own."}{" "}
          Nothing has been written to disk yet.
        </CardDescription>
        {pending.auto_approved.length > 0 && (
          <div className="text-muted-foreground flex flex-wrap items-center gap-2 pt-2 text-xs">
            Already auto-approved:
            {pending.auto_approved.map((a) => (
              <Badge key={a.file_path} variant="outline" className="font-mono">
                {a.file_path}
              </Badge>
            ))}
          </div>
        )}
      </CardHeader>
      <CardContent className="space-y-6">
        {pending.diffs.map((diff) => {
          const choice = decisions[diff.diff_id];
          return (
            <div key={diff.diff_id} className="space-y-3 rounded-lg border p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="font-mono text-sm font-medium">{diff.file_path}</span>
                  <RiskBadge risk={diff.review.risk} />
                </div>
                <div className="flex gap-2">
                  <Button
                    size="sm"
                    variant={choice?.action === "approve" ? "default" : "outline"}
                    onClick={() => set(diff.diff_id, "approve")}
                  >
                    <Check /> Approve
                  </Button>
                  <Button
                    size="sm"
                    variant={choice?.action === "reject" ? "destructive" : "outline"}
                    onClick={() => set(diff.diff_id, "reject")}
                  >
                    <X /> Reject
                  </Button>
                </div>
              </div>
              {diff.rationale && <p className="text-muted-foreground text-sm">{diff.rationale}</p>}
              <ul className="space-y-1 text-sm">
                {diff.review.signals.map((s) => (
                  <li key={`s-${s}`} className="text-risk-medium">• {s}</li>
                ))}
                {diff.review.concerns.map((c) => (
                  <li key={`c-${c}`} className="text-foreground/80">• {c}</li>
                ))}
              </ul>
              <DiffView diff={diff.unified_diff} />
              {choice?.action === "reject" && (
                <Textarea
                  placeholder="What should the coder change? This goes straight into its next attempt."
                  value={choice.reason}
                  onChange={(e) => setReason(diff.diff_id, e.target.value)}
                />
              )}
            </div>
          );
        })}
      </CardContent>
      <CardFooter className="justify-between gap-4">
        <span className={cn("text-muted-foreground text-sm", allDecided && "invisible")}>
          Approve or reject every diff to continue.
        </span>
        <Button onClick={submit} disabled={!allDecided || submitting}>
          {submitting && <Loader2 className="animate-spin" />}
          Submit review
        </Button>
      </CardFooter>
    </Card>
  );
}
