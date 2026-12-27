"""
Command safety: classify a command before it runs.

``assess`` splits a command line into the individual commands it would run and looks at
each one, instead of matching patterns against the raw text. That way
``cd /tmp; sudo rm -r -f "/"`` and ``bash -c 'rm -rf /'`` are recognised as well as
``rm -rf /``.

This is a guard against mistakes, by a model or a person. It is not a sandbox: a
determined author can always hide intent from a static check. Two rules follow:

* deny rules only ever *add* friction on top of the user reviewing the command;
* auto-running without review uses an allowlist (``Assessment.read_only``), so anything
  not understood is treated as unsafe.
"""

from __future__ import annotations

import enum
import logging
import re
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


class Risk(enum.IntEnum):
    SAFE = 0  # provably read-only
    NORMAL = 1  # changes something, nothing alarming
    CAUTION = 2  # elevated privileges, stops services, removes software
    DANGER = 3  # can destroy data; always needs explicit confirmation
    BLOCKED = 4  # never runs

    @property
    def label(self) -> str:
        return self.name.lower()


@dataclass
class Assessment:
    risk: Risk
    reasons: list[str] = field(default_factory=list)
    read_only: bool = False
    elevated: bool = False

    def to_dict(self) -> dict:
        return {
            "risk": self.risk.label,
            "reasons": self.reasons,
            "read_only": self.read_only,
            "elevated": self.elevated,
        }


# --------------------------------------------------------------------------------------
# Splitting
# --------------------------------------------------------------------------------------


@dataclass
class _Parsed:
    commands: list[list[str]] = field(default_factory=list)
    connectors: list[str] = field(default_factory=list)
    """Operator that follows each command."""
    redirects: list[str] = field(default_factory=list)
    """Targets of output redirections."""
    substitutions: list[str] = field(default_factory=list)
    complete: bool = True
    """False when quoting is unbalanced."""


def _parse(text: str, family: str) -> _Parsed:
    """Quote-aware split into commands. Works for POSIX shells and PowerShell."""
    escape = "`" if family == "powershell" else "\\"
    result = _Parsed()
    words: list[str] = []
    word: list[str] = []
    in_word = False
    redirect_next = False
    quote = ""
    i, n = 0, len(text)

    def end_word() -> None:
        nonlocal in_word, redirect_next
        if in_word:
            value = "".join(word)
            if redirect_next:
                result.redirects.append(value)
                redirect_next = False
            else:
                words.append(value)
        word.clear()
        in_word = False

    def end_command(connector: str) -> None:
        nonlocal words, redirect_next
        end_word()
        redirect_next = False
        if words:
            result.commands.append(words)
            result.connectors.append(connector)
            words = []

    while i < n:
        ch = text[i]
        if quote:
            if ch == quote:
                quote = ""
            elif ch == escape and quote == '"' and i + 1 < n:
                i += 1
                word.append(text[i])
            elif quote == '"' and ch == "$" and text[i : i + 2] == "$(":
                body, i = _balanced(text, i + 1)
                result.substitutions.append(body)
                word.append("$()")
                continue
            elif quote == '"' and ch == "`" and family == "posix":
                end = text.find("`", i + 1)
                end = n if end < 0 else end
                result.substitutions.append(text[i + 1 : end])
                word.append("$()")
                i = end
            else:
                word.append(ch)
        elif ch in "'\"":
            quote, in_word = ch, True
        elif ch == escape and i + 1 < n:
            i += 1
            if text[i] != "\n":  # backslash-newline is a line continuation
                word.append(text[i])
                in_word = True
        elif ch == "`" and family == "posix":
            end = text.find("`", i + 1)
            end = n if end < 0 else end
            result.substitutions.append(text[i + 1 : end])
            word.append("$()")
            in_word = True
            i = end
        elif text[i : i + 2] in ("$(", "<(", ">(", "@("):
            body, i = _balanced(text, i + 1)
            result.substitutions.append(body)
            word.append("$()")
            in_word = True
            continue
        elif ch == "(" and family == "powershell":  # `iex (irm ...)`: evaluated first
            body, i = _balanced(text, i)
            result.substitutions.append(body)
            word.append("$()")
            in_word = True
            continue
        elif ch == "#" and not in_word:
            end = text.find("\n", i)
            i = n if end < 0 else end
            continue
        elif ch == ">" or (ch == "&" and text[i + 1 : i + 2] == ">"):
            # `2>` and `*>`: the file descriptor is part of the operator, not an argument.
            if in_word and re.fullmatch(r"[\d*]", "".join(word)):
                word.clear()
                in_word = False
            end_word()
            i += 1 if ch == ">" else 2
            while i < n and text[i] in ">|":
                i += 1
            duplicate = re.match(r"&\s*[\d-]", text[i:])
            if duplicate:
                i += duplicate.end()
            else:
                redirect_next = True
            continue
        elif ch == "<":
            end_word()
        elif ch == "\n" or ch == ";":
            end_command(";")
        elif ch in "|&":
            double = text[i + 1 : i + 2] == ch
            # PowerShell's call operator: `& "C:\tool.exe"`.
            if not (ch == "&" and not double and family == "powershell" and not words):
                end_command(ch * 2 if double else ch)
            i += 1 if double else 0
        elif ch in "(){}" and (family == "powershell" or not in_word or ch in "()"):
            # `{}` on its own is find/xargs' placeholder, not a group.
            if text[i : i + 2] == "{}":
                word.append("{}")
                in_word = True
                i += 1
            else:
                end_command(";")
        elif ch.isspace():
            end_word()
        else:
            word.append(ch)
            in_word = True
        i += 1

    result.complete = not quote
    end_command("")
    return result


