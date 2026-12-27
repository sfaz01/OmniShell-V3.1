"""Command-line entry point."""

from __future__ import annotations

import argparse
import logging
import os
import sys

from omnishell import __version__
from omnishell.config import MODES, Config, setup_logging

logger = logging.getLogger(__name__)

HELP = """\
examples:
  omni                                 start a conversation
  omni how much disk space do I have   ask one thing and exit
  cat error.log | omni what broke      ask about the output of another program
  omni --dry-run set up a python venv  see the commands without running them

commands:
  omni setup                           choose an AI provider and enter your key
  omni web                             open the dashboard in your browser
  omni explain 'tar -xzf a.tgz'        explain a command
  omni snip [list|save|run|rm]         reusable commands with {{placeholders}}
  omni history [--search TEXT]         past commands
  omni stats                           how many commands ran and succeeded
  omni models                          models your provider offers
  omni config [get|set] [NAME] [VALUE] settings
  omni doctor                          check that everything works
"""


def _parser() -> argparse.ArgumentParser:
    from omnishell.llm import PROVIDERS

    parser = argparse.ArgumentParser(
        prog="omni",
        description="OmniShell: say what you need, review the command, run it.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=HELP,
    )
    parser.add_argument("query", nargs="*", help="a request in plain words, or one of the commands below")
    parser.add_argument("--mode", choices=MODES, help="newbie explains more, god runs without asking")
    parser.add_argument("--provider", choices=list(PROVIDERS), help="AI provider for this run")
    parser.add_argument("--model", help="model for this run")
    parser.add_argument("--dry-run", action="store_true", help="show commands without running them")
    parser.add_argument("--version", action="version", version=f"OmniShell {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    setup_logging()
    try:
        return _dispatch(argv)
    except (KeyboardInterrupt, EOFError):  # Ctrl+C, or Ctrl+D at a question
        print()
        return 130
    except BrokenPipeError:  # `omni history | head`
        sys.stdout = None  # type: ignore[assignment]
        return 0


def _dispatch(argv: list[str]) -> int:
    from omnishell import commands

    # A word is a subcommand only if what follows fits it, so that requests such as
    # "history of linux" or "setup docker" still reach the assistant.
    if argv and argv[0] in commands.COMMANDS:
        handled = commands.run(argv[0], argv[1:])
        if handled is not None:
            return handled

    # Everything after the first plain word belongs to the request, dashes included.
    split = _first_plain_word(argv)
    args = _parser().parse_args(argv[:split])
    words = argv[split:]
    if "--dry-run" in words:
        args.dry_run = True
        words = [w for w in words if w != "--dry-run"]
    return _assist(args, " ".join(words))


def _first_plain_word(argv: list[str]) -> int:
    i = 0
    while i < len(argv):
        if not argv[i].startswith("-"):
            return i
        if argv[i] == "--":
            return i + 1
        i += 2 if argv[i] in ("--mode", "--provider", "--model") else 1
    return len(argv)


def _assist(args: argparse.Namespace, text: str) -> int:
    from omnishell import platforms, ui
    from omnishell.engine import Engine
    from omnishell.session import Session
    from omnishell.store import Store

    config = Config()
    config.override(provider=args.provider, mode=args.mode)
    config.model_override = args.model
    platform = platforms.detect(config.settings.shell)
    session = Session(config, platform, Store(config.dir / "history.db"), Engine(config, platform), args.dry_run)

    attachment = ""
    if not sys.stdin.isatty():
        attachment = _read_piped_input()
        session.interactive = _reopen_terminal() if text else False
    if text or attachment.strip():
        return session.request(text or "Explain this, and point out any problems.", attachment)
    if not sys.stdin.isatty():
        ui.error("Say what you need, for example: omni how much disk space do I have")
        return 2

    from omnishell.repl import repl

    return repl(session)


def _read_piped_input(limit: int = 5_000_000) -> str:
    """Text piped in, if any. Never waits on an input nobody is writing to."""
    if sys.platform != "win32":
        import select
        import stat

        mode = os.fstat(sys.stdin.fileno()).st_mode
        # Cron jobs and editors may leave an open pipe or socket with no data.
        if not stat.S_ISREG(mode) and not stat.S_ISFIFO(mode) and not select.select([sys.stdin], [], [], 0)[0]:
            return ""
    return sys.stdin.buffer.read(limit).decode("utf-8", errors="replace")


def _reopen_terminal() -> bool:
    """After reading piped input, take answers from the keyboard again."""
    if not sys.stdout.isatty():
        return False
    try:
        terminal = open("CONIN$" if sys.platform == "win32" else "/dev/tty")  # noqa: SIM115
        os.dup2(terminal.fileno(), 0)
        sys.stdin = open(0, closefd=False)  # noqa: SIM115
        return sys.stdin.isatty()
    except OSError:
        return False


if __name__ == "__main__":
    raise SystemExit(main())
