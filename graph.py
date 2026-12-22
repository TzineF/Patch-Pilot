"""Patch Pilot: GitHub issue in, reviewed fix, pull request out.

Flow:
    START -> ingest -> planner -> explorer -> coder
        coder -> (diffs proposed?) -> reviewer
                 (no diffs)        -> tester
        reviewer -> (any diff needs a human, or FORCE_HUMAN_REVIEW) -> diff_review [interrupt]
                 -> (everything low risk)                           -> apply_diffs
        diff_review -> apply_diffs -> tester
        tester -> (pass, GitHub mode, changes applied) -> create_pr [optional interrupt] -> END
               -> (pass, demo mode) or (max iterations)  -> END
               -> (fail)                                  -> coder

`ingest` either fetches a GitHub issue and clones its repo, or copies the
bundled sample workspace (demo mode). `reviewer` scores each diff; low-risk
diffs are auto-approved and the rest pause on `interrupt()` with the
reviewer's notes. Only `apply_diffs` writes to disk, and only `create_pr`
talks to GitHub with write access.
"""
from __future__ import annotations

import operator
import shutil
import time
import uuid
from pathlib import Path
from typing import Annotated, Callable, TypedDict

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

import github_ops
from config import PROJECT_ROOT, Settings
from reviewer import decide, review_diffs
from sandbox import run_tests
from tools import Workspace, make_propose_tool, make_read_tools

SAMPLE_WORKSPACE = PROJECT_ROOT / "sample_workspace"
MAX_TOOL_ROUNDS = 12


class AgentState(TypedDict, total=False):
    # input
    issue_url: str
    objective: str
    test_command: str
    install_command: str
    # ingest
    issue: dict
    workspace_path: str
    branch: str
    language: str
    sandbox: str
    # crew
    plan: str
    workspace_context: str
    coder_summary: str
    pending_diffs: list[dict]      # proposed, awaiting review
    needs_human: list[dict]        # reviewer says a human must look
    diffs_to_apply: list[dict]     # approved, consumed by apply_diffs
    applied_diffs: Annotated[list[dict], operator.add]
    review_log: Annotated[list[dict], operator.add]
    review_feedback: str
    test_results: Annotated[list[dict], operator.add]
    last_test_passed: bool
    iteration: int
    max_iterations: int
    # output
    pr_url: str
    pr_skipped_reason: str
    status: str  # running | awaiting_review | done | failed


def _text(msg) -> str:
    """Plain text of a model reply. Gemini and Claude return a list of content
    parts (text, thinking, signatures); `.text` keeps only the text."""
    return msg.text if hasattr(msg, "text") else str(msg.content)


def _run_tool_loop(llm_with_tools, messages: list, handlers: dict[str, Callable[[dict], str]]) -> str:
    """Minimal tool-calling loop; returns the model's final text answer."""
    for _ in range(MAX_TOOL_ROUNDS):
        ai: AIMessage = llm_with_tools.invoke(messages)
        messages.append(ai)
        if not ai.tool_calls:
            return _text(ai)
        for call in ai.tool_calls:
            handler = handlers.get(call["name"])
            try:
                content = handler(call["args"]) if handler else f"ERROR: unknown tool {call['name']!r}"
            except Exception as exc:
                content = f"ERROR: {exc}"
            messages.append(ToolMessage(content=str(content), tool_call_id=call["id"]))
    messages.append(HumanMessage(content="Stop using tools and give your final answer now."))
    return _text(llm_with_tools.invoke(messages))


def default_llm_factory(settings: Settings):
    """The chat model for the provider in `settings` (see llm.make_chat_model)."""
    def make(thinking_level: str | None = None):
        from llm import ResilientLLM, make_chat_model

        problems = settings.llm_problems()
        if problems:
            raise RuntimeError(" ".join(problems))
        level = thinking_level or settings.thinking_level

        def build(model: str):
            return make_chat_model(settings.provider, model, settings.llm_api_key,
                                   base_url=settings.base_url, thinking_level=level)

        # Retries overload / rate-limit errors with backoff, then the fallback model.
        return ResilientLLM(
            build,
            [settings.llm_model, settings.llm_fallback_model],
            attempts=settings.llm_retries,
            max_delay=settings.llm_retry_max_wait,
        )

    return make


