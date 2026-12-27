"""A stand-in AI provider: a scripted client, and a real HTTP server for end-to-end tests."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class ScriptedClient:
    """Returns the given replies in order and records what it was asked."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []

    def complete(self, messages, json_mode=False):
        self.requests.append([dict(m) for m in messages])
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, str) else json.dumps(reply)

    def list_models(self):
        return ["fake-model"]


def plan(*commands):
    return {"type": "plan", "steps": [{"command": c, "explanation": f"Runs {c}"} for c in commands]}


def answer(text):
    return {"type": "answer", "text": text}


def inspect(command):
    return {"type": "inspect", "command": command}


class FakeProvider:
    """Serves /v1/models and /v1/chat/completions. ``reply(messages)`` decides the answer."""

    def __init__(self, reply):
        provider = self

        class Handler(BaseHTTPRequestHandler):
            def _send(self, body, status=200):
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                self._send({"data": [{"id": "fake-model"}]})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                provider.requests.append(body)
                content = reply(body["messages"])
                content = content if isinstance(content, str) else json.dumps(content)
                self._send({"choices": [{"message": {"role": "assistant", "content": content}}]})

            def log_message(self, *args):
                pass

        self.requests = []
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
