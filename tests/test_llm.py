import json

import httpx
import pytest

from omnishell import llm
from omnishell.config import Config
from omnishell.llm import PROVIDERS, ChatCompletionsClient, LLMError, NotConfigured, get_client

MESSAGES = [{"role": "user", "content": "hi"}]


def client(handler, provider="groq"):
    return ChatCompletionsClient(
        PROVIDERS[provider], "https://api.example/v1", "m", "key", httpx.MockTransport(handler)
    )


def ok(text="hello"):
    return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)


def test_request_shape():
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content), url=str(request.url), auth=request.headers["authorization"])
        return ok()

    assert client(handler).complete(MESSAGES, json_mode=True) == "hello"
    assert seen["url"] == "https://api.example/v1/chat/completions"
    assert seen["auth"] == "Bearer key"
    assert seen["response_format"] == {"type": "json_object"}


def test_unsupported_options_are_dropped_and_remembered():
    bodies = []

    def handler(request):
        body = json.loads(request.content)
        bodies.append(body)
        if "temperature" in body:
            return httpx.Response(400, json={"error": {"message": "temperature is not supported"}})
        return ok()

    c = client(handler)
    c.complete(MESSAGES, json_mode=True)
    c.complete(MESSAGES, json_mode=True)
    assert ["temperature" in b for b in bodies] == [True, False, False]
    assert all("response_format" in b for b in bodies)


def test_a_bad_request_does_not_loop():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(400, json={"error": {"message": "nope"}})

    with pytest.raises(LLMError, match="nope"):
        client(handler).complete(MESSAGES, json_mode=True)
    assert len(calls) == 2


def test_retries_when_busy():
    responses = [httpx.Response(429), httpx.Response(503), ok("finally")]
    assert client(lambda r: responses.pop(0)).complete(MESSAGES) == "finally"


def test_does_not_retry_a_bad_key():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(401, json={"error": {"message": "bad key"}})

    with pytest.raises(LLMError, match="API key"):
        client(handler).complete(MESSAGES)
    assert len(calls) == 1


@pytest.mark.parametrize(
    "response,message",
    [
        (httpx.Response(404, json={"error": {"message": "x"}}), "no model called m"),
        (httpx.Response(429), "limiting"),
        (httpx.Response(200, text="<html>"), "could not read"),
        (httpx.Response(200, json={"choices": []}), "could not read"),
        (httpx.Response(200, json={"choices": [{"message": {"content": ""}}]}), "empty"),
        (httpx.Response(400, json=[{"error": {"message": "API key not valid"}}]), "API key"),
    ],
)
def test_errors_say_what_to_do(response, message):
    with pytest.raises(LLMError, match=message):
        client(lambda r: response).complete(MESSAGES)


def test_unreachable_ollama():
    def handler(request):
        raise httpx.ConnectError("refused")

    with pytest.raises(LLMError, match="ollama serve"):
        client(handler, "ollama").complete(MESSAGES)


def test_missing_key_is_explained():
    with pytest.raises(NotConfigured, match="omni setup"):
        get_client(Config())


def test_ollama_host(monkeypatch):
    monkeypatch.setenv("OLLAMA_HOST", "0.0.0.0:9999")
    assert llm.base_url_for(Config(), PROVIDERS["ollama"]) == "http://localhost:9999/v1"


def test_anthropic_uses_its_sdk(monkeypatch):
    pytest.importorskip("anthropic")
    from types import SimpleNamespace as NS

    config = Config()
    config.save_key("anthropic", "sk-ant-x")
    config.save(provider="anthropic")
    c = get_client(config)
    seen = {}

    def create(**kwargs):
        seen.update(kwargs)
        return NS(stop_reason="end_turn", content=[NS(type="thinking"), NS(type="text", text="hey")])

    monkeypatch.setattr(c._client, "messages", NS(create=create))
    assert c.complete([{"role": "system", "content": "S"}, *MESSAGES]) == "hey"
    assert seen["system"] == "S" and seen["messages"] == MESSAGES
