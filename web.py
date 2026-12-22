"""Start Patch Pilot's web UI with one command: backend + frontend together.

    python web.py                  # web UI in the browser
    python web.py --no-browser     # don't open the browser automatically

For the terminal version instead, use `python cli.py`.

Starts the FastAPI backend and the Next.js frontend, waits until both
answer, prints one link, and opens it. Logs from both appear here, each
line labelled. Ctrl+C stops both.

If a port is taken (say an API you started yourself is on 8000), the next
free one is used and the frontend is pointed at it.
"""
from __future__ import annotations

import argparse
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from banner import BRAND_BLUE

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
IS_WINDOWS = os.name == "nt"
console = Console()


def port_in_use(port: int) -> bool:
    for host in ("127.0.0.1", "::1"):
        family = socket.AF_INET6 if ":" in host else socket.AF_INET
        try:
            with socket.socket(family, socket.SOCK_STREAM) as s:
                s.settimeout(0.3)
                if s.connect_ex((host, port)) == 0:
                    return True
        except OSError:
            continue
    return False


def free_port(start: int) -> int:
    for port in range(start, start + 50):
        if not port_in_use(port):
            return port
    raise SystemExit(f"No free port found between {start} and {start + 49}.")


def answers(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=2) as r:
            return r.status < 500
    except Exception:
        return False


def stream(proc: subprocess.Popen, label: str, style: str) -> None:
    """Copy a child's output here, one labelled line at a time."""
    assert proc.stdout is not None
    for raw in iter(proc.stdout.readline, b""):
        line = raw.decode("utf-8", errors="replace").rstrip()
        if line:
            console.print(Text.assemble((f"{label} │ ", style), line), soft_wrap=True, highlight=False)


def stop(procs: list[subprocess.Popen]) -> None:
    for p in procs:
        if p.poll() is not None:
            continue
        if IS_WINDOWS:
            # npm starts node as a child; /T ends the whole tree.
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
        else:
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
    for p in procs:
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            p.kill()


def spawn(cmd: list[str], cwd: Path, env: dict | None = None) -> subprocess.Popen:
    return subprocess.Popen(
        cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL, start_new_session=not IS_WINDOWS,
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Start the Patch Pilot web UI (backend + frontend). For the terminal version, run: python cli.py")
    parser.add_argument("--api-port", type=int, default=8000, help="Backend port (default 8000, or the next free one).")
    parser.add_argument("--web-port", type=int, default=3000, help="Web UI port (default 3000, or the next free one).")
    parser.add_argument("--no-browser", action="store_true", help="Don't open the browser automatically.")
    args = parser.parse_args()

    def interrupt(*_):
        raise KeyboardInterrupt
    # Ctrl+Break on Windows and a plain kill elsewhere also stop both servers cleanly.
    signal.signal(signal.SIGBREAK if IS_WINDOWS else signal.SIGTERM, interrupt)

    # A small header of its own, so this is not mistaken for the CLI (python cli.py).
    console.print()
    console.print(Text.assemble(("  Patch Pilot  ", f"bold white on {BRAND_BLUE}"), ("  Web UI", "bold"),
                                ("   ·   for the terminal version, run python cli.py", "dim")))
    console.print()

    npm = shutil.which("npm")
    if not npm:
        console.print(Panel("Node.js is not installed (npm not found).\nInstall Node.js 20.9 or newer from "
                            "https://nodejs.org, then run this again.", title="Cannot start", border_style="red"))
        return 2
    if not (WEB / "node_modules").is_dir():
        console.print("[bold]First run:[/bold] installing the web app's packages (npm install)...")
        if subprocess.run([npm, "install"], cwd=WEB).returncode != 0:
            console.print("[red]npm install failed; see the output above.[/red]")
            return 1

    api_port, web_port = free_port(args.api_port), free_port(args.web_port)
    for wanted, got, what in ((args.api_port, api_port, "Backend"), (args.web_port, web_port, "Web UI")):
        if wanted != got:
            console.print(f"[yellow]{what}: port {wanted} is in use, using {got}.[/yellow]")

    api_url = f"http://127.0.0.1:{api_port}"
    web_url = f"http://localhost:{web_port}"
    procs = [
        # No --reload: runs write .py files into runs/, which would restart the server mid-run.
        spawn([sys.executable, "-m", "uvicorn", "api:app", "--port", str(api_port)], ROOT),
        spawn([npm, "run", "dev", "--", "--port", str(web_port)], WEB, env={**os.environ, "API_URL": api_url}),
    ]
    for proc, label, style in ((procs[0], "api", "cyan"), (procs[1], "web", "magenta")):
        threading.Thread(target=stream, args=(proc, label, style), daemon=True).start()

    try:
        console.print("[dim]Starting backend and web UI...[/dim]")
        deadline = time.time() + 180
        while not (answers(f"{api_url}/api/health") and answers(web_url)):
            dead = [p for p in procs if p.poll() is not None]
            if dead:
                console.print("[red]A server stopped while starting; see its log above.[/red]")
                stop(procs)
                return 1
            if time.time() > deadline:
                console.print("[red]Timed out waiting for the servers; see the logs above.[/red]")
                stop(procs)
                return 1
            time.sleep(1)

        link = Text.assemble(("  ➜  Open Patch Pilot: ", "bold"), (web_url, f"bold underline {BRAND_BLUE} link {web_url}"))
        console.print(Panel(Text.assemble(link, ("\n\n  Press Ctrl+C to stop both servers.", "dim")),
                            border_style=BRAND_BLUE, expand=False))
        if not args.no_browser:
            webbrowser.open(web_url)

        while all(p.poll() is None for p in procs):
            time.sleep(1)
        console.print("[red]A server stopped; shutting down the other.[/red]")
        stop(procs)
        return 1
    except KeyboardInterrupt:
        console.print("\n[yellow]Stopping...[/yellow]")
        stop(procs)
        console.print("Stopped.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