def _balanced(text: str, start: int) -> tuple[str, int]:
    """Body of the parenthesised group opening at ``start``, and the index after it."""
    depth, i, quote = 0, start, ""
    while i < len(text):
        ch = text[i]
        if quote:
            quote = "" if ch == quote else quote
        elif ch in "'\"":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return text[start + 1 : i], i + 1
        i += 1
    return text[start + 1 :], len(text)


# --------------------------------------------------------------------------------------
# Deny / warn rules
# --------------------------------------------------------------------------------------

# Prefix commands, with the options of theirs that consume the next word.
WRAPPERS: dict[str, set[str]] = {
    "sudo": {"-u", "-g", "-h", "-p", "-C", "-T", "-U", "-R", "-D"},
    "doas": {"-u", "-C"},
    "pkexec": {"--user"},
    "gsudo": {"-u"},
    "env": {"-u", "-C", "-S"},
    "nice": {"-n"},
    "ionice": {"-c", "-n"},
    "nohup": set(),
    "time": set(),
    "timeout": {"-s", "-k"},
    "stdbuf": {"-i", "-o", "-e"},
    "setsid": set(),
    "command": set(),
    "builtin": set(),
    "exec": set(),
    "then": set(),
    "do": set(),
    "else": set(),
    "if": set(),
    "while": set(),
    "!": set(),
    "busybox": set(),
    "xargs": {"-n", "-P", "-I", "-L", "-d", "-a", "-s", "-E"},
}
ELEVATORS = {"sudo", "doas", "pkexec", "gsudo", "su", "runas"}
SHELL_NAMES = {"sh", "bash", "zsh", "dash", "ksh", "fish", "ash"}
INTERPRETERS = SHELL_NAMES | {
    "python", "python3", "perl", "ruby", "node", "iex", "invoke-expression", "pwsh", "powershell",
}  # fmt: skip
DOWNLOADERS = {"curl", "wget", "iwr", "irm", "invoke-webrequest", "invoke-restmethod"}

SYSTEM_DIRS = (
    "/bin|/boot|/dev|/etc|/lib|/lib32|/lib64|/opt|/proc|/root|/run|/sbin|/srv|/sys|/usr|/var"
    "|/home|/Users|/System|/Library|/Applications|/mnt|/media|/usr/bin|/usr/lib|/usr/local|/var/lib"
).lower()
_CRITICAL_POSIX = re.compile(rf"(/+|{SYSTEM_DIRS}|~|\$home|\$\{{home\}}|/home/[^/]+|/users/[^/]+)")
_CRITICAL_WINDOWS = re.compile(
    r"([a-z]:|[a-z]:/(windows|users|program files|program files \(x86\)|programdata)"
    r"|[a-z]:/windows/system32|[a-z]:/users/[^/]+|~|\$home|\$env:userprofile|\$env:systemroot"
    r"|\$env:windir|\$env:systemdrive|%userprofile%|%systemroot%|%systemdrive%|\$env:programfiles)"
)
RECURSIVE_DELETERS = {"rm", "del", "erase", "rd", "rmdir", "ri", "remove-item"}
REMOVES_SOFTWARE = {
    "apt": {"remove", "purge", "autoremove", "full-purge"},
    "apt-get": {"remove", "purge", "autoremove"},
    "dnf": {"remove", "erase", "autoremove"},
    "yum": {"remove", "erase", "autoremove"},
    "zypper": {"remove", "rm"},
    "apk": {"del"},
    "snap": {"remove"},
    "flatpak": {"uninstall", "remove"},
    "brew": {"uninstall", "remove", "zap"},
    "winget": {"uninstall", "remove", "rm"},
    "choco": {"uninstall"},
    "scoop": {"uninstall"},
}
FORK_BOMB = re.compile(r"([\w:.]+)\s*\(\)\s*\{[^}]*\1\s*\|\s*\1\s*&[^}]*\}\s*;")


