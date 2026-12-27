"""
Running commands.

``Run`` executes one command in the background and buffers its output; the web app
streams from it. ``run_foreground`` runs a command attached to the user's terminal, so
password prompts, progress bars and full-screen programs work, while keeping a copy of
the output for history and self-healing.

Both report the directory the command finished in, so ``cd`` carries over.
"""

from __future__ import annotations

import codecs
import logging
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

from omnishell.platforms import Platform

if sys.platform != "win32":
    # Imported up front: _claim_terminal runs between fork and exec, where importing
    # could deadlock on a lock held by another thread.
    import fcntl
    import pty
    import select
    import struct
    import termios
    import tty

logger = logging.getLogger(__name__)

IS_WINDOWS = sys.platform == "win32"
MAX_CAPTURE = 2_000_000
"""Characters of output kept in memory per command. The newest output wins."""
CWD_VARIABLE = "OMNISHELL_CWD_FILE"
SCRIPT_VARIABLE = "OMNISHELL_SCRIPT"

# Programs that draw on the whole screen. On Windows, where there is no pseudo-terminal
# to copy output from, they get the real console and their output is not captured.
FULL_SCREEN = re.compile(
    r"^\s*(vim?|nvim|nano|less|more|ssh|wsl|python3?|ipython|node|pwsh|powershell|cmd|edit)(\.exe)?\s*$"
    r"|^\s*(vim?|nvim|nano|less|more|ssh|edit)(\.exe)?\s",
    re.IGNORECASE,
)

_ANSI = re.compile(
    r"\x1b\[[0-?]*[ -/]*[@-~]"  # colours, cursor movement
    r"|\x1b\][^\x07\x1b]*(\x07|\x1b\\)"  # window titles, links
    r"|\x1b[PX^_][^\x1b]*\x1b\\|\x1b[@-Z\\-_=>]|\x1b[()][A-Z0-9]"
)


def plain_text(output: str) -> str:
    """Terminal output as it would look once printed: no colours, no overwritten lines."""
    text = _ANSI.sub("", output).replace("\r\n", "\n")
    lines = [line.rstrip("\r").rsplit("\r", 1)[-1] for line in text.split("\n")]
    text = "\n".join(lines)
    while "\b" in text:  # backspaces erase the character before them
        shorter = re.sub(r"[^\n\x08]\x08", "", text)
        text = shorter if shorter != text else text.replace("\b", "")
    return "".join(ch for ch in text if ch in "\n\t" or ch >= " ")


@dataclass
class Result:
    exit_code: int
    output: str
    duration_ms: int
    cwd: str
    captured: bool = True
    cancelled: bool = False

    @property
    def ok(self) -> bool:
        return self.exit_code == 0


# --------------------------------------------------------------------------------------
# Building the command line
# --------------------------------------------------------------------------------------

_POWERSHELL_TEMPLATE = """\
$ProgressPreference = 'SilentlyContinue'
try {{ [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false) }} catch {{}}
$OutputEncoding = [Text.UTF8Encoding]::new($false)
$global:LASTEXITCODE = 0
$script:omniOk = $true
try {{
. {{
{command}
$script:omniOk = $?
}}
}} catch {{
[Console]::Error.WriteLine(($_ | Out-String).Trim())
$script:omniOk = $false
}} finally {{
if ($env:{variable}) {{ [IO.File]::WriteAllText($env:{variable}, (Get-Location -PSProvider FileSystem).ProviderPath) }}
}}
if ($script:omniOk) {{ exit 0 }}
if ($global:LASTEXITCODE) {{ exit $global:LASTEXITCODE }}
exit 1
"""


# The script travels in an environment variable. As an encoded argument it would make
# Windows PowerShell 5.1 print errors as XML, and as a plain one its quotes would be lost.
_POWERSHELL_LOADER = (
    f"$omniScript = $env:{SCRIPT_VARIABLE}; $env:{SCRIPT_VARIABLE} = $null; . ([ScriptBlock]::Create($omniScript))"
)


