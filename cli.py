"""Terminal runner for Patch Pilot.

    python cli.py --issue https://github.com/<owner>/<repo>/issues/<n>   # issue in, PR out
    python cli.py                                                        # bundled 2-bug library demo
    python cli.py --preview                                              # offline walkthrough
    python cli.py --provider anthropic                                   # pick the LLM provider
"""
from __future__ import annotations

import argparse
import os
import sys
import uuid
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Confirm, Prompt
from rich.rule import Rule
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

from banner import render_banner, render_workflow
from config import DEFAULT_MODELS, PROVIDER_LABELS, PROVIDERS, Settings
from demo_data import DEMO_FILE, DEMO_FIXED, DEMO_OBJECTIVE

RISK_STYLE = {"low": "bold green", "medium": "bold yellow", "high": "bold red"}


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Patch Pilot in the terminal: GitHub issue in, reviewed PR out. "
                                            "For the web UI instead, run: python web.py")
    p.add_argument("--issue", help="GitHub issue URL. Without it, the bundled 2-bug library demo runs.")
    p.add_argument("--objective", default=DEMO_OBJECTIVE, help="Objective for demo mode (ignored with --issue).")
    p.add_argument("--test-command", help="Override the detected test command, e.g. 'pytest tests/unit -q'.")
    p.add_argument("--install-command", help="Override the detected dependency install command.")
    p.add_argument("--provider", choices=PROVIDERS,
                   help="LLM provider (default: LLM_PROVIDER, else gemini). The API key comes from .env "
                        "(LLM_API_KEY or the provider's own variable); if none is set you are asked for it.")
    p.add_argument("--model", help="Model ID for the provider (default: LLM_MODEL, else the provider's default: "
                                   + ", ".join(f"{k} → {v}" for k, v in DEFAULT_MODELS.items()) + ").")
    p.add_argument("--base-url", help="Service URL for --provider openai-compatible (e.g. OpenRouter, Groq, Ollama).")
    p.add_argument("--thinking-level", choices=("minimal", "low", "medium", "high"),
                   help="Gemini only: reasoning depth (default: the model's own default).")
    p.add_argument("--fallback-model", help="Model from the same provider to try if the main one stays overloaded.")
    p.add_argument("--max-iterations", type=int, help="Max propose/review/test loops.")
    p.add_argument("--force-human-review", action="store_true", default=None,
                   help="Send every diff to you, even ones the reviewer rates low risk.")
    p.add_argument("--auto-approve-max-risk", choices=("none", "low", "medium"),
                   help="Highest reviewer risk level that is auto-approved (default: low).")
    p.add_argument("--no-llm-reviewer", action="store_true", help="Use only the rule-based risk scorer.")
    p.add_argument("--sandbox", choices=("e2b", "local"), help="Where tests run (default: e2b).")
    p.add_argument("--no-pr", action="store_true", help="Fix and test, but don't push or open a PR.")
    p.add_argument("--ready", action="store_true", help="Open the PR as ready for review instead of draft.")
    p.add_argument("--yes-pr", action="store_true", help="Skip the final confirmation before opening the PR.")
    p.add_argument("--debug", action="store_true", help="Print the full Python traceback when a run fails.")
    p.add_argument("--preview", action="store_true", help="Offline walkthrough: no API calls, no writes.")
    return p.parse_args()


def settings_from_args(args: argparse.Namespace) -> Settings:
    s = Settings()
    if args.provider:
        s.provider = args.provider
    if args.base_url:
        s.base_url = args.base_url
    if args.model:
        s.model = args.model
    if args.thinking_level:
        s.thinking_level = args.thinking_level
    if args.fallback_model:
        s.fallback_model = args.fallback_model
    if args.max_iterations:
        s.max_iterations = args.max_iterations
    if args.force_human_review:
        s.force_human_review = True
    if args.auto_approve_max_risk:
        s.auto_approve_max_risk = args.auto_approve_max_risk
    if args.no_llm_reviewer:
        s.reviewer_use_llm = False
    if args.sandbox:
        s.sandbox = args.sandbox
    if args.no_pr:
        s.open_pr = False
    if args.ready:
        s.pr_draft = False
    if args.yes_pr:
        s.confirm_before_pr = False
    return s


# --- rendering -----------------------------------------------------------------

