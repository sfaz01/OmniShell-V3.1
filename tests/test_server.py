"""Commands here are harmless even if a safety check were broken; see test_cli.py."""

import json
import time

import pytest
from starlette.testclient import TestClient

from omnishell.config import Config
from omnishell.engine import Engine
from omnishell.server import Dashboard, create_app
from tests.fakes import ScriptedClient, answer, inspect, plan
from tests.test_cli import BLOCKED, DANGEROUS, MARKER

TOKEN = "test-token"


@pytest.fixture
def make(platform, tmp_path):
    dashboards = []

    def build(*replies):
        config = Config()
        engine = Engine(config, platform, lambda c: ScriptedClient(*replies))
        dashboard = Dashboard(config, engine)
        dashboard.conversation("c").cwd = str(tmp_path)
        dashboards.append(dashboard)
        client = TestClient(create_app(dashboard, TOKEN), base_url="http://127.0.0.1")
        client.headers["authorization"] = f"Bearer {TOKEN}"
        client.dashboard = dashboard
        return client

    yield build
    for dashboard in dashboards:
        dashboard.stop_all()


def events(response):
    assert response.status_code == 200, response.text
    return [json.loads(line) for line in response.text.splitlines()]


def run(client, command, **extra):
    return client.post("/api/runs", json={"conversation": "c", "command": command, **extra})


def finish(client, response):
    assert response.status_code == 200, response.text
    return events(client.get(f"/api/runs/{response.json()['id']}/stream"))


# -- access ------------------------------------------------------------------------------


@pytest.mark.parametrize("header", [None, "Bearer wrong", "Bearer ", TOKEN, "Bearer tést"])
def test_every_api_route_needs_the_token(make, header):
    from omnishell.server import ROUTES

    client = make()
    del client.headers["authorization"]
    headers = {"authorization": header.encode()} if header else {}
    for method, path, _ in ROUTES:
        path = path.replace(":int", "").replace("{id}", "1").replace("{name}", "x").replace("{provider}", "groq")
        assert client.request(method, path, headers=headers).status_code == 401, path


def test_other_hosts_are_refused(make):
    assert make().get("/api/state", headers={"host": "evil.example"}).status_code == 400


def test_security_headers(make):
    response = make().get("/api/state")
    assert "default-src 'none'" in response.headers["content-security-policy"]
    assert response.headers["cache-control"] == "no-store"
    assert "access-control-allow-origin" not in response.headers


def test_keys_are_never_sent_to_the_page(make):
    client = make()
    response = client.put("/api/providers/groq/key", json={"key": "gsk_very_secret"})
    assert response.status_code == 200
    groq = next(p for p in response.json()["providers"] if p["id"] == "groq")
    assert groq["has_key"] is True
    assert "gsk_very_secret" not in response.text


# -- running -----------------------------------------------------------------------------


def test_ask_then_run(make, tmp_path):
    client = make(plan("mkdir made", "cd made"))
    steps = events(client.post("/api/ask", json={"conversation": "c", "text": "x"}))[-1]["steps"]
    for step in steps:
        assert finish(client, run(client, step["command"], query="x"))[-1]["exit_code"] == 0
    assert (tmp_path / "made").is_dir()
    assert client.dashboard.conversation("c").cwd.endswith("made")
    entries = client.get("/api/history").json()["entries"]
    assert [e["command"] for e in entries] == ["cd made", "mkdir made"]


def test_checks_are_streamed(make, tmp_path):
    client = make(inspect("ls"), answer("done"))
    kinds = [e["type"] for e in events(client.post("/api/ask", json={"conversation": "c", "text": "x"}))]
    assert kinds == ["inspect", "answer"]


def test_blocked_commands_are_refused_by_the_server(make):
    response = run(make(), BLOCKED, confirmed=True)
    assert response.status_code == 403 and response.json()["risk"] == "blocked"


@pytest.mark.parametrize("confirmed", [None, False, "true", 1])
def test_dangerous_commands_need_confirmation(make, tmp_path, confirmed):
    (tmp_path / MARKER).touch()
    assert run(make(), DANGEROUS, confirmed=confirmed).status_code == 409
    assert (tmp_path / MARKER).exists()