def build_command(command: str, platform: Platform, cwd_file: str) -> tuple[list[str], dict[str, str]]:
    """The process to start for ``command``, and the environment variables it needs."""
    env = {CWD_VARIABLE: cwd_file}
    if platform.family == "powershell":
        env[SCRIPT_VARIABLE] = _POWERSHELL_TEMPLATE.format(command=command, variable=CWD_VARIABLE)
        return [platform.shell_path, "-NoLogo", "-NoProfile", "-Command", _POWERSHELL_LOADER], env
    # The trap runs even when the command calls `exit` itself.
    prelude = f"trap 'pwd > \"${CWD_VARIABLE}\"' EXIT\n"
    return [platform.shell_path, "-c", prelude + command], env


class _CwdFile:
    """Temporary file through which the shell reports its final directory."""

    def __init__(self, fallback: str) -> None:
        self.fallback = fallback
        fd, self.path = tempfile.mkstemp(prefix="omnishell-cwd-")
        os.close(fd)

    def read(self) -> str:
        try:
            value = Path(self.path).read_text(encoding="utf-8").rstrip("\r\n")
        except (OSError, UnicodeDecodeError):
            value = ""
        Path(self.path).unlink(missing_ok=True)
        return value if value and os.path.isdir(value) else self.fallback


def _environment(extra: dict[str, str]) -> dict[str, str]:
    env = {**os.environ, **extra}
    if getattr(sys, "frozen", False):
        # The packaged app points the loader at its own libraries. Programs we start
        # must use the system's.
        for name in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
            original = env.pop(f"{name}_ORIG", None)
            if original is None:
                env.pop(name, None)
            else:
                env[name] = original
    return env


def _exit_code(returncode: int) -> int:
    # Popen reports death by signal N as -N; shells call it 128+N.
    return 128 - returncode if returncode < 0 else returncode


# --------------------------------------------------------------------------------------
# Background runs
# --------------------------------------------------------------------------------------


