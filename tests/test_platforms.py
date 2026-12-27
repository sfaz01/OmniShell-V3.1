import pytest

from omnishell import platforms


def test_describes_this_machine(platform):
    assert platform.system in ("windows", "linux", "macos")
    assert platform.name and platform.shell in platforms.SHELLS
    assert platform.family == ("powershell" if platform.system == "windows" else "posix")


def test_missing_shell_falls_back(platform):
    assert platforms.detect("no-such-shell").shell == platform.shell


@pytest.mark.parametrize(
    "path,expected",
    [
        (r"C:\Users\s\AppData\Local\Microsoft\WindowsApps\python.exe", False),
        (r"C:\Python\python.exe", True),
        (None, False),
    ],
)
def test_store_placeholder_is_not_python(monkeypatch, path, expected):
    monkeypatch.setattr(platforms.shutil, "which", lambda name: path)
    assert platforms._installed("python") is expected


def test_related_distributions_share_a_package_manager(monkeypatch):
    distro = pytest.importorskip("distro")
    monkeypatch.setattr(distro, "id", lambda: "brand-new-distro")
    monkeypatch.setattr(distro, "like", lambda: "ubuntu debian")
    monkeypatch.setattr(platforms.shutil, "which", lambda name: f"/usr/bin/{name}")
    assert platforms._linux()[1] == "apt"