def render_header(console: Console, mode: str) -> None:
    render_banner(console)
    console.print()
    console.print(Text.assemble("  ", (" MODE ", "bold white on #304BFF"), " ", (mode, "bold white")))
    console.print()
    render_workflow(console)
    console.print(Rule(style="grey35"))


def render_settings(console: Console, s: Settings) -> None:
    policy = ("every diff goes to you (FORCE_HUMAN_REVIEW)" if s.force_human_review
              else "every diff goes to you" if s.auto_approve_max_risk == "none"
              else f"auto-approve up to [bold]{s.auto_approve_max_risk}[/bold] risk")
    console.print(f"[dim]Provider:[/dim] {PROVIDER_LABELS[s.provider]}   [dim]Model:[/dim] {s.llm_model or '(not set)'}"
                  + (f" (thinking: {s.thinking_level})" if s.thinking_level and s.provider == "gemini" else ""))
    console.print(f"[dim]Review policy:[/dim] {policy}   [dim]LLM reviewer:[/dim] "
                  f"{'on' if s.reviewer_use_llm else 'off'}   [dim]Sandbox:[/dim] {s.sandbox}")


def render_review_table(console: Console, log: list[dict]) -> None:
    table = Table(title="Reviewer agent", title_style="bold magenta", expand=True)
    table.add_column("File")
    table.add_column("Risk")
    table.add_column("Signals / concerns")
    table.add_column("Decision")
    for row in log:
        notes = "; ".join(row.get("signals", []) + row.get("concerns", []))
        decision_style = "green" if row["decision"] == "auto-approved" else "red"
        table.add_row(row["file_path"], Text(row["risk"], style=RISK_STYLE[row["risk"]]), notes,
                      Text(row["decision"], style=decision_style))
    console.print(table)


def render_diff(console: Console, diff: dict, label: str) -> None:
    review = diff.get("review", {})
    heading = Text()
    heading.append(f"{diff['file_path']}  ", style="bold")
    if review:
        heading.append(f"[{review['risk']} risk]\n", style=RISK_STYLE[review["risk"]])
    heading.append(diff.get("rationale") or "Proposed change", style="grey70")
    for note in review.get("signals", []) + review.get("concerns", []):
        heading.append(f"\n  • {note}", style="yellow")
    console.print(Panel(heading, title=label, border_style="red"))
    console.print(Syntax(diff["unified_diff"], "diff", theme="ansi_dark", line_numbers=True, word_wrap=True))


def collect_decisions(console: Console, payload: dict) -> dict:
    decisions: dict[str, dict] = {}
    why = "FORCE_HUMAN_REVIEW is on" if payload.get("forced") else "the reviewer flagged these as risky"
    console.print(f"\n[bold red]HUMAN GATE[/bold red]  Iteration {payload['iteration'] + 1}: {why}. "
                  "Nothing has been written to disk.")
    if payload.get("auto_approved"):
        names = ", ".join(f"{a['file_path']} ({a['risk']})" for a in payload["auto_approved"])
        console.print(f"[green]Already auto-approved by the reviewer:[/green] {names}")
    for diff in payload["diffs"]:
        render_diff(console, diff, "Needs your review · execution paused")
        if Confirm.ask("Approve this patch?", default=False):
            decisions[diff["diff_id"]] = {"action": "approve"}
            console.print("[green]Approved.[/green]")
        else:
            reason = Prompt.ask("What should the coder change?",
                                default="Keep the public API intact and make the smallest safe fix.")
            decisions[diff["diff_id"]] = {"action": "reject", "reason": reason}
            console.print("[yellow]Rejected.[/yellow] Feedback goes back to the coder.")
    return {"decisions": decisions}


def confirm_pr(console: Console, payload: dict) -> dict:
    console.print(Rule("[bold]Ready to open a pull request[/bold]"))
    console.print(f"[dim]Repo:[/dim] {payload['repo']}   [dim]Branch:[/dim] {payload['branch']}   "
                  f"[dim]Draft:[/dim] {payload['draft']}")
    console.print(Panel(Markdown(f"# {payload['title']}\n\n{payload['body']}"), border_style="cyan"))
    ok = Confirm.ask("Push the branch and open this PR?", default=True)
    return {"action": "open" if ok else "skip"}


