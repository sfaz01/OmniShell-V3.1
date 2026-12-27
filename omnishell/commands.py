"""Subcommands: everything `omni` does apart from the assistant itself."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable

from rich.prompt import Prompt
from rich.text import Text

from omnishell import __version__, platforms, ui
from omnishell.config import FIELD_TYPES, Config
from omnishell.llm import PROVIDERS, LLMError, configuration_problem, get_client
from omnishell.store import Store, fill_snippet


class _Unsuitable(Exception):
    """The arguments do not fit the subcommand, so this is a request in plain words."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        raise _Unsuitable(message)


def _store(config: Config) -> Store:
    return Store(config.dir / "history.db")


def setup(args: list[str]) -> int:
    _Parser(prog="omni setup").parse_args(args)
    config = Config()
    return run_setup(config)


def run_setup(config: Config) -> int:
    console = ui.console
    console.print()
    console.print("Which AI should OmniShell use?")
    ids = list(PROVIDERS)
    for number, provider in enumerate(PROVIDERS.values(), 1):
        ready = "" if configuration_problem(config, provider.id) or not provider.needs_key else "key saved"
        extra = ", ".join(x for x in (provider.note, ready) if x)
        console.print(Text.assemble((f"  {number} ", "brand"), provider.label, (f"  {extra}", "muted")))
    current = str(ids.index(config.saved.provider) + 1)
    choice = Prompt.ask(
        "Number", console=console, choices=[str(n) for n in range(1, len(ids) + 1)], default=current, show_choices=False
    )
    provider = PROVIDERS[ids[int(choice) - 1]]

    try:
        if provider.id == "custom":
            url = Prompt.ask(
                "Server address", console=console, default=config.saved.base_url or "http://localhost:1234/v1"
            )
            config.save(base_url=url)
        if provider.needs_key or provider.id == "custom":
            if provider.key_url:
                console.print(Text.assemble(("Get a key at ", "muted"), provider.key_url))
            hint = (
                "press Enter to keep the current one"
                if config.key_for(provider.id)
                else "it stays hidden while you paste"
            )
            if key := Prompt.ask(f"API key ({hint})", console=console, password=True).strip():
                config.save_key(provider.id, key)
        config.save(provider=provider.id)
    except ValueError as exc:
        ui.error(str(exc))
        return 1

    try:
        with console.status("Checking the connection", spinner="dots"):
            models = get_client(config).list_models()
    except LLMError as exc:
        ui.error(str(exc))
        ui.note("Your choices are saved. Fix this and run `omni doctor` to check again.")
        return 1

    model = config.model_for(provider.id)
    if models and model not in models:
        # Defaults age as providers retire models, so offer what is there now.
        if model:
            ui.note(f"{provider.label} does not list {model}.")
        for number, name in enumerate(models[:40], 1):
            console.print(Text.assemble((f"  {number:>2} ", "brand"), name))
        picked = Prompt.ask("Model (number or name)", console=console, default="1")
        name = models[int(picked) - 1] if picked.isdigit() and 0 < int(picked) <= len(models) else picked
        config.save_model(provider.id, name)
    elif provider.id == "ollama" and not models:
        ui.note(f"Ollama has no models yet. Get one with: ollama pull {model}")
    ui.success(f"Ready: {provider.label}, {config.model_for(provider.id)}")
    console.print("Try it: omni how much disk space do I have")
    return 0


def web(args: list[str]) -> int:
    parser = _Parser(prog="omni web")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    options = parser.parse_args(args)
    from omnishell.server import serve

    return serve(port=options.port, open_browser=not options.no_browser)


def models(args: list[str]) -> int:
    parser = _Parser(prog="omni models")
    parser.add_argument("--provider", choices=list(PROVIDERS))
    options = parser.parse_args(args)
    config = Config()
    provider = options.provider or config.settings.provider
    try:
        names = get_client(config, provider).list_models()
    except LLMError as exc:
        ui.error(str(exc))
        return 1
    current = config.model_for(provider)
    for name in names:
        ui.console.print(Text(f"* {name}", "ok") if name == current else Text(f"  {name}"))
    ui.note(f"Choose one with: omni config set model NAME  (now {current or 'none'})")
    return 0


