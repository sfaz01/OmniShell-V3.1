"""Check that a packaged OmniShell works: python packaging/smoke.py path/to/omni"""

import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request


def main(app: str) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    app = os.path.abspath(app)
    home = tempfile.mkdtemp(prefix="omnishell-smoke-")
    env = {**os.environ, "OMNISHELL_HOME": home}

    def omni(*args: str) -> str:
        done = subprocess.run([app, *args], env=env, capture_output=True, encoding="utf-8", timeout=90)
        print(done.stdout, done.stderr)
        assert done.returncode == 0, f"omni {' '.join(args)} returned {done.returncode}"
        return done.stdout

    assert "OmniShell" in omni("--version")
    assert "ready" in omni("doctor", "--offline"), "the dashboard is missing from the package"
    omni("snip", "save", "hi", "echo hello-{{name}}")
    assert "hello-sam" in omni("snip", "run", "hi", "name=sam")

    server = subprocess.Popen(
        [app, "web", "--no-browser", "--port", "0"], env=env, stdout=subprocess.PIPE, encoding="utf-8"
    )
    try:
        assert server.stdout is not None
        found = None
        while not found:
            line = server.stdout.readline()
            assert line, "the dashboard did not start"
            found = re.search(r"(http://127\.0\.0\.1:\d+/)#token=(\S+)", line)
        url, token = found.groups()

        def call(path: str, body: dict | None = None) -> str:
            request = urllib.request.Request(
                url + path,
                data=json.dumps(body).encode() if body is not None else None,
                headers={"Authorization": f"Bearer {token}"},
            )
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.read().decode()

        assert "<title>OmniShell</title>" in call("")
        print(json.loads(call("api/state"))["platform"])
        run = json.loads(call("api/runs", {"conversation": "smoke", "command": "echo from-the-dashboard"}))
        output = call(f"api/runs/{run['id']}/stream")
        print(output)
        assert "from-the-dashboard" in output and '"exit_code": 0' in output
    finally:
        server.kill()
    print("The package works.")


if __name__ == "__main__":
    main(sys.argv[1])
