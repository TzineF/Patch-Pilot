"""Startup banner for the Patch Pilot CLI.

Big block letters with a left-to-right gradient in the logo's colours
(deep blue -> light blue). Solid blocks get the full colour and the box-drawing
"shadow" a darker shade of it, which gives the letters depth. The layout
adapts to the terminal: one line when wide, stacked when narrow, plain text
when very narrow. Rich drops the colours on its own when the output is not a
terminal or NO_COLOR is set.
"""
from __future__ import annotations

import tomllib
from pathlib import Path

from rich.console import Console
from rich.style import Style
from rich.text import Text

# Logo colours: the icon's blue, brightening to a light sky blue.
BRAND_BLUE = "#304BFF"
GRADIENT = [BRAND_BLUE, "#5B8CFF", "#A9C8FF"]
SHADOW_DIM = 0.45  # brightness of the box-drawing shadow vs. the solid block
TAGLINE = "From bugs to merged, with you in charge."
CREDIT = "Developed by Tahmid"

# "ANSI Shadow" style letters, 6 rows each.
GLYPHS: dict[str, list[str]] = {
    "P": ["██████╗ ", "██╔══██╗", "██████╔╝", "██╔═══╝ ", "██║     ", "╚═╝     "],
    "A": [" █████╗ ", "██╔══██╗", "███████║", "██╔══██║", "██║  ██║", "╚═╝  ╚═╝"],
    "T": ["████████╗", "╚══██╔══╝", "   ██║   ", "   ██║   ", "   ██║   ", "   ╚═╝   "],
    "C": [" ██████╗", "██╔════╝", "██║     ", "██║     ", "╚██████╗", " ╚═════╝"],
    "H": ["██╗  ██╗", "██║  ██║", "███████║", "██╔══██║", "██║  ██║", "╚═╝  ╚═╝"],
    "I": ["██╗", "██║", "██║", "██║", "██║", "╚═╝"],
    "L": ["██╗     ", "██║     ", "██║     ", "██║     ", "███████╗", "╚══════╝"],
    "O": [" ██████╗ ", "██╔═══██╗", "██║   ██║", "██║   ██║", "╚██████╔╝", " ╚═════╝ "],
    " ": ["  "] * 6,
}


def _word(text: str) -> list[str]:
    rows = [""] * 6
    for ch in text:
        glyph = GLYPHS[ch]
        width = max(len(r) for r in glyph)
        rows = [row + g.ljust(width) for row, g in zip(rows, glyph)]
    return [r.rstrip() for r in rows]


def _hex(color: str) -> tuple[int, int, int]:
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))  # type: ignore[return-value]


def _blend(t: float, dim: float = 1.0) -> str:
    """Colour at position t (0..1) along GRADIENT, optionally darkened."""
    stops = [_hex(c) for c in GRADIENT]
    pos = min(max(t, 0.0), 1.0) * (len(stops) - 1)
    i = min(int(pos), len(stops) - 2)
    a, b, f = stops[i], stops[i + 1], pos - i
    r, g, bl = (round((x + (y - x) * f) * dim) for x, y in zip(a, b))
    return f"#{r:02x}{g:02x}{bl:02x}"


def _gradient_art(rows: list[str]) -> Text:
    width = max(len(r) for r in rows)
    art = Text()
    for row in rows:
        for x, ch in enumerate(row):
            if ch == " ":
                art.append(ch)
                continue
            t = x / max(width - 1, 1)
            style = Style(color=_blend(t), bold=True) if ch == "█" else Style(color=_blend(t, SHADOW_DIM))
            art.append(ch, style)
        art.append("\n")
    return art


MARK_WIDTH = 14  # columns taken by the small logo tile and its padding


def _mark_and_info(version: str, with_mark: bool = True) -> Text:
    """The logo mark drawn with box characters, next to name, tagline and credit."""
    # A small blue tile with a white git branch, like the logo's app icon.
    tile = Style(color="white", bgcolor=BRAND_BLUE, bold=True)
    lines = [
        [("  │   ○  ", tile)],
        [("  │   │  ", tile)],
        [("  ○───╯  ", tile)],
    ]
    info = [
        Text.assemble(("Patch Pilot", Style(color="white", bold=True)), (f"  v{version}", "grey50")),
        Text(TAGLINE, style="grey70"),
        Text.assemble(("Developed by ", "grey50"), ("Tahmid", Style(color="white", bold=True))),
    ]
    out = Text()
    if not with_mark:  # narrow terminal: just the text lines
        for extra in info:
            out.append("  ")
            out.append_text(extra)
            out.append("\n")
        return out
    for parts, extra in zip(lines, info):
        row = Text("  ")
        for chunk, style in parts:
            row.append(chunk, style)
        row.pad_right(MARK_WIDTH - row.cell_len)
        out.append_text(row)
        out.append_text(extra)
        out.append("\n")
    return out


def _version() -> str:
    try:
        data = tomllib.loads((Path(__file__).resolve().parent / "pyproject.toml").read_text(encoding="utf-8"))
        return data["project"]["version"]
    except (OSError, KeyError, tomllib.TOMLDecodeError):
        return "dev"


def render_banner(console: Console) -> None:
    width = console.width
    one_line = _word("PATCH PILOT")
    if width >= max(len(r) for r in one_line) + 4:
        rows = one_line
    elif width >= max(len(r) for r in _word("PATCH")) + 4:
        rows = _word("PATCH") + _word("PILOT")
    else:
        rows = []

    console.print()
    if rows:
        art = _gradient_art(["  " + r for r in rows])
        console.print(art, soft_wrap=True, crop=False)  # trailing blank line separates art from info
    with_mark = width >= MARK_WIDTH + len(TAGLINE) + 2
    console.print(_mark_and_info(_version(), with_mark), end="", overflow="fold")


# Same steps as the web header. Single-width symbols stand in for its icons.
WORKFLOW = [
    ("◉", "Issue"),
    ("✦", "LLM Crew"),
    ("✓", "Reviewer Agent"),
    ("●", "You"),
    ("▶", "E2B Tests"),
    ("⇡", "Pull Request"),
]
STEP_STYLE = Style(color="#4ADE80", bgcolor="#0F2417", bold=True)  # the web badges' green
ARROW = (" → ", "grey50")


def _workflow_line(with_icons: bool) -> Text:
    line = Text("  ")
    for i, (icon, label) in enumerate(WORKFLOW):
        if i:
            line.append(*ARROW)
        line.append(f" {icon} {label} " if with_icons else f" {label} ", STEP_STYLE)
    return line


def render_workflow(console: Console) -> None:
    """The workflow as one line of green badges; icons are dropped if the terminal is too narrow."""
    line = _workflow_line(with_icons=True)
    if line.cell_len > console.width:
        line = _workflow_line(with_icons=False)
    console.print(line, no_wrap=True, overflow="ellipsis")


if __name__ == "__main__":
    console = Console()
    render_banner(console)
    console.print()
    render_workflow(console)
