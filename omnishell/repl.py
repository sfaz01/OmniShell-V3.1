"""The interactive prompt."""

from __future__ import annotations

import logging
import os
import re
import shlex
from collections.abc import Iterable
from pathlib import Path

from prompt_toolkit import PromptSession
from prompt_toolkit.auto_suggest import AutoSuggestFromHistory
from prompt_toolkit.completion import Completer, Completion, PathCompleter
from prompt_toolkit.document import Document
from prompt_toolkit.formatted_text import HTML
from prompt_toolkit.history import FileHistory
from prompt_toolkit.styles import Style
from rich.text import Text

from omnishell import ui
from omnishell.config import MODES
from omnishell.llm import PROVIDERS, configuration_problem
from omnishell.session import Session

logger = logging.getLogger(__name__)

HELP = {
    "!command": "run a command yourself, and get help if it fails",
    "cd folder": "change the current folder",
    "/fix": "fix the last command that failed",
    "/explain command": "explain a command",
    "/snip": "list snippets; /snip NAME runs one",
    "/history [text]": "past commands",
    "/stats": "how many commands ran and succeeded",
    "/mode [newbie|pro|god]": "how much OmniShell asks before running",
    "/provider [name]": "switch AI provider for this session",
    "/model [name]": "switch model for this session",
    "/clear": "forget this conversation",
    "/web": "how to open the dashboard",
    "/exit": "leave (or press Ctrl+D)",
}
COMMANDS = [entry.split()[0] for entry in HELP if entry.startswith("/")]
# v3 accepted these words without a slash.
PLAIN_WORDS = {"exit": "/exit", "quit": "/exit", "q": "/exit", "history": "/history", "stats": "/stats", "clear": "/clear", "help": "/help"}  # fmt: skip


class _Completer(Completer):
    def __init__(self, session: Session) -> None:
        self.session = session

    def get_completions(self, document: Document, event: object) -> Iterable[Completion]:
        text = document.text_before_cursor
        command, space, rest = text.partition(" ")
        if text.startswith("/") and not space:
            for name in (*COMMANDS, "/help"):
                if name.startswith(text):
                    yield Completion(name, -len(text))
        elif command in ("/mode", "/provider", "/snip"):
            options = {
                "/mode": MODES,
                "/provider": PROVIDERS,
                "/snip": [s["name"] for s in self.session.store.snippets()] if command == "/snip" else [],
            }[command]
            for name in options:
                if name.startswith(rest):
                    yield Completion(name, -len(rest))
        elif text.startswith("!") or command == "cd":
            word = re.split(r"\s", text)[-1].lstrip("!")
            paths = PathCompleter(
                expanduser=True, only_directories=command == "cd", get_paths=lambda: [self.session.cwd]
            )
            yield from paths.get_completions(Document(word, len(word)), event)  # type: ignore[arg-type]


def _short_path(path: str) -> str:
    home = str(Path.home())
    return "~" + path[len(home) :] if path == home or path.startswith(home + os.sep) else path


def repl(session: Session) -> int:
    config = session.config

    def toolbar() -> HTML:
        settings = config.settings
        return HTML(" {}  <mode>{}</mode>  {} {}").format(
            _short_path(session.cwd), settings.mode, PROVIDERS[settings.provider].label,
            config.model_for(settings.provider),
        )  # fmt: skip

    ui.banner(config, session.platform, configuration_problem(config, config.settings.provider))
    prompt: PromptSession[str] = PromptSession(
        history=FileHistory(str(config.dir / "prompt_history")),
        auto_suggest=AutoSuggestFromHistory(),
        completer=_Completer(session),
        complete_while_typing=False,
        bottom_toolbar=toolbar,
        style=Style.from_dict({"bottom-toolbar": "noreverse #888888", "mode": "bold", "prompt": "bold #ffb454"}),
    )
    while True:
        try:
            line = prompt.prompt([("class:prompt", "omni > ")]).strip()
        except KeyboardInterrupt:
            continue  # clears the line, like a shell
        except EOFError:
            return 0
        if not line:
            continue
        try:
            if handle(session, PLAIN_WORDS.get(line.lower(), line)):
                return 0
        except (KeyboardInterrupt, EOFError):
            ui.console.print()
            ui.note("Stopped.")
        except Exception as exc:
            logger.exception("Unexpected error")
            ui.error(f"Unexpected error: {exc}. Details are in {config.dir / 'omnishell.log'}")


def handle(session: Session, line: str) -> bool:
    """Handle one line. True means leave."""
    if line.startswith("!"):
        if command := line[1:].strip():
            session.run_direct(command)
        return False
    if line == "cd" or re.match(r"cd\s+\S+$|cd\s+['\"].*['\"]$", line):
        _change_folder(session, line[2:].strip().strip("'\""))
        return False
    if not line.startswith("/") or re.match(r"/\w+/", line):  # "/etc/hosts is broken" is a request
        session.request(line)
        return False
    name, _, rest = line.partition(" ")
    return _slash(session, name.lower(), rest.strip())


def _change_folder(session: Session, target: str) -> None:
    path = os.path.normpath(os.path.join(session.cwd, os.path.expanduser(target or "~")))
    if os.path.isdir(path):
        session.cwd = path
    else:
        ui.error(f"There is no folder {path}")


def _slash(session: Session, name: str, rest: str) -> bool:
    config, store = session.config, session.store
    if name in ("/exit", "/quit"):
        return True
    if name == "/help":
        for entry, meaning in HELP.items():
            ui.console.print(Text.assemble((f"  {entry:<24}", "brand"), (meaning, "muted")))
    elif name == "/fix":
        session.fix_last()
    elif name == "/explain" and rest:
        session.explain(rest)
    elif name == "/history":
        ui.history_table(store.history(search=rest, limit=20))
    elif name == "/stats":
        ui.stats_table(store.stats())
    elif name == "/snip":
        if rest:
            from omnishell.commands import run_snippet

            words = shlex.split(rest, posix=session.platform.system != "windows")
            run_snippet(session, words[0], words[1:])
        else:
            ui.snippets_table(store.snippets())
    elif name in ("/mode", "/provider"):
        key = name[1:]
        if rest:
            try:
                config.override(**{key: rest})
            except ValueError as exc:
                ui.error(str(exc))
                return False
            if key == "provider":
                config.model_override = None
                if problem := configuration_problem(config, rest):
                    ui.error(problem)
        ui.note(
            f"{key}: {getattr(config.settings, key)}"
            + (f"  {ui.MODE_HELP[config.settings.mode]}" if key == "mode" else "")
        )
    elif name == "/model":
        if rest:
            config.model_override = rest
        ui.note(f"model: {config.model_for(config.settings.provider)}")
    elif name == "/clear":
        session.memory.clear()
        ui.note("Starting fresh.")
    elif name == "/web":
        ui.note("Run `omni web` in another terminal window.")
    else:
        ui.error(f"Unknown command {name}. Type /help for the list.")
    return False
