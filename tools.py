"""Workspace tools for the coding crew.

A `Workspace` wraps one checked-out repository (the cloned GitHub repo, or a
copy of the bundled sample). `make_read_tools` / `make_propose_tool` build
LangChain tools bound to that workspace.

`propose_edit` never writes to disk. The coder node intercepts its calls and
collects the resulting diff dicts into graph state. Only the graph's
`apply_diffs` node writes files, and only after the reviewer or a human has
approved them.
"""
from __future__ import annotations

import difflib
import fnmatch
import re
import uuid
from pathlib import Path

from langchain_core.tools import StructuredTool

IGNORED_PARTS = {
    "__pycache__", ".pytest_cache", ".git", "node_modules", ".venv", "venv",
    ".mypy_cache", ".ruff_cache", "dist", "build", ".tox", ".next", "target",
}
MAX_TREE_LINES = 400
MAX_READ_LINES = 400
MAX_SEARCH_HITS = 60
TEST_PATTERNS = ("test_*.py", "*_test.py", "*.test.*", "*.spec.*", "*_test.go")


def is_test_path(path: str) -> bool:
    parts = Path(path).parts
    name = Path(path).name
    if any(p in {"tests", "test", "__tests__", "spec"} for p in parts[:-1]):
        return True
    return any(fnmatch.fnmatch(name, pat) for pat in TEST_PATTERNS)


class Workspace:
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()

    # -- helpers ---------------------------------------------------------
    def resolve(self, path: str) -> Path:
        """Resolve `path` inside the workspace, rejecting path traversal."""
        resolved = (self.root / path).resolve()
        if not resolved.is_relative_to(self.root):
            raise ValueError(f"Path {path!r} escapes the workspace.")
        return resolved

    def iter_files(self):
        for path in sorted(self.root.rglob("*")):
            rel = path.relative_to(self.root)
            if any(part in IGNORED_PARTS for part in rel.parts):
                continue
            if path.is_file():
                yield rel

    def tree(self, max_lines: int = MAX_TREE_LINES) -> str:
        lines: list[str] = []
        for path in sorted(self.root.rglob("*")):
            rel = path.relative_to(self.root)
            if any(part in IGNORED_PARTS for part in rel.parts):
                continue
            indent = "  " * (len(rel.parts) - 1)
            lines.append(f"{indent}{rel.name}{'/' if path.is_dir() else ''}")
            if len(lines) >= max_lines:
                lines.append(f"... (truncated at {max_lines} entries; use list_dir)")
                break
        return "\n".join(lines) or "(empty workspace)"

    def read_text(self, path: str) -> str:
        target = self.resolve(path)
        return target.read_text(errors="replace") if target.is_file() else ""

    # -- tool implementations -------------------------------------------
    def list_dir(self, path: str = ".") -> str:
        try:
            target = self.resolve(path)
        except ValueError as exc:
            return f"ERROR: {exc}"
        if not target.is_dir():
            return f"ERROR: {path!r} is not a directory."
        entries = [
            f"{e.name}/" if e.is_dir() else e.name
            for e in sorted(target.iterdir())
            if e.name not in IGNORED_PARTS
        ]
        return "\n".join(entries) or "(empty directory)"

    def read_file(self, path: str, start_line: int = 1, end_line: int | None = None) -> str:
        try:
            target = self.resolve(path)
        except ValueError as exc:
            return f"ERROR: {exc}"
        if not target.is_file():
            return f"ERROR: {path!r} is not a file or does not exist."
        lines = target.read_text(errors="replace").splitlines()
        start = max(1, start_line)
        end = min(len(lines), end_line or start + MAX_READ_LINES - 1)
        body = "\n".join(f"{i}: {lines[i - 1]}" for i in range(start, end + 1))
        if end < len(lines):
            body += f"\n... ({len(lines)} lines total; call again with start_line={end + 1})"
        return body or "(empty file)"

    def search_code(self, pattern: str, glob: str = "*") -> str:
        try:
            regex = re.compile(pattern)
        except re.error as exc:
            return f"ERROR: bad regex: {exc}"
        hits: list[str] = []
        for rel in self.iter_files():
            if not fnmatch.fnmatch(rel.name, glob):
                continue
            try:
                text = (self.root / rel).read_text(errors="strict")
            except (UnicodeDecodeError, OSError):
                continue  # binary or unreadable
            for no, line in enumerate(text.splitlines(), start=1):
                if regex.search(line):
                    hits.append(f"{rel}:{no}: {line.strip()[:200]}")
                    if len(hits) >= MAX_SEARCH_HITS:
                        return "\n".join(hits) + "\n... (more hits truncated)"
        return "\n".join(hits) or "(no matches)"

    def build_file_diff(self, file_path: str, new_content: str, rationale: str, iteration: int) -> dict:
        """Compute a diff dict for the review queue. No disk writes."""
        target = self.resolve(file_path)
        # Forward slashes on every OS: the reviewer's path rules match on "/".
        rel = target.relative_to(self.root).as_posix()
        is_new = not target.is_file()
        old_content = "" if is_new else target.read_text(errors="replace")
        diff_lines = list(
            difflib.unified_diff(
                old_content.splitlines(keepends=True),
                new_content.splitlines(keepends=True),
                fromfile="/dev/null" if is_new else f"a/{rel}",
                tofile=f"b/{rel}",
            )
        )
        added = sum(1 for l in diff_lines if l.startswith("+") and not l.startswith("+++"))
        removed = sum(1 for l in diff_lines if l.startswith("-") and not l.startswith("---"))
        return {
            "diff_id": uuid.uuid4().hex[:8],
            "file_path": rel,
            "unified_diff": "".join(diff_lines) or "(no changes, file already matches proposal)",
            "rationale": rationale,
            "new_content": new_content,
            "is_new_file": is_new,
            "lines_added": added,
            "lines_removed": removed,
            "proposed_at_iteration": iteration,
        }


def make_read_tools(ws: Workspace) -> list[StructuredTool]:
    return [
        StructuredTool.from_function(
            ws.list_dir,
            name="list_dir",
            description=(
                "List files and subdirectories under `path`, relative to the repo root. "
                "Directories end with '/'."
            ),
        ),
        StructuredTool.from_function(
            ws.read_file,
            name="read_file",
            description=(
                "Read a file relative to the repo root, with 1-indexed line numbers. "
                f"Returns at most {MAX_READ_LINES} lines; pass start_line/end_line to page."
            ),
        ),
        StructuredTool.from_function(
            ws.search_code,
            name="search_code",
            description=(
                "Search the repo for a Python regex. `glob` filters file names, e.g. '*.py'. "
                "Returns path:line: text hits."
            ),
        ),
    ]


def _propose_edit_schema(file_path: str, new_content: str, rationale: str) -> str:
    """Schema only: the coder node intercepts calls to this tool."""
    return "queued"


def make_propose_tool() -> StructuredTool:
    return StructuredTool.from_function(
        _propose_edit_schema,
        name="propose_edit",
        description=(
            "Propose replacing `file_path`'s full contents. This does NOT write to disk. "
            "Pass the COMPLETE new file content (not a patch). A diff is computed for you, "
            "scored by the reviewer agent, and approved automatically or by a human. "
            "`rationale` is a one-sentence explanation shown to reviewers. "
            "Call once per file."
        ),
    )
