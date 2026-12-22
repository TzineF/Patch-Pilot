"""HTTP API for the web frontend.

Runs the same LangGraph pipeline the CLI uses. Each run executes in a
background thread until it finishes or hits an `interrupt()` (a diff that
needs a human, or the final PR confirmation). The frontend polls
`GET /api/runs/{id}` and answers pauses with `POST /api/runs/{id}/resume`.

    uvicorn api:app --reload --port 8000

Runs live in memory, like the CLI's checkpointer: restarting the server
forgets them.
"""
from __future__ import annotations

import os
import threading
import time
import traceback
import uuid
from dataclasses import asdict
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from pydantic import BaseModel, Field

from config import PROVIDER_LABELS, PROVIDERS, Settings
from demo_data import DEMO_OBJECTIVE

SECRET_SETTINGS = {"github_token", "api_key"}  # never sent to the browser

NODES = ["ingest", "planner", "explorer", "coder", "reviewer", "diff_review",
         "apply_diffs", "tester", "create_pr"]


class RunRequest(BaseModel):
    issue_url: str | None = Field(None, description="GitHub issue URL. Empty runs the bundled demo.")
    objective: str | None = None
    test_command: str | None = None
    install_command: str | None = None
    provider: Literal["gemini", "anthropic", "openai", "openai-compatible"] | None = None
    # Write-only: used for this run, never stored on disk or returned by the API.
    api_key: str | None = Field(None, repr=False)
    base_url: str | None = None
    model: str | None = None
    thinking_level: Literal["minimal", "low", "medium", "high"] | None = None
    max_iterations: int | None = Field(None, ge=1, le=10)
    force_human_review: bool | None = None
    auto_approve_max_risk: Literal["none", "low", "medium"] | None = None
    reviewer_use_llm: bool | None = None
    open_pr: bool | None = None
    pr_draft: bool | None = None
    confirm_before_pr: bool | None = None


class Decision(BaseModel):
    action: Literal["approve", "reject"]
    reason: str = ""


class ResumeRequest(BaseModel):
    # diff_review pause: {diff_id: {action, reason}}
    decisions: dict[str, Decision] | None = None
    # pr_confirm pause: "open" or "skip"
    pr_action: Literal["open", "skip"] | None = None


class Run:
    def __init__(self, run_id: str, request: RunRequest, settings: Settings, graph_factory):
        self.id = run_id
        self.request = request
        self.settings = settings
        self.graph = graph_factory(InMemorySaver(), settings)
        self.config = {"configurable": {"thread_id": run_id}, "recursion_limit": 100}
        self.status = "queued"  # queued | running | paused | done | failed | error
        self.current_node: str | None = None
        self.completed_nodes: list[str] = []
        self.events: list[dict] = []
        self.pending: dict | None = None
        self.error: str | None = None
        self.created_at = time.time()
        self.lock = threading.Lock()

    def log(self, node: str, message: str, **data: Any) -> None:
        self.events.append({"ts": time.time(), "node": node, "message": message, **data})

    def state(self) -> dict:
        try:
            return dict(self.graph.get_state(self.config).values)
        except Exception:
            return {}


RUNS: dict[str, Run] = {}


def _settings_for(req: RunRequest) -> Settings:
    s = Settings()
    for name in ("provider", "base_url", "api_key", "model", "thinking_level", "max_iterations", "force_human_review", "auto_approve_max_risk",
                 "reviewer_use_llm", "open_pr", "pr_draft", "confirm_before_pr"):
        value = getattr(req, name)
        if value is not None:
            setattr(s, name, value)
    s.__post_init__()
    problems = s.llm_problems()
    if problems:
        raise ValueError(" ".join(problems))
    return s


