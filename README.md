# OmniShell

Say what you need in plain words. OmniShell writes the command, you approve it, and when something fails it works out why and proposes a fix. It runs on **Windows, Linux and macOS**, in the terminal or in a dashboard in your browser.

![A failed command and the fix OmniShell proposes](docs/images/ask.png)

```text
$ omni how much disk space do I have
  looked at df -h
  You have 214 GB free on /, 12% used. Nothing is close to full.

$ cat build.log | omni what broke
$ omni set up a python project called weather
```

## Install

### Windows

Download `OmniShell-Setup.exe` from the [latest release](https://github.com/sfaz01/OmniShell-V3.1/releases/latest) and run it. It needs no administrator rights and no Python. The installer is not code-signed, so Windows SmartScreen may ask you to confirm.

There is also a portable `OmniShell-windows-x64.zip`: unpack it and run `omni.exe`.

### Linux and macOS

With Python 3.10 or newer and [pipx](https://pipx.pypa.io):

```bash
pipx install "omnishell[anthropic] @ git+https://github.com/sfaz01/OmniShell-V3.1"
```

This works on Windows too. Leave out `[anthropic]` if you will not use Claude. Releases also have a standalone build for Linux.

### Then

```bash
omni setup
```

Pick a provider and paste your key. Groq and Gemini have free tiers. With Ollama everything stays on your computer. `omni doctor` checks that it all works.

## Use

| Command | What it does |
|---|---|
| `omni` | Start a conversation. `!command` runs a command yourself, `/help` lists the rest |
| `omni WORDS` | Ask one thing and exit |
| `program \| omni WORDS` | Ask about another program's output |
| `omni web` | Open the dashboard |
| `omni explain 'COMMAND'` | Explain a command part by part |
| `omni snip save NAME 'COMMAND'` | Keep a command. `{{name}}` and `{{name=default}}` become questions |
| `omni snip run NAME [name=value]` | Run it. Works without an AI provider |
| `omni history [--search TEXT] [--failed]` | Past commands |
| `omni models`, `omni config` | See and change models and settings |
| `--dry-run`, `--mode`, `--provider`, `--model` | For one run, placed before the request |

The dashboard shows each plan step by step with live output, lets you answer programs that ask questions, and adds a system monitor, searchable history and snippets.

![Live processor, memory and storage use](docs/images/computer.png)

## Safety

| Mode | Behaviour |
|---|---|
| `newbie` | Explains every command in detail and always asks |
| `pro` (default) | Short explanations, always asks |
| `god` | Runs commands and fixes without asking, except ones that can destroy data |

In every mode:

- **Some commands never run**, such as formatting a disk, deleting system or home folders, encoded PowerShell, or piping a download into a shell. OmniShell parses the command, so `sudo sh -c "rm -r -f /"` is recognised as well as `rm -rf /`.
- **Commands that can destroy data need an extra confirmation**, including fixes the AI proposes and commands you edit.
- **To answer questions, the AI may run commands from a short read-only list** without asking. You see each one. Files that usually hold secrets are excluded. Turn this off with `omni config set auto_inspect false`.
- **Recognised passwords, keys and tokens are masked** before text goes to the provider or into history.
- **The dashboard listens only on your own computer** and needs a secret link that changes at every start.

This guards against mistakes. It is not a sandbox, and masking works by pattern, so read commands before you approve them. Avoid god mode when the AI is reading files or output you do not trust, because text in them can try to steer it.

Settings, keys and history are in `~/.config/omnishell`, or `%APPDATA%\OmniShell` on Windows. History from version 3 carries over.

## Develop

```bash
pip install -e ".[dev]"
```

```bash
pytest
```

The tests run real commands in every shell they find. CI runs them on Windows, Linux and macOS, then builds the Windows installer, installs it, uses it and removes it.

The dashboard is a React app in `src/`. Its build is committed in `omnishell/webui` so that installing needs no Node.js. After changing it:

```bash
npm ci
```

```bash
npm run lint && npm test && npm run build
```

For live reload, run `omni web --no-browser` and `npm run dev`, then open `http://localhost:3000/` with the `#token=...` part of the link that `omni web` prints.

| Module | Role |
|---|---|
| `platforms.py` | Detects the system, shell and package manager. The only place that knows how systems differ |
| `runner.py` | Runs commands with live output, on a pseudo-terminal where there is one |
| `safety.py` | Classifies commands |
| `engine.py`, `prompts.py` | The assistant, with no user interface |
| `llm.py` | Providers. Adding an OpenAI-compatible one is a single entry in `PROVIDERS` |
| `session.py`, `repl.py`, `commands.py`, `ui.py` | Terminal interface |
| `server.py` | Dashboard API |
| `store.py` | SQLite history and snippets, with migrations |

To publish a release, set `__version__` in `omnishell/__init__.py` on `main`. Then open the Actions tab, choose **Publish release** and click **Run workflow**. It runs every check, builds the installer and creates the tag and the release.

## License

[MIT](LICENSE)
