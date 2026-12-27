"""
What machine are we on? Operating system, shell, package manager, installed tools.

Everything that differs between Windows, Linux and macOS is described by the
``Platform`` object, so the rest of the code never checks ``sys.platform`` itself.
"""

from __future__ import annotations

import logging
import os
import platform as _platform
import shutil
import sys
from dataclasses import dataclass

logger = logging.getLogger(__name__)

POSIX_SHELLS = ("bash", "zsh", "sh")
POWERSHELLS = ("pwsh", "powershell")
SHELLS = (*POSIX_SHELLS, *POWERSHELLS)

DISTRO_PACKAGE_MANAGERS = {
    "arch": "pacman",
    "cachyos": "pacman",
    "manjaro": "pacman",
    "endeavouros": "pacman",
    "ubuntu": "apt",
    "debian": "apt",
    "linuxmint": "apt",
    "pop": "apt",
    "kali": "apt",
    "raspbian": "apt",
    "fedora": "dnf",
    "rhel": "dnf",
    "centos": "dnf",
    "rocky": "dnf",
    "almalinux": "dnf",
    "opensuse": "zypper",
    "suse": "zypper",
    "alpine": "apk",
    "void": "xbps-install",
    "gentoo": "emerge",
    "nixos": "nix-env",
}
# Checked in order when the distribution is not in the table above.
LINUX_FALLBACKS = (
    "apt",
    "dnf",
    "yum",
    "pacman",
    "zypper",
    "apk",
    "xbps-install",
    "emerge",
    "nix-env",
)
TOOLS = (
    "git", "docker", "podman", "kubectl", "python3", "python", "uv", "pip", "node", "npm", "pnpm",
    "cargo", "go", "java", "gcc", "ffmpeg", "jq", "rg", "fd", "curl", "systemctl", "wsl", "code",
)  # fmt: skip


@dataclass(frozen=True)
class Platform:
    system: str
    """"windows", "linux" or "macos"."""
    name: str
    """Human-readable, e.g. "Ubuntu 24.04 LTS" or "Windows 11 Pro"."""
    shell: str
    """Shell name commands are written for, one of ``SHELLS``."""
    shell_path: str
    package_manager: str
    package_managers: tuple[str, ...] = ()
    tools: tuple[str, ...] = ()
    is_admin: bool = False

    @property
    def family(self) -> str:
        """Command syntax: "powershell" or "posix"."""
        return "powershell" if self.shell in POWERSHELLS else "posix"

    @property
    def shell_label(self) -> str:
        return {"pwsh": "PowerShell 7", "powershell": "Windows PowerShell 5.1"}.get(self.shell, self.shell)


def _is_admin() -> bool:
    if sys.platform == "win32":
        try:
            import ctypes

            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    return os.geteuid() == 0


def _find_shell(system: str, preference: str) -> tuple[str, str]:
    candidates = POWERSHELLS if system == "windows" else POSIX_SHELLS
    if preference != "auto":
        path = shutil.which(preference)
        if path:
            return preference, path
        logger.warning("Configured shell %r not found; choosing one automatically", preference)
    for name in candidates:
        path = shutil.which(name)
        if path:
            return name, path
    if system == "windows":
        root = os.environ.get("SYSTEMROOT", r"C:\Windows")
        return "powershell", rf"{root}\System32\WindowsPowerShell\v1.0\powershell.exe"
    return "sh", "/bin/sh"


def _linux() -> tuple[str, str]:
    try:
        import distro

        name = distro.name(pretty=True) or "Linux"
        ids = [distro.id(), *distro.like().split()]
    except Exception as exc:
        logger.warning("Could not detect the distribution: %s", exc)
        name, ids = "Linux", []
    if "microsoft" in _platform.release().lower():
        name += " (WSL)"
    for distro_id in ids:
        key = "opensuse" if distro_id.startswith("opensuse") else distro_id
        manager = DISTRO_PACKAGE_MANAGERS.get(key)
        if manager and shutil.which(manager):
            return name, manager
    return name, next((m for m in LINUX_FALLBACKS if shutil.which(m)), "")


def _windows_name() -> str:
    try:
        edition = _platform.win32_edition() or ""  # type: ignore[attr-defined]
        build = sys.getwindowsversion().build  # type: ignore[attr-defined]
    except Exception:
        return "Windows"
    # Windows 11 still reports itself as version 10; the build number tells them apart.
    release = _platform.release()
    if release == "10" and build >= 22000:
        release = "11"
    edition = {"Core": "Home", "Professional": "Pro"}.get(edition, edition)
    return f"Windows {release} {edition}".strip() if "Server" not in release else f"Windows {release}"


def _installed(tool: str) -> bool:
    path = shutil.which(tool)
    # Windows ships fake `python` commands that only open the Microsoft Store.
    return bool(path) and not (tool.startswith("python") and "WindowsApps" in str(path))


def detect(shell_preference: str = "auto") -> Platform:
    if sys.platform == "win32":
        system, name = "windows", _windows_name()
        managers = tuple(m for m in ("winget", "scoop", "choco") if shutil.which(m))
        manager = managers[0] if managers else ""
    elif sys.platform == "darwin":
        system, name = "macos", f"macOS {_platform.mac_ver()[0]}"
        managers = tuple(m for m in ("brew", "port") if shutil.which(m))
        manager = managers[0] if managers else ""
    else:
        system = "linux"
        name, manager = _linux()
        extra = tuple(m for m in ("flatpak", "snap", "brew") if shutil.which(m))
        managers = ((manager,) if manager else ()) + extra
    shell, shell_path = _find_shell(system, shell_preference)
    return Platform(
        system=system,
        name=name,
        shell=shell,
        shell_path=shell_path,
        package_manager=manager,
        package_managers=managers,
        tools=tuple(t for t in TOOLS if _installed(t)),
        is_admin=_is_admin(),
    )