def stream_until_pause(console: Console, graph, invoke_arg, config: dict):
    for update in graph.stream(invoke_arg, config, stream_mode="updates"):
        if "__interrupt__" in update:
            if update["__interrupt__"]:
                return update["__interrupt__"][0].value
            continue
        node, data = next(iter(update.items()))
        data = data or {}
        if node == "ingest":
            issue = data.get("issue")
            if issue:
                console.print(Panel(Text(f"#{issue['number']} {issue['title']}\n", style="bold")
                                    + Text(issue["url"], style="grey70"),
                                    title=f"Issue · {issue['full_name']}", border_style="grey35"))
            console.print(f"[green]✓[/green] Ingest: workspace at [dim]{data.get('workspace_path')}[/dim]")
            console.print(f"  language={data.get('language')}  test=[bold]{data.get('test_command')}[/bold]")
        elif node == "planner":
            console.print(Panel(data.get("plan", ""), title="Planner", border_style="cyan"))
        elif node == "explorer":
            console.print("[green]✓[/green] Explorer mapped the relevant code")
        elif node == "coder":
            console.print(f"[green]✓[/green] Coder proposed {len(data.get('pending_diffs', []))} file change(s)")
        elif node == "reviewer":
            render_review_table(console, data.get("review_log", []))
        elif node == "apply_diffs":
            console.print(f"[green]✓[/green] Applied {len(data.get('applied_diffs', []))} approved change(s)")
        elif node == "tester":
            r = data["test_results"][0]
            console.print(Panel(Syntax(r["stdout"] or "(no output)", "text", word_wrap=True),
                                title=f"Tests · iteration {r['iteration']} · {r['summary']}",
                                border_style="green" if r["passed"] else "red"))
        elif node == "create_pr":
            if data.get("pr_url"):
                console.print(Panel(f"[bold green]PR opened[/bold green]\n{data['pr_url']}", border_style="green"))
            else:
                console.print(f"[yellow]No PR opened:[/yellow] {data.get('pr_skipped_reason')}")
    return None


def report_failure(console: Console, exc: BaseException, settings: Settings, debug: bool = False) -> None:
    """Show what failed and where, and save the full traceback to runs/last-error.txt."""
    import traceback

    tb = traceback.extract_tb(exc.__traceback__)
    ours = [f for f in tb if "site-packages" not in f.filename and "dist-packages" not in f.filename]
    frame = (ours or tb)[-1] if tb else None
    where = f"{Path(frame.filename).name}:{frame.lineno} in {frame.name}()" if frame else "unknown location"
    full = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    log_path = settings.runs_dir / "last-error.txt"
    try:
        settings.runs_dir.mkdir(parents=True, exist_ok=True)
        log_path.write_text(full, encoding="utf-8")
        saved = f"Full traceback saved to {log_path}"
    except OSError:
        saved = "Could not save the traceback file."
    if debug:
        console.print(Syntax(full, "pytb", word_wrap=True))
    console.print(Panel(
        f"[bold]{type(exc).__name__}[/bold]: {exc}\n[dim]at {where}[/dim]\n\n{saved}"
        + ("" if debug else "\nRe-run with --debug to print it here."),
        title="Run failed", border_style="red"))


# --- modes -----------------------------------------------------------------------

def run_preview(console: Console, settings: Settings) -> int:
    """Offline: the real reviewer rules score a sample diff; a sample PR body renders."""
    import github_ops
    from graph import SAMPLE_WORKSPACE
    from reviewer import decide, review_diffs
    from tools import Workspace

    render_header(console, "OFFLINE WALKTHROUGH")
    render_settings(console, settings)
    ws = Workspace(SAMPLE_WORKSPACE)
    diffs = [
        ws.build_file_diff(DEMO_FILE, DEMO_FIXED, "Fix both library bugs without touching the tests.", 0),
        ws.build_file_diff("config/settings.py", "DEBUG = True\nAPI_KEY = 'sk-demo-123'\n",
                           "Example of a risky change the reviewer escalates.", 0),
    ]
    reviewed = review_diffs(diffs, ws, DEMO_OBJECTIVE, llm=None)
    auto, human = decide(reviewed, force_human_review=settings.force_human_review,
                         auto_approve_max_risk=settings.auto_approve_max_risk)
    log = [{"file_path": d["file_path"], **d["review"],
            "decision": "auto-approved" if d in auto else "sent to human"} for d in reviewed]
    render_review_table(console, log)
    for d in human:
        render_diff(console, d, "Would pause here for your review (preview)")
    state = {
        "issue": {"number": 42, "title": "Checkout and search are broken", "full_name": "you/library"},
        "plan": "1. Read library.py and its tests.\n2. Fix the two bugs.\n3. Run pytest in E2B.",
        "coder_summary": "Checkout now refuses when no copies are left, and search ignores case.",
        "applied_diffs": [{**d, "approved_by": "reviewer agent (auto)"} for d in auto],
        "test_results": [{"command": "python -m pytest -q", "passed": True, "summary": "8 passed in 0.03s",
                          "stdout": "8 passed in 0.03s"}],
        "iteration": 1, "sandbox": "e2b",
    }
    console.print(Panel(Markdown(f"# {github_ops.pr_title(state)}\n\n{github_ops.render_pr_body(state)}"),
                        title="Sample PR description", border_style="cyan"))
    console.print("[dim]Preview complete. No API calls, no file writes.[/dim]")
    return 0