def explain(args: list[str]) -> int:
    if not args:
        raise _Unsuitable
    from omnishell.engine import Engine
    from omnishell.session import Session

    config = Config()
    platform = platforms.detect(config.settings.shell)
    return Session(config, platform, _store(config), Engine(config, platform)).explain(" ".join(args))


def history(args: list[str]) -> int:
    parser = _Parser(prog="omni history")
    parser.add_argument("--search", default="")
    parser.add_argument("--failed", action="store_true")
    parser.add_argument("-n", "--limit", type=int, default=20)
    parser.add_argument("--clear", action="store_true")
    options = parser.parse_args(args)
    store = _store(Config())
    if options.clear:
        ui.success(f"Deleted {store.delete_history()} entries.")
        return 0
    ui.history_table(
        store.history(search=options.search, status="failed" if options.failed else "", limit=options.limit)
    )
    return 0


def stats(args: list[str]) -> int:
    _Parser(prog="omni stats").parse_args(args)
    ui.stats_table(_store(Config()).stats())
    return 0


def snip(args: list[str]) -> int:
    parser = _Parser(prog="omni snip")
    actions = parser.add_subparsers(dest="action", parser_class=_Parser)
    actions.add_parser("list")
    save = actions.add_parser("save")
    save.add_argument("name")
    save.add_argument("command")
    save.add_argument("-d", "--description", default="")
    run_parser = actions.add_parser("run")
    run_parser.add_argument("name")
    run_parser.add_argument("values", nargs="*", metavar="placeholder=value")
    remove = actions.add_parser("rm")
    remove.add_argument("name")
    options = parser.parse_args(args)

    config = Config()
    store = _store(config)
    if options.action in (None, "list"):
        ui.snippets_table(store.snippets())
        return 0
    if options.action == "save":
        try:
            store.save_snippet(options.name, options.command, options.description)
        except ValueError as exc:
            ui.error(str(exc))
            return 1
        ui.success(f"Saved. Run it with: omni snip run {options.name}")
        return 0
    if options.action == "rm":
        if store.delete_snippet(options.name):
            ui.success(f"Deleted {options.name}.")
            return 0
        ui.error(f"There is no snippet called {options.name}.")
        return 1

    from omnishell.engine import Engine
    from omnishell.session import Session

    platform = platforms.detect(config.settings.shell)
    session = Session(config, platform, store, Engine(config, platform))
    session.interactive = sys.stdin.isatty() and sys.stdout.isatty()
    return run_snippet(session, options.name, options.values)


def run_snippet(session, name: str, pairs: list[str]) -> int:  # type: ignore[no-untyped-def]
    snippet = session.store.snippet(name)
    if snippet is None:
        ui.error(f"There is no snippet called {name}. See them with: omni snip")
        return 1
    values: dict[str, str] = {}
    for pair in pairs:
        key, separator, value = pair.partition("=")
        if not separator:
            ui.error(f"Write values as name=value, not {pair}")
            return 1
        values[key] = value
    for field in snippet["fields"]:
        if not values.get(field["name"]) and session.interactive:
            values[field["name"]] = Prompt.ask(f"  {field['name']}", console=ui.console, default=field["default"] or "")
    try:
        command = fill_snippet(snippet["command"], values, session.platform.family)
    except ValueError as exc:
        ui.error(str(exc))
        return 1
    session.store.count_snippet_use(name)
    ui.console.print(Text.assemble(("$ ", "muted"), command))
    return session.run_direct(command, f"snippet: {name}")