def _is_critical_path(raw: str) -> bool:
    """Is this the filesystem root, a system directory or an entire home folder?"""
    path = raw.strip().replace("\\", "/").lower()
    path = re.sub(r"/+", "/", path)
    path = re.sub(r"/\.(?=/|$)", "", path) or "/"  # `/.` is `/`
    while True:  # resolve `/tmp/../`, which is `/`
        collapsed = re.sub(r"/(?!\.\.)[^/]+/\.\.(?=/|$)", "", path) or "/"
        if collapsed == path:
            break
        path = collapsed
    path = re.sub(r"/(\*|\*\.\*|\.\*|\{\*,\.\*\})$", "", path) or "/"
    if len(path) > 1:
        path = path.rstrip("/")
    return bool(_CRITICAL_POSIX.fullmatch(path) or _CRITICAL_WINDOWS.fullmatch(path))


def _program(word: str) -> str:
    name = re.split(r"[\\/]", word)[-1].lower()
    return re.sub(r"\.(exe|cmd|bat|ps1|com)$", "", name)


def _unwrap(words: list[str]) -> tuple[list[str], bool]:
    """Strip `sudo -u x`, `env A=b`, `timeout 5`, ... and report elevation."""
    elevated = False
    i = 0
    while i < len(words):
        if re.match(r"^[A-Za-z_]\w*=", words[i]):
            i += 1
            continue
        # PowerShell assignment, `$x = command` or `$x=command`: the command still runs.
        if re.fullmatch(r"\$[\w:]+", words[i]) and words[i + 1 : i + 2] in (["="], ["+="]):
            i += 2
            continue
        if re.match(r"^\$[\w:]+=.", words[i]):
            words = [*words[:i], words[i].split("=", 1)[1], *words[i + 1 :]]
            continue
        name = _program(words[i])
        if name in ELEVATORS:
            elevated = True
        if name not in WRAPPERS:
            break
        takes_value = WRAPPERS[name]
        i += 1
        while i < len(words) and words[i].startswith("-"):
            option = words[i]
            i += 1
            if option == "--":
                break
            if option in takes_value:
                i += 1
        if name == "timeout" and i < len(words):
            i += 1  # the duration
    return words[i:], elevated


class _Collector:
    def __init__(self, folder: str = "") -> None:
        self.folder = folder
        """Where the command runs, updated by `cd`, so relative paths can be judged."""
        self.risk = Risk.NORMAL
        self.reasons: list[str] = []
        self.elevated = False

    def add(self, risk: Risk, reason: str) -> None:
        self.risk = max(self.risk, risk)
        if reason not in self.reasons:
            self.reasons.append(reason)

    def resolve(self, path: str) -> str:
        if not self.folder or re.match(r"^([/\\~$%]|[A-Za-z]:)", path):
            return path
        return f"{self.folder}/{path}"


def _short_flags(args: list[str]) -> str:
    return "".join(a[1:] for a in args if re.match(r"^-[A-Za-z]+$", a))


