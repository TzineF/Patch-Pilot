"""Run a repository's test suite in an E2B sandbox (or locally, opt-in).

The whole working tree is packed into one tar.gz, uploaded to a fresh E2B VM,
unpacked, then the detected install and test commands run there. Nothing from
the cloned repo executes on your machine unless you pick SANDBOX=local.
"""
from __future__ import annotations

import io
import subprocess
import tarfile
from pathlib import Path

from tools import IGNORED_PARTS

SANDBOX_WORKDIR = "/home/user/repo"
OUTPUT_LIMIT = 6000


def _pack(root: Path) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for path in sorted(root.rglob("*")):
            rel = path.relative_to(root)
            if any(part in IGNORED_PARTS for part in rel.parts) or not path.is_file():
                continue
            tar.add(path, arcname=str(rel))
    return buf.getvalue()


def _summarize(returncode: int, stdout: str, stderr: str, test_command: str) -> dict:
    output = (stdout + ("\n" + stderr if stderr else "")).strip()
    lines = [l for l in stdout.strip().splitlines() if l.strip()]
    return {
        "passed": returncode == 0,
        "summary": lines[-1][:200] if lines else f"exit code {returncode}",
        "stdout": output[-OUTPUT_LIMIT:],
        "returncode": returncode,
        "command": test_command,
    }


def run_tests_e2b(root: Path, install_command: str, test_command: str) -> dict:
    from e2b import Sandbox

    try:
        from e2b import CommandExitException
    except ImportError:  # older SDKs
        from e2b.exceptions import CommandExitException  # type: ignore[no-redef]

    sandbox = Sandbox.create(timeout=900)
    try:
        sandbox.files.write("/tmp/repo.tar.gz", _pack(root))
        sandbox.commands.run(
            f"mkdir -p {SANDBOX_WORKDIR} && tar -xzf /tmp/repo.tar.gz -C {SANDBOX_WORKDIR}",
            timeout=120,
        )
        install_log = ""
        if install_command:
            try:
                res = sandbox.commands.run(f"cd {SANDBOX_WORKDIR} && {install_command}", timeout=600)
                install_log = res.stdout[-1500:]
            except CommandExitException as exc:
                install_log = f"[install exited {exc.exit_code}]\n{(exc.stdout + exc.stderr)[-1500:]}"
        try:
            proc = sandbox.commands.run(f"cd {SANDBOX_WORKDIR} && {test_command}", timeout=600)
            returncode, stdout, stderr = proc.exit_code, proc.stdout, proc.stderr
        except CommandExitException as exc:
            returncode, stdout, stderr = exc.exit_code, exc.stdout, exc.stderr
    finally:
        try:
            sandbox.kill()
        except Exception:
            pass
    result = _summarize(returncode, stdout, stderr, test_command)
    result["install_log"] = install_log
    return result


def run_tests_local(root: Path, install_command: str, test_command: str) -> dict:
    """Runs on YOUR machine. Only for the bundled sample or code you trust."""
    install_log = ""
    if install_command:
        inst = subprocess.run(install_command, shell=True, cwd=root, capture_output=True, text=True, timeout=600)
        install_log = (inst.stdout + inst.stderr)[-1500:]
    proc = subprocess.run(test_command, shell=True, cwd=root, capture_output=True, text=True, timeout=600)
    result = _summarize(proc.returncode, proc.stdout, proc.stderr, test_command)
    result["install_log"] = install_log
    return result


def run_tests(root: Path, install_command: str, test_command: str, backend: str = "e2b") -> dict:
    if backend == "local":
        return run_tests_local(root, install_command, test_command)
    return run_tests_e2b(root, install_command, test_command)