def run_live(console: Console, args: argparse.Namespace, settings: Settings) -> int:
    from graph import build_graph

    render_header(console, "ISSUE → PR" if args.issue else "DEMO RUN")
    render_settings(console, settings)
    # Only prompt in a real terminal. Checking stdout too matters on Windows,
    # where an empty input device (NUL) also reports itself as a terminal.
    if not settings.llm_api_key and sys.stdin.isatty() and sys.stdout.isatty():
        # Typed in, hidden, and kept only for this run: never written to disk or shell history.
        settings.api_key = Prompt.ask(
            f"[bold]{PROVIDER_LABELS[settings.provider]} API key[/bold] [dim](input hidden; "
            f"to skip this, set {settings.llm_key_hint()} in .env)[/dim]",
            password=True,
        ).strip()
    problems = settings.llm_problems()
    required = ["E2B_API_KEY"] if settings.sandbox == "e2b" else []
    if args.issue and settings.open_pr:
        required.append("GITHUB_TOKEN")
    missing = [k for k in required if not os.getenv(k)]
    if problems or missing:
        lines = problems + ([f"Missing: {', '.join(missing)}"] if missing else [])
        console.print(Panel("\n".join(lines) +
                            "\n\nCopy .env.example to .env and fill it in, or try `python cli.py --preview`."
                            + ("\nUse --no-pr to run without a GitHub token." if "GITHUB_TOKEN" in missing else ""),
                            title="Cannot start", border_style="red"))
        return 2

    graph = build_graph(InMemorySaver(), settings)
    config = {"configurable": {"thread_id": str(uuid.uuid4())}, "recursion_limit": 100}
    initial = {"objective": args.objective.strip()}
    if args.issue:
        initial["issue_url"] = args.issue
    if args.test_command:
        initial["test_command"] = args.test_command
    if args.install_command:
        initial["install_command"] = args.install_command
    invoke_arg: dict | Command = initial
    try:
        while True:
            payload = stream_until_pause(console, graph, invoke_arg, config)
            if payload is None:
                break
            answer = confirm_pr(console, payload) if payload["type"] == "pr_confirm" else collect_decisions(console, payload)
            invoke_arg = Command(resume=answer)
    except KeyboardInterrupt:
        console.print("\n[yellow]Interrupted. Nothing pending was applied.[/yellow]")
        return 130
    except Exception as exc:
        report_failure(console, exc, settings, debug=args.debug)
        return 1

    final = graph.get_state(config).values
    auto = sum(1 for r in final.get("review_log", []) if r["decision"] == "auto-approved")
    human = len(final.get("review_log", [])) - auto
    if final.get("last_test_passed"):
        console.print(Panel(f"[bold green]TESTS PASS[/bold green] after {final.get('iteration')} iteration(s). "
                            f"Reviewer auto-approved {auto} diff(s); you reviewed {human}.\n"
                            f"Workspace: {final.get('workspace_path')}"
                            + (f"\nPR: {final['pr_url']}" if final.get("pr_url") else ""),
                            title="Done", border_style="green"))
        return 0
    console.print(Panel(f"[bold red]TESTS STILL FAIL[/bold red] after {final.get('iteration')} iteration(s). "
                        "No PR was opened.", title="Stopped", border_style="red"))
    return 1


def main() -> int:
    args = parse_args()
    console = Console()
    settings = settings_from_args(args)
    if args.preview:
        return run_preview(console, settings)
    return run_live(console, args, settings)


if __name__ == "__main__":
    raise SystemExit(main())