def _check_delete(name: str, args: list[str], out: _Collector) -> None:
    flags = [a.lower() for a in args if a.startswith("-") or re.fullmatch(r"/[a-zA-Z]", a)]
    targets = [a for part in args if part not in flags for a in part.split(",")]
    targets = [t for t in targets if t and t.lower() not in flags]
    windows_style = name in ("del", "erase", "rd", "ri", "remove-item") or any(
        f.startswith("-rec") or f.startswith("-fo") for f in flags
    )
    if windows_style:
        recursive = any(re.fullmatch(r"-r(e(c(u(r(se?)?)?)?)?)?|/s", f) for f in flags)
    else:
        recursive = "r" in _short_flags(args).lower() or "--recursive" in flags or "/s" in flags
    if "--no-preserve-root" in flags:
        out.add(Risk.BLOCKED, "Tries to delete the root filesystem")
    if recursive or any("*" in t for t in targets):
        for target in targets:
            if _is_critical_path(out.resolve(target)):
                out.add(Risk.BLOCKED, f"Would delete a critical location: {target}")
                return
    if recursive:
        out.add(Risk.DANGER, "Deletes folders and everything inside them")
    elif any("*" in t for t in targets):
        out.add(Risk.DANGER, "Deletes every file that matches a wildcard")
    elif name not in ("rmdir",):
        out.add(Risk.CAUTION, "Deletes files permanently")


