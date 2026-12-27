"""These run real commands in the machine's real shell, on every OS in CI."""

import dataclasses
import os
import shutil
import sys
import time

import pytest

from omnishell import platforms
from omnishell.runner import Run, plain_text, run_foreground, run_quiet

WINDOWS = sys.platform == "win32"


def available():
    names = [n for n in platforms.SHELLS if shutil.which(n)]
    return names if not WINDOWS else [n for n in names if n in platforms.POWERSHELLS]


@pytest.fixture(params=available())
def shell(request, platform):
    return dataclasses.replace(platform, shell=request.param, shell_path=shutil.which(request.param))


def by_family(shell, posix, powershell):
    return powershell if shell.family == "powershell" else posix


def same_dir(a, b):
    return os.path.realpath(a).lower() == os.path.realpath(b).lower()


def test_output_and_success(shell, tmp_path):
    result = run_quiet("echo héllo", shell, str(tmp_path))
    assert result.ok
    assert plain_text(result.output).strip() == "héllo"


def test_exit_code(shell, tmp_path):
    assert run_quiet("exit 7", shell, str(tmp_path)).exit_code == 7


def test_native_exit_code(shell, tmp_path):
    call = by_family(shell, "", "& ")
    command = f"{call}'{sys.executable}' -c 'import sys; sys.exit(3)'"
    assert run_quiet(command, shell, str(tmp_path)).exit_code == 3


def test_failure_is_readable(shell, tmp_path):
    command = by_family(shell, "cat missing.txt", "Get-Content missing.txt")
    result = run_quiet(command, shell, str(tmp_path))
    assert result.exit_code == 1
    assert "missing.txt" in result.output
    assert "CLIXML" not in result.output


def test_syntax_error_is_readable(shell, tmp_path):
    result = run_quiet(by_family(shell, "echo (", "echo ("), shell, str(tmp_path))
    assert not result.ok and result.output.strip()
    assert "CLIXML" not in result.output


def test_quotes_and_lines_survive(shell, tmp_path):
    result = run_quiet("echo 'a \"b\" {c}'\necho \"d 'e'\"", shell, str(tmp_path))
    assert plain_text(result.output).split("\n")[:2] == ['a "b" {c}', "d 'e'"]


def test_unknown_command_fails(shell, tmp_path):
    result = run_quiet("no-such-command-xyz", shell, str(tmp_path))
    assert not result.ok
    assert "no-such-command-xyz" in result.output


def test_success_after_earlier_native_failure(shell, tmp_path):
    call = by_family(shell, "", "& ")
    command = f"{call}'{sys.executable}' -c 'import sys; sys.exit(3)'; echo done"
    assert run_quiet(command, shell, str(tmp_path)).ok


def test_cd_carries_over(shell, tmp_path):
    (tmp_path / "süb dir").mkdir()
    result = run_quiet("cd 'süb dir'", shell, str(tmp_path))
    assert same_dir(result.cwd, tmp_path / "süb dir")


def test_cd_carries_over_when_command_exits(shell, tmp_path):
    (tmp_path / "sub").mkdir()
    result = run_quiet("cd sub; exit 4", shell, str(tmp_path))
    assert result.exit_code == 4
    assert same_dir(result.cwd, tmp_path / "sub")


def test_timeout_stops_the_command(shell, tmp_path):
    started = time.time()
    result = run_quiet(by_family(shell, "sleep 60", "Start-Sleep 60"), shell, str(tmp_path), timeout=2)
    assert result.exit_code == 124
    assert time.time() - started < 15


def test_background_child_does_not_hang(shell, tmp_path):
    if WINDOWS:
        command = f"Start-Process -NoNewWindow '{sys.executable}' '-c \"import time; time.sleep(20)\"'"
    elif shell.family == "powershell":
        pytest.skip("covered by the POSIX shells here")
    else:
        command = "sleep 20 & echo started"
    started = time.time()
    run = Run(command, shell, str(tmp_path))
    assert run.wait(15)
    assert time.time() - started < 15


def test_typing_into_a_running_command(shell, tmp_path):
    command = by_family(shell, 'read -r name; echo "hi $name"', '$name = [Console]::In.ReadLine(); echo "hi $name"')
    run = Run(command, shell, str(tmp_path))
    run.write("sam\n")
    assert run.wait(20)
    assert "hi sam" in run.result.output


def test_stream_can_resume(shell, tmp_path):
    run = Run("echo one; echo two", shell, str(tmp_path))
    assert run.wait(20)
    full = "".join(text for _, text in run.stream())
    assert "one" in full and "two" in full
    assert "".join(text for _, text in run.stream(offset=2)) == full[2:]


def test_cancel(shell, tmp_path):
    run = Run(by_family(shell, "sleep 60", "Start-Sleep 60"), shell, str(tmp_path))
    time.sleep(0.5)
    run.cancel()
    assert run.wait(10)
    assert run.result.cancelled


def test_foreground_captures(shell, tmp_path, capfd):
    result = run_foreground("echo visible", shell, str(tmp_path))
    assert result.ok and "visible" in result.output
    assert "visible" in capfd.readouterr().out


def test_api_keys_are_not_passed_on(shell, tmp_path, monkeypatch, isolated_home):
    from omnishell.config import Config

    Config().save_key("groq", "gsk_secret")
    command = by_family(shell, "env", "Get-ChildItem env: | Out-String -Width 400")
    assert "gsk_secret" not in run_quiet(command, shell, str(tmp_path)).output


def test_plain_text():
    assert plain_text("\x1b[31mred\x1b[0m\r\n") == "red\n"
    assert plain_text("10%\r50%\r100%\n") == "100%\n"
    assert plain_text("ab\bc") == "ac"
    assert plain_text("\x1b]0;title\x07x") == "x"