def _describe(node: str, data: dict) -> str:
    if node == "ingest":
        issue = data.get("issue")
        where = f"issue #{issue['number']} in {issue['full_name']}" if issue else "the bundled demo repo"
        return f"Loaded {where}; tests run with `{data.get('test_command')}`"
    if node == "planner":
        return "Planner wrote the plan"
    if node == "explorer":
        return "Explorer mapped the relevant code"
    if node == "coder":
        return f"Coder proposed {len(data.get('pending_diffs', []))} file change(s)"
    if node == "reviewer":
        log = data.get("review_log", [])
        auto = sum(1 for r in log if r["decision"] == "auto-approved")
        return f"Reviewer auto-approved {auto} of {len(log)} diff(s)"
    if node == "diff_review":
        return "Human review recorded"
    if node == "apply_diffs":
        return f"Applied {len(data.get('applied_diffs', []))} approved change(s)"
    if node == "tester":
        r = data["test_results"][0]
        return f"Tests {'passed' if r['passed'] else 'failed'}: {r['summary']}"
    if node == "create_pr":
        return f"PR opened: {data['pr_url']}" if data.get("pr_url") else f"No PR: {data.get('pr_skipped_reason')}"
    return node


def _drive(run: Run, invoke_arg) -> None:
    """Stream the graph until it ends or pauses. Runs in a worker thread."""
    import llm

    llm.notify_hook.set(lambda message: run.log("llm", message))
    with run.lock:
        run.status, run.pending, run.error = "running", None, None
        run.current_node = "ingest" if not run.completed_nodes else run.current_node
        try:
            for update in run.graph.stream(invoke_arg, run.config, stream_mode="updates"):
                if "__interrupt__" in update:
                    if update["__interrupt__"]:
                        run.pending = update["__interrupt__"][0].value
                    continue
                node, data = next(iter(update.items()))
                run.completed_nodes.append(node)
                run.log(node, _describe(node, data or {}))
                run.current_node = _next_node(run)
            if run.pending:
                run.status = "paused"
                run.current_node = "diff_review" if run.pending["type"] == "diff_review" else "create_pr"
                run.log(run.current_node, "Waiting for you")
            else:
                final = run.state()
                run.status = "done" if final.get("last_test_passed") else "failed"
                run.current_node = None
        except Exception as exc:
            run.status, run.error, run.current_node = "error", str(exc), None
            run.log("error", f"Run failed: {exc}", trace=traceback.format_exc()[-2000:])


def _next_node(run: Run) -> str | None:
    snapshot = run.graph.get_state(run.config)
    return snapshot.next[0] if snapshot and snapshot.next else None


def _start_thread(run: Run, invoke_arg) -> None:
    threading.Thread(target=_drive, args=(run, invoke_arg), daemon=True).start()


def _public_diff(d: dict) -> dict:
    return {k: v for k, v in d.items() if k != "new_content"}


def serialize(run: Run, full: bool = True) -> dict:
    st = run.state()
    issue = st.get("issue")
    summary = {
        "id": run.id,
        "status": run.status,
        "created_at": run.created_at,
        "title": f"#{issue['number']} {issue['title']}" if issue else (
            "Issue " + run.request.issue_url if run.request.issue_url else "Demo: library with 2 bugs"),
        "repo": issue["full_name"] if issue else None,
        "iteration": st.get("iteration", 0),
        "pr_url": st.get("pr_url"),
    }
    if not full:
        return summary
    return {
        **summary,
        "error": run.error,
        "current_node": run.current_node,
        "completed_nodes": run.completed_nodes,
        "nodes": NODES,
        "events": run.events[-200:],
        "pending": run.pending,
        "settings": {**{k: (str(v) if k == "runs_dir" else v) for k, v in asdict(run.settings).items()
                        if k not in SECRET_SETTINGS},
                     "model": run.settings.llm_model},
        "issue": issue,
        "branch": st.get("branch"),
        "workspace_path": st.get("workspace_path"),
        "language": st.get("language"),
        "test_command": st.get("test_command"),
        "plan": st.get("plan"),
        "coder_summary": st.get("coder_summary"),
        "review_log": st.get("review_log", []),
        "applied_diffs": [_public_diff(d) for d in st.get("applied_diffs", [])],
        "test_results": st.get("test_results", []),
        "max_iterations": st.get("max_iterations", run.settings.max_iterations),
        "pr_skipped_reason": st.get("pr_skipped_reason"),
    }