def _check_command(words: list[str], family: str, out: _Collector, depth: int) -> str:
    """Apply the rules to one command. Returns the program name."""
    words, elevated = _unwrap(words)
    if elevated:
        out.elevated = True
        out.add(Risk.CAUTION, "Runs with administrator privileges")
    if not words:
        return ""
    name, args = _program(words[0]), words[1:]
    lowered = [a.lower() for a in args]
    sub = next((a for a in lowered if not a.startswith("-")), "")

    if name in ("su", "runas"):
        out.elevated = True
        out.add(Risk.CAUTION, "Switches to another user account")
    if name in ("start-process", "saps") and "runas" in lowered:
        out.elevated = True
        out.add(Risk.CAUTION, "Runs with administrator privileges")

    # Programs that run another command given as text.
    if depth < 4:
        nested = ""
        if name in SHELL_NAMES | {"su"}:
            for i, arg in enumerate(args):
                if re.fullmatch(r"-[a-z]*c", arg) and i + 1 < len(args):
                    nested = args[i + 1]
                    _scan(nested, "posix", out, depth + 1)
        elif name in ("eval", "watch"):
            _scan(" ".join(args), family, out, depth + 1)
        elif name in ("iex", "invoke-expression"):
            out.add(Risk.DANGER, "Runs text as code")
            _scan(" ".join(args), "powershell", out, depth + 1)
        elif name in ("powershell", "pwsh"):
            if any(re.fullmatch(r"[-/]e(c|nc\w*)?", a) for a in lowered):
                out.add(Risk.BLOCKED, "Runs an encoded command that cannot be reviewed")
            for i, arg in enumerate(lowered):
                if re.fullmatch(r"[-/]c(o\w*)?", arg):
                    _scan(" ".join(args[i + 1 :]), "powershell", out, depth + 1)
                    break
        elif name == "cmd":
            for i, arg in enumerate(lowered):
                if arg in ("/c", "/k"):
                    _scan(" ".join(args[i + 1 :]), "powershell", out, depth + 1)
                    break
        elif name == "wsl":
            rest = args[1:] if args[:1] in (["-e"], ["--"], ["--exec"]) else args
            _scan(" ".join(rest), "posix", out, depth + 1)
        elif name == "find":
            for i, arg in enumerate(args):
                if arg in ("-exec", "-execdir", "-ok", "-okdir"):
                    _check_command(args[i + 1 :], family, out, depth + 1)

    if name in ("cd", "chdir", "pushd", "set-location", "sl"):
        target = next((a for a in args if not a.startswith("-")), "~")
        out.folder = out.resolve(target)
    elif re.fullmatch(r"python[\d.]*|perl|ruby|node|php|awk|gawk", name):
        code = " ".join(args)
        if name.endswith("awk") or any(re.fullmatch(r"-[a-zA-Z]*[cer]|--eval", a) for a in args):
            if re.search(r"rmtree|unlink|rmdir|\bremove|rmSync|system\s*\(|exec\w*\s*\(|spawn|subprocess|popen", code):
                out.add(Risk.DANGER, "Runs a script that deletes files or starts other programs")
            elif not name.endswith("awk"):
                out.add(Risk.CAUTION, "Runs a script that OmniShell cannot check")
    elif name in ("tee", "tee-object", "set-content", "add-content", "out-file", "sc", "ac"):
        for arg in args:
            _check_redirect(arg, out)

    if name in RECURSIVE_DELETERS:
        _check_delete(name, args, out)
    elif name == "find" and "-delete" in args:
        roots = []
        for arg in args:
            if arg.startswith(("-", "(", "!")):
                break
            roots.append(arg)
        narrowed = any(a in ("-name", "-iname", "-path", "-mtime", "-regex", "-size") for a in args)
        if any(_is_critical_path(out.resolve(r)) for r in roots or ["."]) and not narrowed:
            out.add(Risk.BLOCKED, "Would delete a critical location")
        out.add(Risk.DANGER, "Deletes every file that find matches")
    elif name in ("shred", "srm"):
        out.add(Risk.DANGER, "Overwrites files so they cannot be recovered")
    elif (
        name.startswith("mkfs")
        or name in ("mke2fs", "mkswap", "format-volume", "wipefs")
        or (name == "format" and re.match(r"^[a-z]:", sub))
    ):
        out.add(Risk.BLOCKED, "Formats a disk")
    elif name in ("clear-disk", "initialize-disk", "remove-partition"):
        out.add(Risk.BLOCKED, "Erases a disk or partition")
    elif name in ("diskpart", "fdisk", "gdisk", "parted", "sfdisk", "sgdisk"):
        if not any(a in ("-l", "--list", "print") for a in lowered):
            out.add(Risk.DANGER, "Changes disk partitions")
    elif name == "diskutil" and sub.startswith(("erase", "partition", "zero", "secure")):
        out.add(Risk.BLOCKED, "Erases a disk")
    elif name == "dd":
        target = next((a[3:] for a in lowered if a.startswith("of=")), "")
        if target.startswith("/dev/") and target not in ("/dev/null", "/dev/stdout"):
            out.add(Risk.BLOCKED, "Writes directly to a disk device")
        elif target:
            out.add(Risk.CAUTION, "Overwrites the output file")
    elif name in ("chmod", "chown", "chgrp", "icacls", "takeown"):
        recursive = "R" in _short_flags(args) or bool({"--recursive", "/r", "/t"} & set(lowered))
        paths = [a for a in args if not a.startswith("-")]
        if any(_is_critical_path(a) for a in paths) and (recursive or "777" in args):
            out.add(Risk.BLOCKED, "Changes permissions across a critical location")
        elif recursive:
            out.add(Risk.DANGER, "Changes permissions on a whole folder tree")
    elif name in ("mv", "move", "move-item", "mi"):
        operands = [a for a in args if not a.startswith("-")]
        if any(_is_critical_path(a) for a in operands[:-1] or operands):
            out.add(Risk.BLOCKED, "Moves a critical location")
        elif operands[-1:] == ["/dev/null"]:
            out.add(Risk.DANGER, "Moving to /dev/null destroys the files")
    elif name in ("vssadmin", "wbadmin") and "delete" in lowered:
        out.add(Risk.BLOCKED, "Deletes backups or restore points")
    elif name == "bcdedit" and args:
        out.add(Risk.DANGER, "Changes how the computer starts up")
    elif name == "cipher" and any(a.startswith("/w") for a in lowered):
        out.add(Risk.DANGER, "Overwrites free disk space")
    elif name == "reg" and sub in ("delete", "import"):
        out.add(Risk.DANGER, "Changes the Windows registry")
    elif name == "reg" and sub == "add":
        out.add(Risk.CAUTION, "Changes the Windows registry")
    elif name in ("set-executionpolicy", "set-mppreference", "add-mppreference"):
        out.add(Risk.DANGER, "Weakens Windows security settings")
    elif name in ("shutdown", "reboot", "poweroff", "halt", "restart-computer", "stop-computer"):
        out.add(Risk.CAUTION, "Restarts or shuts down the computer")
    elif (
        name in ("systemctl", "service", "sc", "net")
        and any(a in ("stop", "disable", "mask", "restart", "delete") for a in lowered)
    ) or name in ("stop-service", "restart-service", "set-service", "remove-service"):
        out.add(Risk.CAUTION, "Stops or changes a system service")
    elif name in ("kill", "killall", "pkill", "taskkill", "stop-process", "spps"):
        out.add(Risk.CAUTION, "Ends running programs; unsaved work is lost")
    elif name in ("crontab",) and "r" in _short_flags(args):
        out.add(Risk.DANGER, "Deletes all your scheduled jobs")
    elif name in ("iptables", "nft", "ufw", "netsh") and args:
        out.add(Risk.CAUTION, "Changes firewall or network settings")
    elif (name in REMOVES_SOFTWARE and sub in REMOVES_SOFTWARE[name]) or (
        name in ("pacman", "yay", "paru") and any(a.startswith("-R") for a in args)
    ):
        out.add(Risk.CAUTION, "Removes installed software")
    elif name == "git":
        if "push" in lowered and any(a in ("--force", "-f", "--mirror") for a in lowered):
            out.add(Risk.DANGER, "Overwrites history on the remote repository")
        elif "reset" in lowered and "--hard" in lowered:
            out.add(Risk.DANGER, "Discards uncommitted changes")
        elif "clean" in lowered and "f" in _short_flags(args):
            out.add(Risk.DANGER, "Deletes untracked files")
        elif sub in ("checkout", "restore") and "." in args:
            out.add(Risk.DANGER, "Discards uncommitted changes")
    elif name in ("docker", "podman"):
        if "prune" in lowered or ("volume" in lowered and "rm" in lowered):
            out.add(Risk.DANGER, "Deletes containers, images or volumes")
        elif sub in ("rm", "rmi", "kill", "stop"):
            out.add(Risk.CAUTION, "Stops or removes containers or images")
    elif name in ("truncate", "clear-content"):
        out.add(Risk.DANGER, "Empties a file")
    if name in ("psql", "mysql", "sqlite3", "mariadb", "sqlcmd") and re.search(
        r"\b(drop\s+(table|database|schema)|truncate\s+|delete\s+from)", " ".join(lowered)
    ):
        out.add(Risk.DANGER, "Deletes data from a database")
    return name


