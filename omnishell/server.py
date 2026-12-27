"""
The web dashboard: a server for this computer only.

It can run commands, so access is guarded in depth:

* it listens on the loopback interface and nowhere else;
* every API call needs a random token created at each start. The browser receives it in
  the URL fragment, which is never sent over the network or written to logs. Other
  websites cannot read it, so they cannot make requests in the user's name;
* the Host header is checked, which stops DNS rebinding;
* the same safety rules as in the terminal are enforced here, not in the page.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import socket
import threading
import webbrowser
from collections import OrderedDict
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Receive, Scope, Send

from omnishell import __version__, platforms
from omnishell.config import FIELD_TYPES, Config
from omnishell.engine import Engine, Event
from omnishell.llm import PROVIDERS, LLMError, NotConfigured, configuration_problem, get_client
from omnishell.memory import ConversationMemory
from omnishell.metrics import Metrics
from omnishell.runner import Run, plain_text
from omnishell.store import Store, fill_snippet

logger = logging.getLogger(__name__)

WEB_ROOT = Path(__file__).resolve().parent / "webui"
MAX_BODY = 2_000_000
MAX_CONVERSATIONS = 50
MAX_FINISHED_RUNS = 100

SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self';"
        " img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none';"
        " frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
}


class ApiError(Exception):
    def __init__(self, status: int, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.status = status
        self.body = {"error": message, **extra}


class Guard:
    """Checks the token on API requests and adds security headers to every response."""

    def __init__(self, app: ASGIApp, token: str) -> None:
        self.app = app
        self.expected = f"Bearer {token}".encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Any) -> None:
            if message["type"] == "http.response.start":
                extra = [(k.lower().encode(), v.encode()) for k, v in SECURITY_HEADERS.items()]
                if scope["path"].startswith("/api/"):
                    extra.append((b"cache-control", b"no-store"))
                message["headers"] = [*message.get("headers", []), *extra]
            await send(message)

        if scope["path"].startswith("/api/"):
            given = dict(scope["headers"]).get(b"authorization", b"")
            if not secrets.compare_digest(given, self.expected):
                response = JSONResponse({"error": "Open the dashboard with `omni web`."}, 401)
                await response(scope, receive, send_with_headers)
                return
        await self.app(scope, receive, send_with_headers)


class Conversation:
    def __init__(self, cwd: str) -> None:
        self.memory = ConversationMemory()
        self.cwd = cwd
        self.lock = threading.Lock()


class Dashboard:
    """State shared by the request handlers."""

    def __init__(self, config: Config, engine: Engine | None = None) -> None:
        self.config = config
        self.platform = engine.platform if engine else platforms.detect(config.settings.shell)
        self.engine = engine or Engine(config, self.platform)
        self.store = Store(config.dir / "history.db")
        self.metrics = Metrics()
        self._lock = threading.Lock()
        self._conversations: OrderedDict[str, Conversation] = OrderedDict()
        self._runs: OrderedDict[str, Run] = OrderedDict()

    def conversation(self, conversation_id: str) -> Conversation:
        with self._lock:
            found = self._conversations.pop(conversation_id, None) or Conversation(str(Path.home()))
            self._conversations[conversation_id] = found  # most recently used last
            while len(self._conversations) > MAX_CONVERSATIONS:
                self._conversations.popitem(last=False)
            return found

    def add_run(self, run: Run) -> None:
        with self._lock:
            self._runs[run.id] = run
            finished = [key for key, item in self._runs.items() if item.result]
            for key in finished[: max(0, len(finished) - MAX_FINISHED_RUNS)]:
                del self._runs[key]

    def run(self, run_id: str) -> Run:
        with self._lock:
            run = self._runs.get(run_id)
        if run is None:
            raise ApiError(404, "That command is no longer available.")
        return run

    def stop_all(self) -> None:
        with self._lock:
            active = [run for run in self._runs.values() if run.result is None]
        for run in active:
            run.cancel()
        for run in active:
            run.wait(3)

    def state(self) -> dict[str, Any]:
        config, settings = self.config, self.config.settings
        return {
            "version": __version__,
            "platform": {
                "system": self.platform.system, "name": self.platform.name, "shell": self.platform.shell_label,
                "family": self.platform.family, "package_managers": self.platform.package_managers,
                "is_admin": self.platform.is_admin, "home": str(Path.home()), "separator": os.sep,
            },
            "settings": {name: getattr(settings, name) for name in FIELD_TYPES if name != "models"},
            "problem": configuration_problem(config, settings.provider),
            "providers": [
                {
                    "id": p.id, "label": p.label, "note": p.note, "key_url": p.key_url, "needs_key": p.needs_key,
                    "accepts_key": bool(p.key_env), "has_key": bool(config.key_for(p.id)),
                    "model": config.model_for(p.id),
                }
                for p in PROVIDERS.values()
            ],
        }  # fmt: skip


Handler = Callable[[Dashboard, Request, dict[str, Any]], Any]


def _text(body: dict[str, Any], name: str, *, required: bool = True, limit: int = 100_000) -> str:
    value = body.get(name, "")
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise ApiError(400, f"{name} is missing or not valid.")
    return value


def _ndjson(events: Iterator[Event]) -> StreamingResponse:
    def lines() -> Iterator[bytes]:
        try:
            for event in events:
                yield json.dumps(event, ensure_ascii=False).encode() + b"\n"
        except LLMError as exc:
            kind = "setup" if isinstance(exc, NotConfigured) else "error"
            yield json.dumps({"type": kind, "text": str(exc)}).encode() + b"\n"
        except Exception:
            logger.exception("Stream failed")
            yield (
                json.dumps({"type": "error", "text": "Something went wrong. Details are in omnishell.log."}).encode()
                + b"\n"
            )

    return StreamingResponse(lines(), media_type="application/x-ndjson")


# -- handlers ----------------------------------------------------------------------------


def get_state(app: Dashboard, request: Request, body: dict) -> Any:
    return app.state()


def put_settings(app: Dashboard, request: Request, body: dict) -> Any:
    values = {k: v for k, v in body.items() if k != "model"}
    if values:
        app.config.save(**values)
    if "model" in body:
        app.config.save_model(app.config.settings.provider, _text(body, "model", required=False, limit=200))
    if "shell" in values:
        app.platform = app.engine.platform = platforms.detect(app.config.settings.shell)
    return app.state()


def put_key(app: Dashboard, request: Request, body: dict) -> Any:
    provider = request.path_params["provider"]
    if provider not in PROVIDERS:
        raise ApiError(404, "Unknown provider.")
    app.config.save_key(provider, _text(body, "key", required=False, limit=2000))
    return app.state()


def get_models(app: Dashboard, request: Request, body: dict) -> Any:
    provider = request.path_params["provider"]
    if provider not in PROVIDERS:
        raise ApiError(404, "Unknown provider.")
    return {"models": get_client(app.config, provider).list_models()}


def post_ask(app: Dashboard, request: Request, body: dict) -> Any:
    text = _text(body, "text")
    conversation = app.conversation(_text(body, "conversation", limit=100))

    def events() -> Iterator[Event]:
        with conversation.lock:
            yield from app.engine.ask(text, conversation.memory, conversation.cwd)

    return _ndjson(events())


def post_heal(app: Dashboard, request: Request, body: dict) -> Any:
    conversation = app.conversation(_text(body, "conversation", limit=100))
    run = app.run(_text(body, "run"))
    tried = [str(t) for t in body.get("tried", [])][:10] if isinstance(body.get("tried"), list) else []
    result = run.result
    if result is None:
        raise ApiError(409, "The command is still running.")

    def events() -> Iterator[Event]:
        with conversation.lock:
            yield from app.engine.heal(
                run.command, result.exit_code, result.output, conversation.memory, conversation.cwd, tried
            )

    return _ndjson(events())


def post_explain(app: Dashboard, request: Request, body: dict) -> Any:
    return {"text": app.engine.explain(_text(body, "command"))}


def post_assess(app: Dashboard, request: Request, body: dict) -> Any:
    conversation = body.get("conversation")
    cwd = app.conversation(conversation).cwd if isinstance(conversation, str) and conversation else ""
    return app.engine.step(_text(body, "command"), cwd=cwd)


def delete_conversation(app: Dashboard, request: Request, body: dict) -> Any:
    app.conversation(request.path_params["id"]).memory.clear()
    return {}


def post_run(app: Dashboard, request: Request, body: dict) -> Any:
    command = _text(body, "command")
    query = _text(body, "query", required=False) or command
    conversation = app.conversation(_text(body, "conversation", limit=100))
    decision = app.engine.step(command, cwd=conversation.cwd)
    if decision["decision"] == "block":
        raise ApiError(403, "OmniShell will not run this command.", **decision["assessment"])
    if decision["decision"] == "confirm_danger" and body.get("confirmed") is not True:
        raise ApiError(409, "This command can destroy data and needs confirmation.", **decision["assessment"])
    if not os.path.isdir(conversation.cwd):
        conversation.cwd = str(Path.home())
    settings = app.config.settings
    mode, provider, keep_output = settings.mode, settings.provider, settings.history_output
    try:
        run = Run(command, app.platform, conversation.cwd)
    except (OSError, ValueError) as exc:
        raise ApiError(500, f"The command could not be started: {exc}") from None
    app.add_run(run)

    def record() -> None:
        run.wait()
        result = run.result
        assert result is not None
        output = plain_text(result.output)
        conversation.cwd = result.cwd
        app.engine.remember_run(conversation.memory, command, result.exit_code, output)
        app.store.add_history(
            query, command, "cancelled" if result.cancelled else "success" if result.ok else "failed",
            output=output if keep_output else "", mode=mode, provider=provider, exit_code=result.exit_code,
            duration_ms=result.duration_ms, cwd=result.cwd,
        )  # fmt: skip

    recorder = threading.Thread(target=record, daemon=True)
    recorder.start()
    run.recorder = recorder  # type: ignore[attr-defined]
    return {"id": run.id, "cwd": conversation.cwd}


def get_run_stream(app: Dashboard, request: Request, body: dict) -> Any:
    run = app.run(request.path_params["id"])
    try:
        offset = max(0, int(request.query_params.get("offset", 0)))
    except ValueError:
        raise ApiError(400, "offset must be a number.") from None

    def events() -> Iterator[Event]:
        for position, text in run.stream(offset):
            yield {"type": "output", "offset": position, "text": text}
        # The next step must see this one's folder, so wait until it is recorded.
        run.recorder.join(5)  # type: ignore[attr-defined]
        result = run.result
        assert result is not None
        yield {
            "type": "exit", "exit_code": result.exit_code, "duration_ms": result.duration_ms,
            "cwd": result.cwd, "cancelled": result.cancelled,
        }  # fmt: skip

    return _ndjson(events())


def post_run_input(app: Dashboard, request: Request, body: dict) -> Any:
    app.run(request.path_params["id"]).write(_text(body, "text", required=False, limit=10_000))
    return {}


def delete_run(app: Dashboard, request: Request, body: dict) -> Any:
    app.run(request.path_params["id"]).cancel()
    return {}


def get_history(app: Dashboard, request: Request, body: dict) -> Any:
    query = request.query_params
    try:
        before = int(query["before"]) if query.get("before") else None
        limit = min(int(query.get("limit", 50)), 200)
    except ValueError:
        raise ApiError(400, "before and limit must be numbers.") from None
    entries = app.store.history(
        search=query.get("search", ""), status=query.get("status", ""), before=before, limit=limit
    )
    return {"entries": entries, "stats": app.store.stats()}


def get_history_entry(app: Dashboard, request: Request, body: dict) -> Any:
    entry = app.store.history_entry(request.path_params["id"])
    if entry is None:
        raise ApiError(404, "That entry was deleted.")
    return entry


def delete_history(app: Dashboard, request: Request, body: dict) -> Any:
    app.store.delete_history(request.path_params.get("id"))
    return {}


def get_snippets(app: Dashboard, request: Request, body: dict) -> Any:
    return {"snippets": app.store.snippets()}


def put_snippet(app: Dashboard, request: Request, body: dict) -> Any:
    return app.store.save_snippet(
        request.path_params["name"], _text(body, "command", limit=10_000),
        _text(body, "description", required=False, limit=500),
    )  # fmt: skip


def delete_snippet(app: Dashboard, request: Request, body: dict) -> Any:
    app.store.delete_snippet(request.path_params["name"])
    return {}


def post_fill_snippet(app: Dashboard, request: Request, body: dict) -> Any:
    """Turn a snippet and its values into a command, ready for review."""
    snippet = app.store.snippet(request.path_params["name"])
    if snippet is None:
        raise ApiError(404, "That snippet was deleted.")
    values = body.get("values", {})
    if not isinstance(values, dict):
        raise ApiError(400, "values must be an object.")
    command = fill_snippet(snippet["command"], {str(k): str(v) for k, v in values.items()}, app.platform.family)
    app.store.count_snippet_use(snippet["name"])
    return app.engine.step(command, snippet["description"])


def get_metrics(app: Dashboard, request: Request, body: dict) -> Any:
    return app.metrics.overview()


ROUTES: list[tuple[str, str, Handler]] = [
    ("GET", "/api/state", get_state),
    ("PUT", "/api/settings", put_settings),
    ("PUT", "/api/providers/{provider}/key", put_key),
    ("GET", "/api/providers/{provider}/models", get_models),
    ("POST", "/api/ask", post_ask),
    ("POST", "/api/heal", post_heal),
    ("POST", "/api/explain", post_explain),
    ("POST", "/api/assess", post_assess),
    ("DELETE", "/api/conversations/{id}", delete_conversation),
    ("POST", "/api/runs", post_run),
    ("GET", "/api/runs/{id}/stream", get_run_stream),
    ("POST", "/api/runs/{id}/input", post_run_input),
    ("DELETE", "/api/runs/{id}", delete_run),
    ("GET", "/api/history", get_history),
    ("GET", "/api/history/{id:int}", get_history_entry),
    ("DELETE", "/api/history/{id:int}", delete_history),
    ("DELETE", "/api/history", delete_history),
    ("GET", "/api/snippets", get_snippets),
    ("PUT", "/api/snippets/{name}", put_snippet),
    ("DELETE", "/api/snippets/{name}", delete_snippet),
    ("POST", "/api/snippets/{name}/fill", post_fill_snippet),
    ("GET", "/api/metrics", get_metrics),
]


def _endpoint(app: Dashboard, handler: Handler) -> Callable[[Request], Any]:
    async def endpoint(request: Request) -> Response:
        try:
            body: Any = {}
            if request.method in ("POST", "PUT"):
                raw = b""
                async for chunk in request.stream():
                    raw += chunk
                    if len(raw) > MAX_BODY:
                        raise ApiError(413, "That is too much text.")
                try:
                    body = json.loads(raw or b"{}")
                except ValueError:
                    raise ApiError(400, "The request was not valid JSON.") from None
                if not isinstance(body, dict):
                    raise ApiError(400, "The request was not a JSON object.")
            result = await run_in_threadpool(handler, app, request, body)
        except ApiError as exc:
            return JSONResponse(exc.body, exc.status)
        except (LLMError, ValueError) as exc:
            return JSONResponse({"error": str(exc)}, 400)
        return result if isinstance(result, Response) else JSONResponse(result)

    return endpoint


def create_app(dashboard: Dashboard, token: str) -> Starlette:
    routes: list[Any] = [
        Route(path, _endpoint(dashboard, handler), methods=[method]) for method, path, handler in ROUTES
    ]
    if WEB_ROOT.is_dir():
        routes.append(Mount("/", StaticFiles(directory=WEB_ROOT, html=True)))
    return Starlette(
        routes=routes,
        middleware=[
            Middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"]),
            Middleware(Guard, token=token),
        ],
    )


def _listen(port: int) -> socket.socket:
    """Bind to ``port``, or to a free one if another program is using it."""
    for candidate in (port, 0):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if os.name == "nt":
            # Stops another program from binding to the same port and receiving requests.
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)  # type: ignore[attr-defined]
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", candidate))
            sock.listen(128)  # the link works from the moment it is printed
            return sock
        except OSError:
            sock.close()
            if candidate == 0:
                raise
    raise AssertionError("unreachable")


def serve(port: int = 8765, open_browser: bool = True) -> int:
    import uvicorn

    from omnishell import ui

    if not (WEB_ROOT / "index.html").is_file():
        ui.error("The dashboard has not been built. In the project folder run: npm install && npm run build")
        return 1
    dashboard = Dashboard(Config())
    # Tests and other tools may supply the token; people never need to.
    token = os.environ.get("OMNISHELL_WEB_TOKEN") or secrets.token_urlsafe(32)
    sock = _listen(port)
    url = f"http://127.0.0.1:{sock.getsockname()[1]}/#token={token}"
    ui.success("The dashboard is running. Open it here:")
    print(f"  {url}", flush=True)
    ui.note("The link works until you stop OmniShell with Ctrl+C. Keep it to yourself: it can run commands.")
    if open_browser:
        threading.Timer(0.5, webbrowser.open, args=[url]).start()
    config = uvicorn.Config(
        create_app(dashboard, token), log_level="warning", access_log=False, timeout_graceful_shutdown=2
    )
    try:
        uvicorn.Server(config).run(sockets=[sock])
    except KeyboardInterrupt:
        pass
    finally:
        dashboard.stop_all()
    return 0