def create_app(graph_factory=None) -> FastAPI:
    if graph_factory is None:
        from graph import build_graph

        graph_factory = lambda checkpointer, settings: build_graph(checkpointer, settings)  # noqa: E731

    app = FastAPI(title="Patch Pilot API", version="0.3.0")
    origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",") if o.strip()]
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"])

    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.get("/api/config")
    def config():
        s = Settings()
        return {
            "provider": s.provider,
            "model": s.llm_model or None,
            "base_url": s.base_url or None,
            # Per provider: its label, default model, and whether the server already has a key for it.
            "providers": [
                {"id": p, "label": PROVIDER_LABELS[p], "default_model": Settings(provider=p).llm_model or None,
                 "has_key": bool(Settings(provider=p).llm_api_key)}
                for p in PROVIDERS
            ],
            "thinking_level": s.thinking_level or None,
            "max_iterations": s.max_iterations,
            "force_human_review": s.force_human_review,
            "auto_approve_max_risk": s.auto_approve_max_risk,
            "reviewer_use_llm": s.reviewer_use_llm,
            "sandbox": s.sandbox,
            "open_pr": s.open_pr,
            "pr_draft": s.pr_draft,
            "confirm_before_pr": s.confirm_before_pr,
            "keys": {
                "LLM_API_KEY": bool(s.llm_api_key),
                "E2B_API_KEY": bool(os.getenv("E2B_API_KEY")),
                "GITHUB_TOKEN": bool(os.getenv("GITHUB_TOKEN")),
            },
            "demo_objective": DEMO_OBJECTIVE,
        }

    @app.post("/api/runs", status_code=201)
    def create_run(req: RunRequest):
        try:
            settings = _settings_for(req)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        initial: dict[str, Any] = {"objective": (req.objective or DEMO_OBJECTIVE).strip()}
        if req.issue_url and req.issue_url.strip():
            import github_ops

            try:
                github_ops.parse_issue_url(req.issue_url)
            except github_ops.GitHubError as exc:
                raise HTTPException(422, str(exc)) from exc
            initial["issue_url"] = req.issue_url.strip()
        for key in ("test_command", "install_command"):
            if getattr(req, key):
                initial[key] = getattr(req, key)
        run = Run(uuid.uuid4().hex[:10], req, settings, graph_factory)
        RUNS[run.id] = run
        run.log("ingest", "Run queued")
        _start_thread(run, initial)
        return serialize(run)

    @app.get("/api/runs")
    def list_runs():
        return [serialize(r, full=False) for r in sorted(RUNS.values(), key=lambda r: -r.created_at)]

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: str):
        run = RUNS.get(run_id)
        if not run:
            raise HTTPException(404, "Run not found")
        return serialize(run)

    @app.post("/api/runs/{run_id}/resume")
    def resume(run_id: str, body: ResumeRequest):
        run = RUNS.get(run_id)
        if not run:
            raise HTTPException(404, "Run not found")
        if run.status != "paused" or not run.pending:
            raise HTTPException(409, "Run is not waiting for input")
        if run.pending["type"] == "diff_review":
            if body.decisions is None:
                raise HTTPException(422, "decisions are required for a diff review")
            expected = {d["diff_id"] for d in run.pending["diffs"]}
            missing = expected - set(body.decisions)
            if missing:
                raise HTTPException(422, f"Missing decisions for: {', '.join(sorted(missing))}")
            answer = {"decisions": {k: v.model_dump() for k, v in body.decisions.items()}}
            run.log("diff_review", ", ".join(
                f"{d['file_path']}: {body.decisions[d['diff_id']].action}" for d in run.pending["diffs"]))
        else:
            if body.pr_action is None:
                raise HTTPException(422, "pr_action is required for the PR confirmation")
            answer = {"action": body.pr_action}
            run.log("create_pr", "You chose to open the PR" if body.pr_action == "open" else "You skipped the PR")
        run.pending, run.status = None, "running"
        _start_thread(run, Command(resume=answer))
        return serialize(run)

    return app


app = create_app()
