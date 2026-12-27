"""How things look in the terminal."""

from __future__ import annotations

import sys
from typing import Any

from rich.console import Console, Group
from rich.markdown import Markdown
from rich.padding import Padding
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text
from rich.theme import Theme

from omnishell.config import Config
from omnishell.platforms import Platform

for _stream in (sys.stdout, sys.stderr):
    # Older Windows consoles default to a legacy code page that cannot print "✓".
    if hasattr(_stream, "reconfigure") and (_stream.encoding or "").lower() != "utf-8":
        _stream.reconfigure(encoding="utf-8", errors="replace")

THEME = Theme(
    {
        "brand": "bold #ffb454",
        "muted": "bright_black",
        "ok": "green",
        "warn": "yellow",
        "bad": "bold red",
        "risk.safe": "green",
        "risk.normal": "default",
        "risk.caution": "yellow",
        "risk.danger": "bold red",
        "risk.blocked": "bold white on red",
    }
)
console = Console(theme=THEME, highlight=False)
errors = Console(theme=THEME, highlight=False, stderr=True)

MODE_STYLES = {"newbie": "green", "pro": "cyan", "god": "bold red"}
MODE_HELP = {
    "newbie": "explains every command in detail and always asks",
    "pro": "short explanations and always asks",
    "god": "runs commands without asking, except ones that can destroy data",
}


def error(message: str) -> None:
    errors.print(Text.assemble(("✗ ", "bad"), message))


def note(message: str) -> None:
    console.print(Text(message, style="muted"))


def success(message: str) -> None:
    console.print(Text.assemble(("✓ ", "ok"), message))


def banner(config: Config, platform: Platform, problem: str | None) -> None:
    from omnishell import __version__
    from omnishell.llm import PROVIDERS

    settings = config.settings
    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="muted")
    grid.add_column()
    grid.add_row("System", f"{platform.name}, {platform.shell_label}")
    grid.add_row(
        "Assistant", f"{PROVIDERS[settings.provider].label}, {config.model_for(settings.provider) or 'no model'}"
    )
    grid.add_row(
        "Mode", Text.assemble((settings.mode, MODE_STYLES[settings.mode]), (f"  {MODE_HELP[settings.mode]}", "muted"))
    )
    console.print()
    console.print(Text.assemble(("OmniShell ", "brand"), (__version__, "muted")))
    console.print(Padding(grid, (0, 0, 0, 0)))
    if problem:
        console.print()
        console.print(Text.assemble(("! ", "warn"), problem))
        note("Until then you can still run commands with ! and use your snippets.")
    console.print()
    note("Say what you need, or type /help. Start a line with ! to run a command yourself.")
    console.print()


def answer(text: str) -> None:
    console.print()
    console.print(Padding(Markdown(text), (0, 2)))
    console.print()


def inspected(command: str) -> None:
    console.print(Text.assemble(("  looked at ", "muted"), (command, "muted italic")))


def step(data: dict[str, Any], platform: Platform, number: int = 1, total: int = 1) -> None:
    """A proposed command with its explanation and any warnings."""
    assessment = data["assessment"]
    risk = assessment["risk"]
    lexer = "powershell" if platform.family == "powershell" else "bash"
    parts: list[Any] = [Syntax(data["command"], lexer, theme="ansi_dark", background_color="default", word_wrap=True)]
    if data["explanation"]:
        parts.append(Text(data["explanation"], style="muted"))
    for reason in assessment["reasons"]:
        parts.append(Text(f"! {reason}", style=f"risk.{risk}"))
    title = f"Step {number} of {total}" if total > 1 else "Suggested command"
    border = {"danger": "red", "blocked": "red", "caution": "yellow"}.get(risk, "bright_black")
    console.print(Panel(Group(*parts), title=Text(title), title_align="left", border_style=border, padding=(0, 1)))


def run_summary(exit_code: int, duration_ms: int) -> None:
    seconds = duration_ms / 1000
    took = f"{seconds:.1f}s" if seconds < 60 else f"{int(seconds // 60)}m {int(seconds % 60)}s"
    if exit_code == 0:
        console.print(Text.assemble(("✓ ", "ok"), ("done in " + took, "muted")))
    else:
        console.print(Text.assemble(("✗ ", "bad"), (f"exit code {exit_code} after {took}", "muted")))


def history_table(records: list[dict[str, Any]]) -> None:
    if not records:
        note("No commands yet.")
        return
    table = Table(box=None, header_style="muted", padding=(0, 2, 0, 0))
    table.add_column("#", style="muted", justify="right")
    table.add_column("When", style="muted", no_wrap=True)
    table.add_column("", width=1)
    table.add_column("Command", ratio=3, overflow="fold")
    table.add_column("Asked", ratio=2, style="muted", overflow="ellipsis", no_wrap=True)
    marks = {"success": Text("✓", "ok"), "failed": Text("✗", "bad")}
    for record in reversed(records):
        when = record["timestamp"][:16].replace("T", " ")
        asked = record["query"] if record["query"] != record["command"] else ""
        table.add_row(str(record["id"]), when, marks.get(record["status"], Text("·", "muted")),
                      Text(record["command"]), Text(asked))  # fmt: skip
    console.print(table)


def stats_table(stats: dict[str, Any]) -> None:
    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="muted")
    grid.add_column(justify="right")
    grid.add_row("Commands", str(stats["total"]))
    grid.add_row("Succeeded", str(stats["success"]))
    grid.add_row("Failed", str(stats["failed"]))
    if stats["success_rate"] is not None:
        grid.add_row("Success rate", f"{stats['success_rate']}%")
    console.print(grid)


def snippets_table(snippets: list[dict[str, Any]]) -> None:
    if not snippets:
        note("No snippets yet. Save one with: omni snip save NAME 'command {{placeholder}}'")
        return
    table = Table(box=None, header_style="muted", padding=(0, 2, 0, 0))
    table.add_column("Name", style="brand", no_wrap=True)
    table.add_column("Command", overflow="fold")
    table.add_column("Description", style="muted")
    for item in snippets:
        table.add_row(item["name"], Text(item["command"]), Text(item["description"]))
    console.print(table)
