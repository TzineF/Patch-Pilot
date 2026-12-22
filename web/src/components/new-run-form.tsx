"use client";

import { useState } from "react";
import { ChevronDown, Loader2, Play } from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Separator } from "@/components/ui/separator";
import { Switch } from "@/components/ui/switch";
import type { HarnessConfig, NewRun, Provider } from "@/lib/api";

function ToggleRow({
  id,
  label,
  hint,
  checked,
  onChange,
}: {
  id: string;
  label: string;
  hint: string;
  checked: boolean;
  onChange: (v: boolean) => void;
}) {
  return (
    <div className="flex items-start justify-between gap-3">
      <div className="space-y-1">
        <Label htmlFor={id}>{label}</Label>
        <p className="text-muted-foreground text-xs">{hint}</p>
      </div>
      <Switch id={id} checked={checked} onCheckedChange={onChange} />
    </div>
  );
}

export function NewRunForm({
  config,
  onStart,
}: {
  config: HarnessConfig | null;
  onStart: (body: NewRun) => Promise<void>;
}) {
  const [issueUrl, setIssueUrl] = useState("");
  const [testCommand, setTestCommand] = useState("");
  const [installCommand, setInstallCommand] = useState("");
  const [forceHuman, setForceHuman] = useState<boolean | null>(null);
  const [maxRisk, setMaxRisk] = useState<string | null>(null);
  const [llmReviewer, setLlmReviewer] = useState<boolean | null>(null);
  const [openPr, setOpenPr] = useState<boolean | null>(null);
  const [draft, setDraft] = useState<boolean | null>(null);
  const [thinking, setThinking] = useState<string>("default");
  const [provider, setProvider] = useState<Provider | null>(null);
  const [apiKey, setApiKey] = useState("");
  const [model, setModel] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [advanced, setAdvanced] = useState(false);
  const [starting, setStarting] = useState(false);

  // Fall back to the server's defaults until the user changes a control.
  const v = {
    forceHuman: forceHuman ?? config?.force_human_review ?? false,
    maxRisk: maxRisk ?? config?.auto_approve_max_risk ?? "low",
    llmReviewer: llmReviewer ?? config?.reviewer_use_llm ?? true,
    openPr: openPr ?? config?.open_pr ?? true,
    draft: draft ?? config?.pr_draft ?? true,
  };

  // The selected provider, its server-side defaults, and what is still missing.
  const providerId: Provider = provider ?? config?.provider ?? "gemini";
  const info = config?.providers?.find((p) => p.id === providerId);
  const sameAsServer = providerId === config?.provider;
  const defaultModel =
    (sameAsServer ? config?.model : null) ?? info?.default_model ?? null;
  const needsBaseUrl = providerId === "openai-compatible";
  const serverBaseUrl = sameAsServer ? config?.base_url : null;
  const missing = [
    !apiKey.trim() && !info?.has_key && "an API key",
    !model.trim() && !defaultModel && "a model",
    needsBaseUrl && !baseUrl.trim() && !serverBaseUrl && "the service URL",
  ].filter(Boolean) as string[];

  function chooseProvider(next: string) {
    setProvider(next as Provider);
    setModel(""); // model names differ between providers
  }

  async function start() {
    setStarting(true);
    try {
      await onStart({
        issue_url: issueUrl.trim() || undefined,
        test_command: testCommand.trim() || undefined,
        install_command: installCommand.trim() || undefined,
        force_human_review: v.forceHuman,
        auto_approve_max_risk: v.maxRisk as NewRun["auto_approve_max_risk"],
        reviewer_use_llm: v.llmReviewer,
        open_pr: v.openPr,
        pr_draft: v.draft,
        provider: providerId,
        api_key: apiKey.trim() || undefined,
        model: model.trim() || undefined,
        base_url: needsBaseUrl ? baseUrl.trim() || undefined : undefined,
        thinking_level:
          providerId !== "gemini" || thinking === "default"
            ? undefined
            : (thinking as NewRun["thinking_level"]),
      });
      setIssueUrl("");
    } finally {
      setStarting(false);
    }
  }

  return (
    <Card className="gap-4">
      <CardHeader>
        <CardTitle>New run</CardTitle>
        <CardDescription>
          Paste a GitHub issue, or leave it empty to run the bundled 2-bug
          library demo.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="space-y-2">
          <Label htmlFor="issue">GitHub issue URL</Label>
          <Input
            id="issue"
            placeholder="https://github.com/owner/repo/issues/123"
            value={issueUrl}
            onChange={(e) => setIssueUrl(e.target.value)}
          />
        </div>

        <Separator />

        <div className="space-y-3">
          <div className="flex items-center justify-between gap-3">
            <Label>LLM provider</Label>
            <Select value={providerId} onValueChange={chooseProvider}>
              <SelectTrigger size="sm" className="w-44">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {(config?.providers ?? []).map((p) => (
                  <SelectItem key={p.id} value={p.id}>
                    {p.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-2">
            <Label htmlFor="api-key">API key</Label>
            <Input
              id="api-key"
              type="password"
              autoComplete="off"
              spellCheck={false}
              placeholder={
                info?.has_key
                  ? "Using the key from the server's .env"
                  : `Paste your ${info?.label ?? ""} API key`
              }
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
            />
            <p className="text-muted-foreground text-xs">
              Used for this run only. It is never saved or shown again.
            </p>
          </div>
          <div className="space-y-2">
            <Label htmlFor="model">Model</Label>
            <Input
              id="model"
              placeholder={
                defaultModel
                  ? `Default: ${defaultModel}`
                  : "Required: the model name from your provider"
              }
              value={model}
              onChange={(e) => setModel(e.target.value)}
            />
          </div>
          {needsBaseUrl && (
            <div className="space-y-2">
              <Label htmlFor="base-url">Service URL</Label>
              <Input
                id="base-url"
                placeholder={
                  serverBaseUrl
                    ? `Default: ${serverBaseUrl}`
                    : "e.g. https://openrouter.ai/api/v1"
                }
                value={baseUrl}
                onChange={(e) => setBaseUrl(e.target.value)}
              />
            </div>
          )}
        </div>

        <Separator />

        <ToggleRow
          id="force"
          label="Force human review"
          hint="Every diff comes to you, whatever its risk."
          checked={v.forceHuman}
          onChange={setForceHuman}
        />
        <div className="flex items-center justify-between gap-3">
          <div className="space-y-1">
            <Label>Auto-approve up to</Label>
            <p className="text-muted-foreground text-xs">
              Highest risk the reviewer may approve alone.
            </p>
          </div>
          <Select
            value={v.maxRisk}
            onValueChange={setMaxRisk}
            disabled={v.forceHuman}
          >
            <SelectTrigger size="sm" className="w-28">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="none">Nothing</SelectItem>
              <SelectItem value="low">Low</SelectItem>
              <SelectItem value="medium">Medium</SelectItem>
            </SelectContent>
          </Select>
        </div>
        <ToggleRow
          id="llm"
          label="LLM second opinion"
          hint="The LLM can raise a diff's risk, never lower it."
          checked={v.llmReviewer}
          onChange={setLlmReviewer}
        />

        <button
          type="button"
          onClick={() => setAdvanced((a) => !a)}
          className="text-muted-foreground hover:text-foreground flex items-center gap-1 text-xs"
        >
          <ChevronDown
            className={
              advanced
                ? "size-3.5 rotate-180 transition-transform"
                : "size-3.5 transition-transform"
            }
          />
          More options
        </button>

        {advanced && (
          <div className="space-y-4">
            <ToggleRow
              id="pr"
              label="Open a pull request"
              hint="Off: fix and test only."
              checked={v.openPr}
              onChange={setOpenPr}
            />
            <ToggleRow
              id="draft"
              label="Draft PR"
              hint="Open as a draft."
              checked={v.draft}
              onChange={setDraft}
            />
            {providerId === "gemini" && (
              <div className="flex items-center justify-between gap-3">
                <Label>Gemini thinking</Label>
                <Select value={thinking} onValueChange={setThinking}>
                  <SelectTrigger size="sm" className="w-28">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="default">Default</SelectItem>
                    <SelectItem value="minimal">Minimal</SelectItem>
                    <SelectItem value="low">Low</SelectItem>
                    <SelectItem value="medium">Medium</SelectItem>
                    <SelectItem value="high">High</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            )}
            <div className="space-y-2">
              <Label htmlFor="test">Test command</Label>
              <Input
                id="test"
                placeholder="auto-detect, e.g. pytest -q"
                value={testCommand}
                onChange={(e) => setTestCommand(e.target.value)}
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="install">Install command</Label>
              <Input
                id="install"
                placeholder="auto-detect, e.g. pip install -e ."
                value={installCommand}
                onChange={(e) => setInstallCommand(e.target.value)}
              />
            </div>
          </div>
        )}

        {config && missing.length > 0 && (
          <p className="text-risk-high text-xs">
            Add {missing.join(", ")} to start.
          </p>
        )}
        <Button
          className="w-full"
          onClick={start}
          disabled={starting || !config || missing.length > 0}
        >
          {starting ? <Loader2 className="animate-spin" /> : <Play />}
          {issueUrl.trim() ? "Fix this issue" : "Run the demo"}
        </Button>
      </CardContent>
    </Card>
  );
}