def test_confirmed_command_runs(make, tmp_path):
    (tmp_path / MARKER).touch()
    client = make()
    finish(client, run(client, DANGEROUS, confirmed=True))
    assert not (tmp_path / MARKER).exists()


def test_fix_a_failed_run(make):
    client = make(plan("echo fixed"))
    started = run(client, "exit 3")
    assert finish(client, started)[-1]["exit_code"] == 3
    body = {"conversation": "c", "run": started.json()["id"]}
    assert events(client.post("/api/heal", json=body))[-1]["steps"][0]["command"] == "echo fixed"


def test_input_and_stop(make, platform):
    client = make()
    windows = platform.family == "powershell"
    command = '$n = [Console]::In.ReadLine(); echo "hi $n"' if windows else 'read n; echo "hi $n"'
    started = run(client, command)
    client.post(f"/api/runs/{started.json()['id']}/input", json={"text": "sam\n"})
    assert "hi sam" in "".join(e.get("text", "") for e in finish(client, started))

    started = run(client, "Start-Sleep 60" if windows else "sleep 60")
    time.sleep(0.5)
    client.delete(f"/api/runs/{started.json()['id']}")
    assert finish(client, started)[-1]["cancelled"] is True


# -- the rest ----------------------------------------------------------------------------


def test_missing_key_asks_for_setup(platform):
    config = Config()
    client = TestClient(create_app(Dashboard(config, Engine(config, platform)), TOKEN), base_url="http://127.0.0.1")
    client.headers["authorization"] = f"Bearer {TOKEN}"
    assert events(client.post("/api/ask", json={"conversation": "c", "text": "x"}))[0]["type"] == "setup"
    assert client.get("/api/providers/groq/models").status_code == 400


def test_settings(make):
    client = make()
    state = client.put("/api/settings", json={"mode": "newbie", "model": "abc"}).json()
    assert state["settings"]["mode"] == "newbie"
    assert next(p for p in state["providers"] if p["id"] == "groq")["model"] == "abc"
    assert client.put("/api/settings", json={"mode": "x"}).status_code == 400
    assert client.put("/api/settings", json={"nope": 1}).status_code == 400


def test_snippets(make):
    client = make()
    assert client.put("/api/snippets/hi", json={"command": "echo {{who}}"}).status_code == 200
    step = client.post("/api/snippets/hi/fill", json={"values": {"who": "a b"}}).json()
    assert step["command"] == "echo 'a b'"
    assert client.post("/api/snippets/hi/fill", json={"values": {}}).status_code == 400
    client.delete("/api/snippets/hi")
    assert client.get("/api/snippets").json() == {"snippets": []}


def test_history_entries(make):
    client = make()
    finish(client, run(client, "echo output-text"))
    entry = client.get("/api/history", params={"search": "output-text"}).json()["entries"][0]
    assert "output-text" in client.get(f"/api/history/{entry['id']}").json()["output"]
    client.delete(f"/api/history/{entry['id']}")
    assert client.get(f"/api/history/{entry['id']}").status_code == 404


@pytest.mark.parametrize("content", [b"{", b"[]", b'{"text": 5, "conversation": "c"}', b"x" * 3_000_000])
def test_bad_requests(make, content):
    assert make().post("/api/ask", content=content).status_code in (400, 413)


def test_metrics(make):
    data = make().get("/api/metrics").json()
    assert data["memory"]["total"] > 0 and data["disks"] and data["processes"]


def test_processor_use_does_not_depend_on_the_thread(make):
    from concurrent.futures import ThreadPoolExecutor

    metrics = make().dashboard.metrics
    first, deadline = 0.0, time.time() + 10
    while first == 0 and time.time() < deadline:  # keeps a core busy until it shows
        first = metrics.overview()["cpu"]
    with ThreadPoolExecutor(1) as pool:
        assert pool.submit(metrics.overview).result()["cpu"] > 0
    assert 0 < first <= 100