def _check_redirect(target: str, out: _Collector) -> None:
    path = target.lower().replace("\\", "/")
    if re.match(r"^(/dev/(sd|hd|vd|xvd|nvme|mmcblk|disk|rdisk)|//\./physicaldrive)", path):
        out.add(Risk.BLOCKED, "Writes directly to a disk device")
    elif re.match(r"^/etc/(passwd|shadow|sudoers|fstab|group)$", path):
        out.add(Risk.BLOCKED, f"Overwrites a critical system file: {target}")
    elif path.startswith(("/etc/", "/boot/", "c:/windows/")):
        out.add(Risk.DANGER, f"Writes to a system file: {target}")


def _scan(text: str, family: str, out: _Collector, depth: int = 0) -> _Parsed:
    parsed = _parse(text, family)
    names = [_check_command(list(words), family, out, depth) for words in parsed.commands]

    for i, name in enumerate(names):
        if name in DOWNLOADERS:
            j = i
            while j < len(names) - 1 and parsed.connectors[j] == "|":
                j += 1
                if names[j] in INTERPRETERS:
                    out.add(Risk.BLOCKED, "Downloads a script and runs it without review")
    for target in parsed.redirects:
        _check_redirect(target, out)
    if depth < 4:
        executes = {"iex", "invoke-expression", "eval"} | SHELL_NAMES
        for body in parsed.substitutions:
            inner = _parse(body, family)
            fetches = any(_program(_unwrap(w)[0][0]) in DOWNLOADERS for w in inner.commands if _unwrap(w)[0])
            if fetches and executes & set(names):
                out.add(Risk.BLOCKED, "Downloads a script and runs it without review")
            _scan(body, family, out, depth + 1)
    return parsed


# --------------------------------------------------------------------------------------
# Read-only allowlist
# --------------------------------------------------------------------------------------

_ANY = None  # any arguments are fine

READ_ONLY_POSIX: dict[str, set[str] | None] = {
    **dict.fromkeys(
        (
            "ls", "pwd", "whoami", "id", "groups", "uname", "uptime", "df", "du", "free", "lsblk",
            "lscpu", "lsusb", "lspci", "lsmod", "lsof", "ps", "pgrep", "cat", "head", "tail", "wc",
            "grep", "egrep", "fgrep", "rg", "cut", "tr", "uniq", "nl", "column", "stat", "file",
            "which", "whereis", "type", "readlink", "realpath", "basename", "dirname", "tree",
            "echo", "printf", "ss", "netstat", "arch", "nproc", "vmstat", "iostat", "sw_vers",
            "getconf", "locale", "last", "who", "w", "groups", "findmnt", "jq", "diff", "cmp",
            "md5sum", "sha256sum", "true", "cal", "sensors", "acpi", "inxi", "cd",
        ),
        _ANY,
    ),
    "git": {"status", "log", "diff", "show", "blame", "shortlog", "describe", "rev-parse", "ls-files"},
    "docker": {"ps", "images", "version", "info", "stats", "logs", "port", "top"},
    "podman": {"ps", "images", "version", "info", "logs", "port", "top"},
    "systemctl": {
        "status", "is-active", "is-enabled", "is-failed", "list-units", "list-unit-files",
        "list-timers", "--failed",
    },
    "journalctl": _ANY,
    "apt": {"list", "show", "search", "policy"},
    "apt-cache": {"show", "search", "policy", "depends", "rdepends"},
    "dnf": {"list", "info", "search", "repolist"},
    "brew": {"list", "info", "search", "outdated", "--version"},
    "flatpak": {"list", "info"},
    "snap": {"list", "info"},
    "pip": {"list", "show", "--version"},
    "npm": {"ls", "list", "--version", "-v"},
    "kubectl": {"get", "describe", "version"},
    "nmcli": {"device", "general"},
}  # fmt: skip
READ_ONLY_POSIX["pip3"] = READ_ONLY_POSIX["pip"]