class Run:
    """A command running in the background with a bounded output buffer."""

    def __init__(self, command: str, platform: Platform, cwd: str) -> None:
        self.id = uuid.uuid4().hex
        self.command = command
        self.started = time.time()
        self.result: Result | None = None
        self._cwd = cwd
        self._changed = threading.Condition()
        self._chunks: list[tuple[int, str]] = []
        self._length = 0  # total characters ever produced
        self._kept = 0  # characters still in _chunks
        self._cancelled = False
        self._master: int | None = None
        self._cwd_file = _CwdFile(cwd)

        argv, extra = build_command(command, platform, self._cwd_file.path)
        env = _environment(extra)
        try:
            if IS_WINDOWS:
                self._process = subprocess.Popen(
                    argv, cwd=cwd, env=env,
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW,
                )  # fmt: skip
            else:
                self._start_on_pty(argv, env, cwd)
        except OSError:
            self._cwd_file.read()  # removes the file
            raise
        threading.Thread(target=self._pump, name=f"run-{self.id[:8]}", daemon=True).start()

    def _start_on_pty(self, argv: list[str], env: dict[str, str], cwd: str) -> None:
        """A pseudo-terminal, so programs show colours and can ask questions."""
        self._master, slave = pty.openpty()
        try:
            _set_window_size(self._master, 30, 120)
            env.setdefault("TERM", "xterm-256color")
            env.update(PAGER="cat", GIT_PAGER="cat", SYSTEMD_PAGER="cat")  # no one can scroll it
            self._process = subprocess.Popen(
                argv, cwd=cwd, env=env, stdin=slave, stdout=slave, stderr=slave,
                start_new_session=True, preexec_fn=_claim_terminal,
            )  # fmt: skip
        except BaseException:
            os.close(self._master)
            self._master = None
            raise
        finally:
            os.close(slave)

    def _pump(self) -> None:
        decoder = codecs.getincrementaldecoder("utf-8")("replace")

        def feed(data: bytes) -> None:
            self._append(decoder.decode(data))

        if self._master is not None:
            _drain_pty(self._master, self._process, feed)
        else:
            _drain_pipe(self._process, feed)
        self._append(decoder.decode(b"", final=True))
        result = Result(
            exit_code=_exit_code(self._process.wait()),
            output=self.output(),
            duration_ms=int((time.time() - self.started) * 1000),
            cwd=self._cwd_file.read(),
            cancelled=self._cancelled,
        )
        with self._changed:
            if self._master is not None:
                os.close(self._master)
                self._master = None
            self.result = result
            self._changed.notify_all()

    def _append(self, text: str) -> None:
        if not text:
            return
        with self._changed:
            self._chunks.append((self._length, text))
            self._length += len(text)
            self._kept += len(text)
            while self._kept > MAX_CAPTURE and len(self._chunks) > 1:
                self._kept -= len(self._chunks.pop(0)[1])
            self._changed.notify_all()

    def output(self) -> str:
        with self._changed:
            return "".join(text for _, text in self._chunks)

    def stream(self, offset: int = 0, heartbeat: float = 10.0) -> Iterator[tuple[int, str]]:
        """Yield ``(next_offset, text)`` until the command ends.

        ``offset`` resumes a dropped stream. Empty text is a heartbeat.
        """
        while True:
            with self._changed:
                if offset >= self._length and self.result is None:
                    self._changed.wait(timeout=heartbeat)
                parts = []
                for start, text in self._chunks:
                    if start + len(text) > offset:
                        parts.append(text[max(0, offset - start) :])
                finished = self.result is not None
                offset = self._length
            yield offset, "".join(parts)
            if finished:
                return

    def write(self, text: str) -> None:
        """Type into the running command."""
        data = text.encode("utf-8")
        with self._changed:
            if self.result is not None:
                return
            if self._master is not None:
                os.write(self._master, data)
                return
        assert self._process.stdin is not None
        try:
            self._process.stdin.write(data.replace(b"\n", b"\r\n"))
            self._process.stdin.flush()
        except OSError:
            logger.info("Run %s no longer accepts input", self.id)

    def cancel(self) -> None:
        """Stop the command and everything it started."""
        if self.result is not None:
            return
        self._cancelled = True
        if IS_WINDOWS:
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(self._process.pid)],
                capture_output=True, check=False, creationflags=subprocess.CREATE_NO_WINDOW,
            )  # fmt: skip
            return
        self._signal(signal.SIGINT)
        threading.Thread(target=self._escalate, daemon=True).start()

    def _escalate(self) -> None:
        for sig, grace in ((signal.SIGTERM, 2.0), (signal.SIGKILL, 2.0)):
            if self.wait(grace):
                return
            self._signal(sig)

    def _signal(self, sig: int) -> None:
        try:
            os.killpg(self._process.pid, sig)
            if self._master is not None:
                # Job control may have put the foreground program in its own group.
                foreground = os.tcgetpgrp(self._master)
                if foreground > 0 and foreground != self._process.pid:
                    os.killpg(foreground, sig)
        except OSError:
            pass

    def wait(self, timeout: float | None = None) -> bool:
        with self._changed:
            return self._changed.wait_for(lambda: self.result is not None, timeout)


# A command can finish while something it started (`server &`, a GUI program) still holds
# its output open, so waiting for end-of-file alone would hang. Both functions stop once
# the command itself has exited and its output has been read.


def _drain_pty(master: int, process: subprocess.Popen, feed: Callable[[bytes], object]) -> None:
    while True:
        exited = process.poll() is not None
        if select.select([master], [], [], 0 if exited else 0.1)[0]:
            try:
                data = os.read(master, 65536)
            except OSError:  # Linux reports EIO once the terminal is closed
                return
            if not data:
                return
            feed(data)
        elif exited:
            return


def _drain_pipe(process: subprocess.Popen, feed: Callable[[bytes], object]) -> None:
    assert process.stdout is not None
    fd = process.stdout.fileno()

    def read() -> None:
        try:
            while data := os.read(fd, 65536):
                feed(data)
        except OSError:
            pass

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    while True:
        try:
            process.wait(timeout=0.2)
            reader.join(timeout=1.0)
            return
        except subprocess.TimeoutExpired:
            continue
        except KeyboardInterrupt:  # the command receives Ctrl+C too; let it decide
            continue


def _claim_terminal() -> None:
    """In the child: make the pseudo-terminal its controlling terminal (sudo needs one)."""
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)


def _set_window_size(fd: int, rows: int, columns: int) -> None:
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))


# --------------------------------------------------------------------------------------
# Quiet and foreground runs
# --------------------------------------------------------------------------------------


