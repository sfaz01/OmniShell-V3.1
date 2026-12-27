"""
A terminal session: shows what the engine proposes, gets approval, runs it, and offers a
fix when it fails.
"""

from __future__ import annotations

import logging
import os
from collections import deque
from typing import Any

from rich.prompt import Prompt
from rich.text import Text

from omnishell import ui
from omnishell.config import Config
from omnishell.engine import Engine, Event
from omnishell.llm import LLMError
from omnishell.memory import ConversationMemory
from omnishell.platforms import Platform
from omnishell.runner import Result, plain_text, run_foreground
from omnishell.safety import assess
from omnishell.store import Store

logger = logging.getLogger(__name__)


class Session:
    def __init__(self, config: Config, platform: Platform, store: Store, engine: Engine, dry_run: bool = False) -> None:
        self.config = config
        self.platform = platform
        self.store = store
        self.engine = engine
        self.dry_run = dry_run
        self.interactive = True
        """False when nobody can answer a question, such as in a script."""
        self.memory = ConversationMemory()
        self.cwd = os.getcwd()
        self.last_failure: tuple[str, Result] | None = None

    # -- requests ----------------------------------------------------------------

    def request(self, text: str, attachment: str = "") -> int:
        """Handle one request. Returns an exit code for scripts."""
        events = self.engine.ask(text, self.memory, self.cwd, attachment, inspect=not self.dry_run)
        final = self._show_until_final(events, "Thinking")
        if final is None:
            return 1
        return self._run_plan(text, final["steps"]) if final["type"] == "plan" else 0

    def fix_last(self) -> int:
        if self.last_failure is None:
            ui.note("Nothing has failed in this session.")
            return 0
        command, result = self.last_failure
        plan = self._heal(command, result, [])
        return self._run_plan(f"Fix: {command}", plan) if plan else 0

    def explain(self, command: str) -> int:
        try:
            with ui.console.status("Reading the command", spinner="dots"):
                text = self.engine.explain(command)
        except LLMError as exc:
            ui.error(str(exc))
            return 1
        ui.answer(text)
        for reason in assess(command, self.platform.family).reasons:
            ui.console.print(Text(f"  ! {reason}", style="warn"))
        return 0

    def run_direct(self, command: str, query: str = "") -> int:
        """Run a command the user wrote or saved. Only destructive ones need a second look."""
        step = self.engine.step(command, cwd=self.cwd)
        if step["decision"] == "confirm":
            step["decision"] = "run"
        if step["decision"] == "block" or step["decision"] == "confirm_danger":
            ui.step(step, self.platform)
        return self._run_plan(query or command, [step], shown=True)

    # -- running -----------------------------------------------------------------

    def _show_until_final(self, events: Any, label: str) -> Event | None:
        """Display checks as they happen; return the answer (already shown) or the plan."""
        try:
            iterator = iter(events)
            while True:
                with ui.console.status(label, spinner="dots"):
                    event = next(iterator, None)
                if event is None:
                    return None
                if event["type"] == "inspect":
                    ui.inspected(event["command"])
                    continue
                if event["type"] == "answer":
                    ui.answer(event["text"])
                return event
        except LLMError as exc:
            ui.error(str(exc))
            return None

    def _run_plan(self, query: str, steps: list[Event], shown: bool = False) -> int:
        """Run steps in order. A fix replaces the step that failed, then the rest continue."""
        queue = deque(steps)
        total, number = len(steps), 0
        attempts = 0
        tried: list[str] = []
        while queue:
            step = queue.popleft()
            number += 1
            if not shown:  # an earlier step may have changed the folder
                step = self.engine.step(step["command"], step["explanation"], self.cwd)
            step = self._review(step, number, total, query, shown)
            shown = False
            if step is None:
                if queue:
                    ui.note("Stopped. The remaining steps were not run.")
                return 1
            if step.get("skipped"):
                continue
            result = self.execute(query, step["command"])
            if result.ok:
                continue
            tried.append(step["command"])
            if result.cancelled or not result.captured:
                return result.exit_code
            attempts += 1
            if attempts > self.config.settings.max_heal_attempts:
                if self.config.settings.max_heal_attempts:
                    ui.note("Still failing after several fixes, so stopping here.")
                return result.exit_code
            if not self._wants_fix():
                return result.exit_code
            fix = self._heal(step["command"], result, tried)
            if not fix:
                return result.exit_code
            queue.extendleft(reversed(fix))
            number, total = 0, len(queue)
        return 0

    def _wants_fix(self) -> bool:
        if self.config.settings.mode == "god":
            return True
        if not self.interactive:
            return False
        return Prompt.ask("  Find a fix?", console=ui.console, choices=["y", "n"], default="y") == "y"

    def _heal(self, command: str, result: Result, tried: list[str]) -> list[Event]:
        events = self.engine.heal(command, result.exit_code, result.output, self.memory, self.cwd, tried)
        final = self._show_until_final(events, "Working out what went wrong")
        return final["steps"] if final and final["type"] == "plan" else []

    def execute(self, query: str, command: str) -> Result:
        settings = self.config.settings
        logger.info("Running a command (%s mode)", settings.mode)
        result = run_foreground(command, self.platform, self.cwd)
        self.cwd = result.cwd
        output = plain_text(result.output)
        ui.run_summary(result.exit_code, result.duration_ms)
        self.store.add_history(
            query, command, "success" if result.ok else "cancelled" if result.cancelled else "failed",
            output=output if settings.history_output else "", mode=settings.mode, provider=settings.provider,
            exit_code=result.exit_code, duration_ms=result.duration_ms, cwd=self.cwd,
        )  # fmt: skip
        self.engine.remember_run(self.memory, command, result.exit_code, output)
        self.last_failure = None if result.ok else (command, result)
        return result

    def _review(self, step: Event, number: int, total: int, query: str, shown: bool) -> Event | None:
        """Show a step and get a decision. None means stop."""
        while True:
            if not shown:
                ui.step(step, self.platform, number, total)
            shown = False
            decision = step["decision"]
            if decision == "block":
                ui.error("OmniShell will not run this command.")
                return None
            if self.dry_run:
                self.store.add_history(query, step["command"], "dry-run", mode=self.config.settings.mode)
                return {**step, "skipped": True}
            if decision == "run":
                return step
            if not self.interactive:
                ui.error("This needs your approval, so run it in a terminal. To see it only, add --dry-run.")
                return None

            choice = self._ask_action(dangerous=decision == "confirm_danger", more=number < total)
            if choice == "run":
                return step
            if choice == "stop":
                return None
            if choice == "skip":
                return {**step, "skipped": True}
            if choice == "explain":
                self.explain(step["command"])
            elif choice == "edit":
                edited = self._edit(step["command"])
                if edited != step["command"]:
                    step = self.engine.step(edited, "Edited by you.", self.cwd)
            elif choice == "save":
                self._save_snippet(step["command"], query)
                shown = True

    def _ask_action(self, dangerous: bool, more: bool) -> str:
        actions = {"r": "run", "m": "edit", "x": "explain", "v": "save", "q": "stop"}
        labels = ["[bold]r[/]un", "[bold]m[/]odify", "e[bold]x[/]plain", "sa[bold]v[/]e", "[bold]q[/]uit"]
        if more:
            actions["s"] = "skip"
            labels.insert(4, "[bold]s[/]kip")
        else:
            actions["s"] = "stop"
        actions["e"] = "run"  # v3 used e for execute
        prompt = "  " + "  ".join(labels)
        default = "q" if dangerous else "r"
        choice = actions[
            Prompt.ask(prompt, console=ui.console, choices=list(actions), default=default, show_choices=False)
        ]
        if choice == "run" and dangerous:
            typed = Prompt.ask(
                "  [risk.danger]This cannot be undone.[/] Type yes to run it", console=ui.console, default="no"
            )
            return "run" if typed.strip().lower() == "yes" else "stop"
        return choice

    def _edit(self, command: str) -> str:
        from prompt_toolkit import prompt

        return prompt("  > ", default=command, multiline="\n" in command).strip() or command

    def _save_snippet(self, command: str, description: str) -> None:
        name = Prompt.ask("  Name for this snippet", console=ui.console, default="").strip()
        if not name:
            return
        try:
            self.store.save_snippet(name, command, description[:200])
            ui.success(f"Saved. Run it any time with: omni snip run {name}")
        except ValueError as exc:
            ui.error(str(exc))