def config(args: list[str]) -> int:
    parser = _Parser(prog="omni config")
    actions = parser.add_subparsers(dest="action", parser_class=_Parser)
    get = actions.add_parser("get")
    get.add_argument("name")
    set_parser = actions.add_parser("set")
    set_parser.add_argument("name")
    set_parser.add_argument("value")
    options = parser.parse_args(args)

    current = Config()
    provider = current.settings.provider
    values = {n: getattr(current.settings, n) for n in FIELD_TYPES if n != "models"}
    values["model"] = current.model_for(provider)
    if options.action is None:
        for name, value in values.items():
            ui.console.print(Text.assemble((f"{name:<18}", "muted"), str(value) or "(not set)"))
        ui.note(f"Saved in {current.dir}")
        return 0
    if options.action == "get":
        if options.name not in values:
            ui.error(f"Unknown setting: {options.name}")
            return 1
        print(values[options.name])
        return 0
    try:
        if options.name == "model":
            current.save_model(provider, options.value)
        else:
            current.save(**{options.name: options.value})
    except ValueError as exc:
        ui.error(str(exc))
        return 1
    ui.success(f"{options.name} is now {options.value or '(not set)'}")
    for variable, name in (*Config.ENV_FIELDS.items(), ("OMNISHELL_MODEL", "model")):
        if name == options.name and current.env.get(variable):
            ui.note(f"{variable} is set in your environment and takes priority over this.")
    return 0


def doctor(args: list[str]) -> int:
    parser = _Parser(prog="omni doctor")
    parser.add_argument("--offline", action="store_true", help="skip the check that contacts the provider")
    options = parser.parse_args(args)
    from omnishell.runner import plain_text, run_quiet
    from omnishell.server import WEB_ROOT

    current = Config()
    platform = platforms.detect(current.settings.shell)
    provider = PROVIDERS[current.settings.provider]
    healthy = True

    def report(name: str, ok: bool, detail: str, required: bool = True) -> None:
        nonlocal healthy
        healthy = healthy and (ok or not required)
        mark = ("✓", "ok") if ok else ("✗", "bad") if required else ("!", "warn")
        ui.console.print(Text.assemble(mark, f" {name:<16}", (detail, "muted")))

    report("OmniShell", True, f"{__version__}, Python {sys.version.split()[0]}")
    report("System", True, platform.name)
    result = run_quiet("echo omnishell-ok", platform, str(current.dir), timeout=30)
    works = plain_text(result.output).strip() == "omnishell-ok"
    report("Shell", works, f"{platform.shell_label} at {platform.shell_path}")
    managers = ", ".join(platform.package_managers)
    report("Packages", bool(managers), managers or "no package manager found", required=False)
    try:
        report("Data folder", True, f"{current.dir}, {_store(current).stats()['total']} commands in history")
    except Exception as exc:
        report("Data folder", False, f"{current.dir}: {exc}")
    report(
        "Dashboard",
        (WEB_ROOT / "index.html").is_file(),
        "ready" if (WEB_ROOT / "index.html").is_file() else "not built: npm install && npm run build",
        required=False,
    )
    problem = configuration_problem(current, provider.id)
    if problem or options.offline:
        report("AI provider", not problem, problem or f"{provider.label} (not contacted)", required=not options.offline)
    else:
        try:
            with ui.console.status("Contacting the provider", spinner="dots"):
                names = get_client(current).list_models()
            model = current.model_for(provider.id)
            known = not names or model in names or f"{model}:latest" in names
            report(
                "AI provider",
                known,
                f"{provider.label}, {model}" + ("" if known else " is not offered; see omni models"),
            )
        except LLMError as exc:
            report("AI provider", False, str(exc))
    return 0 if healthy else 1


COMMANDS: dict[str, Callable[[list[str]], int]] = {
    "setup": setup,
    "web": web,
    "models": models,
    "explain": explain,
    "history": history,
    "stats": stats,
    "snip": snip,
    "config": config,
    "doctor": doctor,
}


def run(name: str, args: list[str]) -> int | None:
    """Run a subcommand. None when the arguments read like a request instead."""
    try:
        return COMMANDS[name](args)
    except _Unsuitable as exc:
        if any(a.startswith("-") for a in args) or (
            name in ("snip", "config") and args[:1] and args[0] in ("save", "run", "rm", "get", "set", "list")
        ):
            ui.error(f"omni {name}: {exc}")
            return 2
        return None