READ_ONLY_POWERSHELL: dict[str, set[str] | None] = {
    **dict.fromkeys(
        (
            "get-childitem", "gci", "ls", "dir", "get-content", "gc", "cat", "type", "get-item", "gi",
            "get-itemproperty", "get-itempropertyvalue", "get-location", "gl", "pwd", "get-process",
            "gps", "ps", "get-service", "gsv", "get-volume", "get-disk", "get-physicaldisk",
            "get-partition", "get-psdrive", "get-computerinfo", "get-ciminstance", "gcim",
            "get-date", "get-host", "get-command", "gcm", "get-help", "get-alias", "get-module",
            "get-package", "get-netadapter", "get-netipaddress", "get-netipconfiguration",
            "get-nettcpconnection", "get-netroute", "get-dnsclientserveraddress", "get-hotfix",
            "get-winevent", "get-eventlog", "get-scheduledtask", "get-localuser", "get-localgroup",
            "get-acl", "get-filehash", "get-uptime", "get-timezone", "get-culture", "get-printer",
            "get-pnpdevice", "get-windowsupdatelog", "test-path", "resolve-path", "split-path",
            "measure-object", "measure", "select-object", "select", "sort-object", "sort",
            "group-object", "group", "where-object", "where", "?", "select-string", "sls",
            "format-table", "ft", "format-list", "fl", "format-wide", "fw", "out-string",
            "convertto-json", "convertto-csv", "compare-object", "write-output", "echo",
            "set-location", "cd", "systeminfo", "whoami", "hostname", "tasklist", "ver",
            "findstr", "netstat",
        ),
        _ANY,
    ),
    "git": READ_ONLY_POSIX["git"],
    "docker": READ_ONLY_POSIX["docker"],
    "pip": READ_ONLY_POSIX["pip"],
    "npm": READ_ONLY_POSIX["npm"],
    "winget": {"list", "search", "show"},
    "choco": {"list", "search", "info"},
    "scoop": {"list", "search", "info", "status"},
    "ipconfig": {"/all", ""},
}  # fmt: skip

# Reading these is harmless in itself, but the output of an automatic check is sent to
# the AI provider, so secrets must never be collected without the user asking.
SENSITIVE = re.compile(
    r"\.ssh|\.aws|\.gnupg|\.kube|\.docker/config|\.netrc|\.npmrc|\.pypirc|git-credentials|\.env\b"
    r"|id_(rsa|ed25519|ecdsa|dsa)|\.pem\b|\.key\b|\.pfx\b|\.p12\b|\.kdbx|shadow|credential|secret"
    r"|passw|token|keychain|cookies|login data|wallet|_history|consolehost|/environ|env:|cert:",
    re.IGNORECASE,
)
# A PowerShell filter block such as `{ $_.CPU -gt 10 -and $_.Name -like "a*" }`.
_FILTER_ATOM = r"""(\$_(\.\w+)*|\$(true|false|null)|-\w+|'[^'\n]*'|"[^"$`\n]*"|\d+(\.\d+)?([kmgt]b)?)"""
_FILTER_BLOCK = re.compile(rf"\{{\s*{_FILTER_ATOM}(\s+{_FILTER_ATOM})*\s*\}}", re.IGNORECASE)