PLANNER_PROMPT = """You are the planning lead of a small coding team.
Given an objective (often a GitHub issue) and the repository layout, write a
short numbered plan (3-6 steps): what to inspect, what to change, and how to
verify. Name real files. Output only the plan."""

EXPLORER_PROMPT = """You are the codebase explorer of a small coding team.
Use list_dir, search_code and read_file to inspect the repository. Never
guess at file contents: read them. When you have seen everything relevant,
write a briefing for the coder: for each relevant file, its path, its role,
and the exact functions/lines that matter, including the suspected cause of
the bug. Do not propose code yet."""

CODER_PROMPT = """You are the software engineer of a small coding team.
You cannot write to disk. Call propose_edit with the COMPLETE new content of
each file you want to change. Every diff is scored by a reviewer agent;
small, well-scoped diffs are approved automatically, risky ones go to a
human. Keep changes minimal and scoped to the objective. Do not edit
existing tests unless the objective says so (adding a new regression test
file is fine). Use read_file to re-check current content. When done, stop
calling tools and summarize what you changed and why in 2-3 sentences."""


def build_graph(checkpointer, settings: Settings | None = None, llm_factory=None):
    settings = settings or Settings()
    make_llm = llm_factory or default_llm_factory(settings)

    # --- ingest -------------------------------------------------------------
    def ingest_node(state: AgentState) -> dict:
        update: dict = {
            "iteration": state.get("iteration", 0),
            "max_iterations": state.get("max_iterations", settings.max_iterations),
            "sandbox": settings.sandbox,
            "status": "running",
        }
        if state.get("issue_url"):
            issue = github_ops.fetch_issue(state["issue_url"], settings.github_token)
            root, branch = github_ops.clone_repo(issue, settings.runs_dir, settings.github_token)
            update.update(issue=issue, branch=branch, objective=github_ops.issue_to_objective(issue))
        else:
            root = settings.runs_dir / f"demo-{int(time.time())}-{uuid.uuid4().hex[:4]}"
            shutil.copytree(SAMPLE_WORKSPACE, root, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
            update["objective"] = state["objective"]
        detected = github_ops.detect_commands(root)
        update.update(
            workspace_path=str(root),
            language=detected["language"],
            install_command=state.get("install_command") or detected["install"],
            test_command=state.get("test_command") or detected["test"],
        )
        if not update["test_command"]:
            raise RuntimeError(
                "Could not detect how to run this repo's tests. Pass --test-command "
                "(and --install-command if needed)."
            )
        return update

    # --- planner / explorer -----------------------------------------------
    def planner_node(state: AgentState) -> dict:
        ws = Workspace(state["workspace_path"])
        response = make_llm().invoke([
            SystemMessage(content=PLANNER_PROMPT),
            HumanMessage(content=(
                f"Objective:\n{state['objective']}\n\n"
                f"Tests run with: {state['test_command']}\n\nRepository layout:\n{ws.tree()}"
            )),
        ])
        return {"plan": _text(response)}

    def explorer_node(state: AgentState) -> dict:
        ws = Workspace(state["workspace_path"])
        tools = make_read_tools(ws)
        handlers = {t.name: (lambda args, t=t: t.invoke(args)) for t in tools}
        briefing = _run_tool_loop(
            make_llm().bind_tools(tools),
            [SystemMessage(content=EXPLORER_PROMPT),
             HumanMessage(content=f"Objective:\n{state['objective']}\n\nPlan:\n{state.get('plan', '')}")],
            handlers,
        )
        return {"workspace_context": briefing}

    # --- coder --------------------------------------------------------------
    def coder_node(state: AgentState) -> dict:
        ws = Workspace(state["workspace_path"])
        iteration = state.get("iteration", 0)
        collected: list[dict] = []

        def handle_propose(args: dict) -> str:
            diff = ws.build_file_diff(args["file_path"], args["new_content"], args.get("rationale", ""), iteration)
            collected[:] = [d for d in collected if d["file_path"] != diff["file_path"]] + [diff]
            return f"Diff {diff['diff_id']} for {diff['file_path']} queued for review."

        read_tools = make_read_tools(ws)
        handlers = {t.name: (lambda args, t=t: t.invoke(args)) for t in read_tools}
        handlers["propose_edit"] = handle_propose

        briefing = [
            f"Objective:\n{state['objective']}",
            f"Plan:\n{state.get('plan', '')}",
            f"Explorer briefing:\n{state.get('workspace_context', '')}",
            f"Tests run with: {state.get('test_command')}",
        ]
        if state.get("applied_diffs"):
            applied = ", ".join(f"{d['file_path']} (diff {d['diff_id']})" for d in state["applied_diffs"])
            briefing.append(f"Already applied in earlier rounds: {applied}")
        if state.get("test_results"):
            last = state["test_results"][-1]
            briefing.append(f"Latest test run ({last['summary']}):\n{last['stdout'][-3000:]}")
        if state.get("review_feedback"):
            briefing.append(
                "A human reviewer REJECTED some of your previous diffs. Address this feedback:\n"
                + state["review_feedback"]
            )
        summary = _run_tool_loop(
            make_llm().bind_tools([*read_tools, make_propose_tool()]),
            [SystemMessage(content=CODER_PROMPT), HumanMessage(content="\n\n".join(briefing))],
            handlers,
        )
        return {"pending_diffs": collected, "review_feedback": "", "coder_summary": summary}

    # --- reviewer agent --------------------------------------------------------
    def reviewer_node(state: AgentState) -> dict:
        ws = Workspace(state["workspace_path"])
        llm = make_llm() if settings.reviewer_use_llm else None
        reviewed = review_diffs(state.get("pending_diffs", []), ws, state["objective"], llm)
        auto, human = decide(
            reviewed,
            force_human_review=settings.force_human_review,
            auto_approve_max_risk=settings.auto_approve_max_risk,
        )
        auto = [{**d, "approved_by": "reviewer agent (auto)"} for d in auto]
        log = [
            {"diff_id": d["diff_id"], "file_path": d["file_path"], "iteration": state.get("iteration", 0),
             **d["review"], "decision": "auto-approved" if d in auto else "sent to human"}
            for d in [*auto, *human]
        ]
        return {"diffs_to_apply": auto, "needs_human": human, "pending_diffs": [], "review_log": log}

    # --- human gate -------------------------------------------------------------
    def diff_review_node(state: AgentState) -> dict:
        """One interrupt() per invocation, no side effects before it: the node
        re-runs from the top on every resume."""
        risky = state.get("needs_human", [])
        auto = state.get("diffs_to_apply", [])
        if not risky:
            return {}
        decision = interrupt({
            "type": "diff_review",
            "iteration": state.get("iteration", 0),
            "forced": settings.force_human_review,
            "auto_approved": [{"file_path": d["file_path"], "risk": d["review"]["risk"]} for d in auto],
            "diffs": [
                {k: d[k] for k in ("diff_id", "file_path", "unified_diff", "rationale", "review")}
                for d in risky
            ],
        })
        decisions = (decision or {}).get("decisions", {})
        approved, notes = [], []
        for diff in risky:
            choice = decisions.get(diff["diff_id"], {})
            if choice.get("action") == "approve":
                approved.append({**diff, "approved_by": "human"})
            else:
                notes.append(f"- {diff['file_path']}: {choice.get('reason') or 'no reason given'}")
        return {"diffs_to_apply": auto + approved, "needs_human": [], "review_feedback": "\n".join(notes)}

    # --- apply / test -------------------------------------------------------------
    def apply_diffs_node(state: AgentState) -> dict:
        """The only node that writes to the workspace."""
        ws = Workspace(state["workspace_path"])
        applied = []
        for diff in state.get("diffs_to_apply", []):
            target = ws.resolve(diff["file_path"])
            if diff["new_content"] == "" and not diff.get("is_new_file"):
                target.unlink(missing_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(diff["new_content"])
            applied.append({k: v for k, v in diff.items() if k != "new_content"})
        return {"applied_diffs": applied, "diffs_to_apply": []}

    def tester_node(state: AgentState) -> dict:
        result = run_tests(
            Path(state["workspace_path"]), state.get("install_command", ""), state["test_command"], settings.sandbox
        )
        iteration = state.get("iteration", 0) + 1
        max_iterations = state.get("max_iterations", settings.max_iterations)
        status = "done" if result["passed"] else ("failed" if iteration >= max_iterations else "running")
        return {
            "test_results": [{**result, "iteration": iteration}],
            "last_test_passed": result["passed"],
            "iteration": iteration,
            "status": status,
        }

    # --- PR -----------------------------------------------------------------------
    def create_pr_node(state: AgentState) -> dict:
        if not settings.open_pr:
            return {"pr_skipped_reason": "PR creation disabled (--no-pr / OPEN_PR=false)"}
        if not settings.github_token:
            return {"pr_skipped_reason": "GITHUB_TOKEN not set"}
        title, body = github_ops.pr_title(state), github_ops.render_pr_body(state)
        if settings.confirm_before_pr:
            answer = interrupt({"type": "pr_confirm", "title": title, "body": body,
                                "repo": state["issue"]["full_name"], "branch": state["branch"],
                                "draft": settings.pr_draft})
            if (answer or {}).get("action") != "open":
                return {"pr_skipped_reason": "declined at PR confirmation"}
        url = github_ops.open_pull_request(state, settings.github_token, draft=settings.pr_draft)
        return {"pr_url": url}

    # --- routing --------------------------------------------------------------
    def route_after_coder(state: AgentState) -> str:
        return "reviewer" if state.get("pending_diffs") else "tester"

    def route_after_reviewer(state: AgentState) -> str:
        return "diff_review" if state.get("needs_human") else "apply_diffs"

    def route_after_tester(state: AgentState) -> str:
        if state.get("last_test_passed"):
            if state.get("issue") and state.get("applied_diffs"):
                return "create_pr"
            return END
        if state.get("iteration", 0) >= state.get("max_iterations", settings.max_iterations):
            return END
        return "coder"

    graph = StateGraph(AgentState)
    for name, fn in [
        ("ingest", ingest_node), ("planner", planner_node), ("explorer", explorer_node),
        ("coder", coder_node), ("reviewer", reviewer_node), ("diff_review", diff_review_node),
        ("apply_diffs", apply_diffs_node), ("tester", tester_node), ("create_pr", create_pr_node),
    ]:
        graph.add_node(name, fn)

    graph.add_edge(START, "ingest")
    graph.add_edge("ingest", "planner")
    graph.add_edge("planner", "explorer")
    graph.add_edge("explorer", "coder")
    graph.add_conditional_edges("coder", route_after_coder, {"reviewer": "reviewer", "tester": "tester"})
    graph.add_conditional_edges("reviewer", route_after_reviewer,
                                {"diff_review": "diff_review", "apply_diffs": "apply_diffs"})
    graph.add_edge("diff_review", "apply_diffs")
    graph.add_edge("apply_diffs", "tester")
    graph.add_conditional_edges("tester", route_after_tester,
                                {"coder": "coder", "create_pr": "create_pr", END: END})
    graph.add_edge("create_pr", END)
    return graph.compile(checkpointer=checkpointer)
