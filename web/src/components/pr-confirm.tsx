"use client";

import { useState } from "react";
import { GitPullRequest, Loader2 } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import type { Pending } from "@/lib/api";

type PrPending = Extract<Pending, { type: "pr_confirm" }>;

export function PrConfirm({
  pending,
  onAnswer,
}: {
  pending: PrPending;
  onAnswer: (action: "open" | "skip") => Promise<void>;
}) {
  const [busy, setBusy] = useState<"open" | "skip" | null>(null);

  async function answer(action: "open" | "skip") {
    setBusy(action);
    try {
      await onAnswer(action);
    } finally {
      setBusy(null);
    }
  }

  return (
    <Card className="border-sky-500/50">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <GitPullRequest className="size-5 text-sky-400" />
          Tests pass. Open this pull request?
        </CardTitle>
        <CardDescription className="flex flex-wrap items-center gap-2">
          <span className="font-mono">{pending.repo}</span>
          <span>from</span>
          <span className="font-mono">{pending.branch}</span>
          {pending.draft && <Badge variant="outline">draft</Badge>}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="font-medium">{pending.title}</div>
        <pre className="bg-muted/40 max-h-96 overflow-auto rounded-md border p-4 text-xs leading-5 whitespace-pre-wrap">
          {pending.body}
        </pre>
      </CardContent>
      <CardFooter className="justify-end gap-2">
        <Button variant="outline" onClick={() => answer("skip")} disabled={busy !== null}>
          {busy === "skip" && <Loader2 className="animate-spin" />}
          Don&apos;t open
        </Button>
        <Button onClick={() => answer("open")} disabled={busy !== null}>
          {busy === "open" && <Loader2 className="animate-spin" />}
          Push and open PR
        </Button>
      </CardFooter>
    </Card>
  );
}