def _is_read_only(command: str, family: str) -> bool:
    if len(command) > 1000 or SENSITIVE.search(command):
        return False
    text = command
    if family == "powershell":
        text = _FILTER_BLOCK.sub("FILTER", text)
        if re.search(r"[(){}@\[\]]|::", text):
            return False
    parsed = _parse(text, family)
    if not parsed.complete or not parsed.commands or parsed.substitutions:
        return False
    if any(r.lower() not in ("/dev/null", "$null", "nul") for r in parsed.redirects):
        return False
    if "&" in parsed.connectors:
        return False
    allowed = READ_ONLY_POWERSHELL if family == "powershell" else READ_ONLY_POSIX
    return all(_command_is_read_only(words, allowed) for words in parsed.commands)


def _command_is_read_only(words: list[str], allowed: dict[str, set[str] | None]) -> bool:
    # A path such as ./ls may be anything; only bare names are trusted.
    if re.search(r"[\\/=]", words[0]):
        return False
    name, args = words[0].lower(), words[1:]
    lowered = [a.lower() for a in args]
    if any(a.startswith(("//", "\\\\")) for a in args):
        return False  # network paths can leak Windows credentials
    if any(a.startswith(("--output", "--out-file", "--pre", "--ext-diff", "--compress")) for a in lowered):
        return False
    if name == "find":
        actions = {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprint0", "-fprintf", "-fls"}
        return allowed is READ_ONLY_POSIX and not actions & set(lowered)
    if name == "sort" and allowed is READ_ONLY_POSIX:
        return not any(a.startswith("-") and "o" in a for a in args) and "-T" not in args
    if name == "ip" and allowed is READ_ONLY_POSIX:
        operands = [a for a in lowered if not a.startswith("-")]
        return bool(operands) and all(
            a in ("a", "addr", "address", "r", "route", "l", "link", "n", "neigh", "show", "list") for a in operands
        )
    if name in ("hostname", "date") and allowed is READ_ONLY_POSIX:
        return all(a.startswith("+") for a in args)
    if name in ("pacman", "yay", "paru"):
        return bool(args) and bool(re.fullmatch(r"-(Q[a-z]*|Ss|Si)", args[0]))
    if name in ("python", "python3", "node", "gcc", "go", "cargo", "java", "rustc", "code"):
        return lowered in (["--version"], ["-v"], ["-version"], ["version"])
    if name not in allowed:
        return False
    if name == "tail" and any(re.match(r"^(-[a-zA-Z]*[fF]|--follow|--retry)", a) for a in args):
        return False  # never finishes
    if name == "journalctl" and re.search(r"(^|\s)(-f\b|--follow|--vacuum|--rotate|--flush|--sync)", " ".join(args)):
        return False
    if name in ("docker", "podman") and (
        "-f" in lowered or "--follow" in lowered or (lowered[:1] == ["stats"] and "--no-stream" not in lowered)
    ):
        return False
    if name in ("get-content", "gc") and any(a.startswith("-w") for a in lowered):
        return False
    if name == "uniq" and len([a for a in args if not a.startswith("-")]) > 1:
        return False  # the second operand is an output file
    if (name == "tree" and "-o" in args) or (name == "file" and "-C" in args):
        return False
    subcommands = allowed[name]
    if subcommands is None:
        return True
    # The subcommand must come first, so `git -c alias.x=!cmd x` is not accepted.
    return (lowered[0] if lowered else "") in subcommands


# --------------------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------------------


def assess(command: str, family: str = "posix", folder: str = "") -> Assessment:
    """Classify ``command`` for a shell family, "posix" or "powershell".

    ``folder`` is where it would run: `rm -rf *` is one thing in a project and another in /.
    """
    out = _Collector(folder)
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069]", command):
        # What the user reviews on screen must be what runs.
        out.add(Risk.BLOCKED, "Contains hidden control characters")
    if FORK_BOMB.search(command):
        out.add(Risk.BLOCKED, "Fork bomb: would freeze the computer")
    _scan(command, family, out)
    if out.risk == Risk.BLOCKED:
        logger.warning("Blocked a command: %s", "; ".join(out.reasons))
    read_only = out.risk == Risk.NORMAL and _is_read_only(command, family)
    return Assessment(
        risk=Risk.SAFE if read_only else out.risk,
        reasons=out.reasons,
        read_only=read_only,
        elevated=out.elevated,
    )


def decide(mode: str, assessment: Assessment) -> str:
    """What to do with a command: "run", "confirm", "confirm_danger" or "block"."""
    if assessment.risk == Risk.BLOCKED:
        return "block"
    if assessment.risk == Risk.DANGER:
        return "confirm_danger"  # in every mode, god mode included
    return "run" if mode == "god" else "confirm"