def run_quiet(command: str, platform: Platform, cwd: str, timeout: float = 20.0) -> Result:
    """Run without showing output. Used for automatic read-only checks."""
    run = Run(command, platform, cwd)
    if not run.wait(timeout):
        run.cancel()
        run.wait(5)
        return Result(124, run.output() + f"\n(stopped after {timeout:.0f}s)", int(timeout * 1000), cwd)
    assert run.result is not None
    return run.result


class _Capture:
    def __init__(self) -> None:
        self._decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self._parts: list[str] = []
        self._size = 0

    def feed(self, data: bytes) -> str:
        text = self._decoder.decode(data)
        self._parts.append(text)
        self._size += len(text)
        while self._size > MAX_CAPTURE and len(self._parts) > 1:
            self._size -= len(self._parts.pop(0))
        return text

    def text(self) -> str:
        return "".join(self._parts)


def run_foreground(command: str, platform: Platform, cwd: str) -> Result:
    """Run attached to the user's terminal and return a copy of the output."""
    cwd_file = _CwdFile(cwd)
    argv, extra = build_command(command, platform, cwd_file.path)
    env = _environment(extra)
    capture = _Capture()
    captured = True
    started = time.time()
    try:
        if not IS_WINDOWS and sys.stdin.isatty() and sys.stdout.isatty():
            code = _foreground_pty(argv, env, cwd, capture)
        elif IS_WINDOWS and FULL_SCREEN.match(command) and sys.stdout.isatty():
            captured = False
            argv = [platform.shell_path, "-NoLogo", "-NoProfile", "-Command", command]
            code = _wait(subprocess.Popen(argv, cwd=cwd, env=env))
        else:
            code = _foreground_pipe(argv, env, cwd, capture)
    finally:
        final_cwd = cwd_file.read()
    code = _exit_code(code)
    return Result(
        exit_code=code,
        output=capture.text(),
        duration_ms=int((time.time() - started) * 1000),
        cwd=final_cwd,
        captured=captured,
        cancelled=code in (130, 0xC000013A),
    )


def _wait(process: subprocess.Popen) -> int:
    """Wait, leaving Ctrl+C to the child, which receives it as well."""
    while True:
        try:
            return process.wait()
        except KeyboardInterrupt:
            continue


def _foreground_pipe(argv: list[str], env: dict[str, str], cwd: str, capture: _Capture) -> int:
    process = subprocess.Popen(argv, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

    def show(data: bytes) -> None:
        sys.stdout.write(capture.feed(data))
        sys.stdout.flush()

    _drain_pipe(process, show)
    return process.wait()


def _foreground_pty(argv: list[str], env: dict[str, str], cwd: str, capture: _Capture) -> int:
    stdin, stdout = sys.stdin.fileno(), sys.stdout.fileno()
    sys.stdout.flush()
    master, slave = pty.openpty()

    def resize(*_: object) -> None:
        size = os.get_terminal_size(stdout)
        _set_window_size(master, size.lines, size.columns)

    resize()
    try:
        process = subprocess.Popen(
            argv, cwd=cwd, env=env, stdin=slave, stdout=slave, stderr=slave,
            start_new_session=True, preexec_fn=_claim_terminal,
        )  # fmt: skip
    except BaseException:
        os.close(master)
        raise
    finally:
        os.close(slave)

    saved = termios.tcgetattr(stdin)
    main_thread = threading.current_thread() is threading.main_thread()
    previous = signal.signal(signal.SIGWINCH, resize) if main_thread else None
    try:
        tty.setraw(stdin)  # keys, Ctrl+C included, go straight to the program
        watched = [master, stdin]
        while True:
            exited = process.poll() is not None
            ready, _, _ = select.select(watched, [], [], 0 if exited else 0.1)
            if exited and master not in ready:
                break
            if master in ready:
                try:
                    data = os.read(master, 65536)
                except OSError:
                    data = b""
                if not data:
                    break
                capture.feed(data)
                while data:
                    data = data[os.write(stdout, data) :]
            if stdin in ready:
                typed = os.read(stdin, 4096)
                if typed:
                    os.write(master, typed)
                else:
                    watched.remove(stdin)
    finally:
        termios.tcsetattr(stdin, termios.TCSAFLUSH, saved)
        if main_thread:
            signal.signal(signal.SIGWINCH, previous)
        os.close(master)
    return process.wait()
