"""
AI providers.

Almost every provider, local or hosted, speaks the same "chat completions" protocol, so
one small HTTP client covers them and adding a provider is one entry in ``PROVIDERS``.
Claude has its own API and uses Anthropic's SDK.
"""

from __future__ import annotations

import ipaddress
import logging
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

from omnishell.config import Config

logger = logging.getLogger(__name__)

Message = dict[str, str]
"""{"role": "system" | "user" | "assistant", "content": text}"""


@dataclass(frozen=True)
class Provider:
    id: str
    label: str
    base_url: str
    default_model: str
    key_env: tuple[str, ...] = ()
    key_url: str = ""
    needs_key: bool = True
    note: str = ""


PROVIDERS: dict[str, Provider] = {
    p.id: p
    for p in (
        Provider(
            "groq", "Groq", "https://api.groq.com/openai/v1", "openai/gpt-oss-120b",
            ("GROQ_API_KEY",), "https://console.groq.com/keys", note="Free tier, very fast",
        ),
        Provider(
            "gemini", "Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai",
            "gemini-3.6-flash", ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
            "https://aistudio.google.com/apikey", note="Free tier",
        ),
        Provider(
            "openai", "OpenAI", "https://api.openai.com/v1", "gpt-6-luna",
            ("OPENAI_API_KEY",), "https://platform.openai.com/api-keys",
        ),
        Provider(
            "anthropic", "Anthropic Claude", "https://api.anthropic.com", "claude-opus-5-6",
            ("ANTHROPIC_API_KEY",), "https://platform.claude.com/settings/keys",
        ),
        Provider(
            "openrouter", "OpenRouter", "https://openrouter.ai/api/v1", "openai/gpt-oss-120b",
            ("OPENROUTER_API_KEY",), "https://openrouter.ai/keys", note="Many models, one key",
        ),
        Provider(
            "ollama", "Ollama", "http://localhost:11434/v1", "llama3.1",
            key_url="https://ollama.com/download", needs_key=False,
            note="Runs on your computer; nothing leaves it",
        ),
        Provider(
            "custom", "Custom server", "", "", ("OMNISHELL_API_KEY",), needs_key=False,
            note="LM Studio, vLLM, llama.cpp or any OpenAI-compatible server",
        ),
    )
}  # fmt: skip


class LLMError(Exception):
    """Something went wrong that the user can act on. The message says what to do."""


class NotConfigured(LLMError):
    """The provider has no key, model or address yet."""


class Client:
    """Minimal interface the engine relies on. Tests substitute their own."""

    def complete(self, messages: list[Message], json_mode: bool = False) -> str:
        raise NotImplementedError

    def list_models(self) -> list[str]:
        raise NotImplementedError


def _is_local(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class ChatCompletionsClient(Client):
    ATTEMPTS = 3

    def __init__(
        self,
        provider: Provider,
        base_url: str,
        model: str,
        key: str,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.provider = provider
        self.model = model
        self._http = httpx.Client(
            base_url=base_url.rstrip("/") + "/",
            headers={"Authorization": f"Bearer {key}"} if key else {},
            timeout=httpx.Timeout(120.0, connect=10.0),
            transport=transport,
            trust_env=not _is_local(base_url),  # a company proxy cannot reach this computer
        )
        self._unsupported: set[str] = set()

    def complete(self, messages: list[Message], json_mode: bool = False) -> str:
        optional: dict[str, Any] = {"temperature": 0.1}
        if json_mode:
            optional["response_format"] = {"type": "json_object"}
        while True:
            extras = {k: v for k, v in optional.items() if k not in self._unsupported}
            body = {"model": self.model, "messages": messages, **extras}
            response = self._request("POST", "chat/completions", json=body)
            if response.status_code in (400, 422) and extras:
                # Some models reject these options. Remember, and ask again without them.
                text = response.text.lower()
                named = {k for k in extras if k in text}
                self._unsupported |= named or set(extras)
                continue
            break
        self._raise_for_status(response)
        try:
            message = response.json()["choices"][0]["message"]
            content = message.get("content") or message.get("refusal") or ""
        except (ValueError, LookupError, TypeError, AttributeError):
            raise LLMError(f"{self.provider.label} sent a reply OmniShell could not read.") from None
        if not content.strip():
            raise LLMError(f"{self.provider.label} sent an empty reply. Try again or pick another model.")
        return content.strip()

    def list_models(self) -> list[str]:
        response = self._request("GET", "models")
        self._raise_for_status(response)
        try:
            data = response.json()["data"]
            return sorted(str(item["id"]).removeprefix("models/") for item in data)
        except (ValueError, LookupError, TypeError):
            raise LLMError(f"{self.provider.label} did not return a list of models.") from None

    def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        for attempt in range(1, self.ATTEMPTS + 1):
            delay = 2.0 ** (attempt - 1)
            try:
                response = self._http.request(method, path, **kwargs)
            except httpx.TimeoutException:
                raise LLMError(f"{self.provider.label} took too long to answer.") from None
            except httpx.TransportError as exc:
                logger.warning("%s: %s", self.provider.id, exc)
                if attempt < self.ATTEMPTS and not _is_local(str(self._http.base_url)):
                    time.sleep(delay)
                    continue
                raise LLMError(self._unreachable()) from None
            if response.status_code not in (429, 500, 502, 503, 504, 529):
                return response
            try:
                delay = float(response.headers.get("retry-after", delay))
            except ValueError:
                pass
            if attempt == self.ATTEMPTS or delay > 20:
                return response
            time.sleep(delay)
        raise AssertionError("unreachable")

    def _unreachable(self) -> str:
        if self.provider.id == "ollama":
            return "Ollama is not running. Start it with `ollama serve`, or get it from https://ollama.com/download"
        return f"Could not reach {self.provider.label} at {self._http.base_url.host}. Check your connection."

    def _raise_for_status(self, response: httpx.Response) -> None:
        if response.is_success:
            return
        status, label = response.status_code, self.provider.label
        try:
            error = response.json()
            error = error[0] if isinstance(error, list) else error
            error = error.get("error", error)
            detail = error.get("message", "") if isinstance(error, dict) else str(error)
        except (ValueError, AttributeError, LookupError):
            detail = ""
        logger.warning("%s returned %s: %s", self.provider.id, status, detail or response.text[:300])
        if status in (401, 403) or (status == 400 and "api key" in detail.lower()):
            raise LLMError(f"{label} did not accept your API key. Set a new one with `omni setup`.")
        if status == 404:
            if self.provider.id == "ollama":
                raise LLMError(f"Ollama does not have the model {self.model}. Get it with `ollama pull {self.model}`.")
            raise LLMError(f"{label} has no model called {self.model}. See the choices with `omni models`.")
        if status == 429:
            raise LLMError(f"{label} is limiting your requests. Wait a moment, or switch provider.")
        raise LLMError(f"{label} returned an error ({status}). {detail[:300]}".strip())


class AnthropicClient(Client):
    def __init__(self, provider: Provider, model: str, key: str) -> None:
        try:
            import anthropic
        except ImportError:
            raise NotConfigured("Claude needs one more package: pip install anthropic") from None
        self._sdk = anthropic
        self._client = anthropic.Anthropic(api_key=key, base_url=provider.base_url, timeout=120.0)
        self.model = model

    def _translate(self, exc: Exception) -> LLMError:
        sdk = self._sdk
        logger.warning("anthropic: %s", exc)
        if isinstance(exc, (sdk.AuthenticationError, sdk.PermissionDeniedError)):
            return LLMError("Anthropic did not accept your API key. Set a new one with `omni setup`.")
        if isinstance(exc, sdk.NotFoundError):
            return LLMError(f"Anthropic has no model called {self.model}. See the choices with `omni models`.")
        if isinstance(exc, sdk.RateLimitError):
            return LLMError("Anthropic is limiting your requests. Wait a moment, or switch provider.")
        if isinstance(exc, sdk.APITimeoutError):
            return LLMError("Anthropic took too long to answer.")
        if isinstance(exc, sdk.APIStatusError):
            return LLMError(f"Anthropic returned an error ({exc.status_code}). {exc.message[:300]}")
        return LLMError("Could not reach Anthropic. Check your connection.")

    def complete(self, messages: list[Message], json_mode: bool = False) -> str:
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        turns = [m for m in messages if m["role"] != "system"]
        try:
            response = self._client.messages.create(model=self.model, max_tokens=16000, system=system, messages=turns)
        except self._sdk.APIError as exc:
            raise self._translate(exc) from None
        if response.stop_reason == "refusal":
            raise LLMError("Claude declined to help with this request.")
        text = "".join(block.text for block in response.content if block.type == "text").strip()
        if not text:
            raise LLMError("Claude sent an empty reply. Try again or pick another model.")
        return text

    def list_models(self) -> list[str]:
        try:
            return [model.id for model in self._client.models.list()]
        except self._sdk.APIError as exc:
            raise self._translate(exc) from None


def base_url_for(config: Config, provider: Provider) -> str:
    if provider.id == "custom":
        return config.settings.base_url
    if provider.id == "ollama" and config.env.get("OLLAMA_HOST"):
        host = config.env["OLLAMA_HOST"]
        host = host if "://" in host else f"http://{host}"
        parts = urlsplit(host)
        name = parts.hostname or "localhost"
        name = "localhost" if name == "0.0.0.0" else name
        return f"{parts.scheme}://{name}:{parts.port or 11434}/v1"
    return provider.base_url


def configuration_problem(config: Config, provider_id: str) -> str | None:
    """Why this provider cannot be used yet, or None when it is ready."""
    provider = PROVIDERS[provider_id]
    if not base_url_for(config, provider):
        return "Set the server address first: omni config set base_url http://localhost:1234/v1"
    if provider.needs_key and not config.key_for(provider_id):
        return f"{provider.label} needs an API key. Run `omni setup`, or get one at {provider.key_url}"
    if not config.model_for(provider_id):
        return "Choose a model first: omni models"
    return None


def get_client(config: Config, provider_id: str | None = None) -> Client:
    provider = PROVIDERS[provider_id or config.settings.provider]
    problem = configuration_problem(config, provider.id)
    # Listing models must work before one is chosen.
    if problem and not problem.startswith("Choose a model"):
        raise NotConfigured(problem)
    model, key = config.model_for(provider.id), config.key_for(provider.id)
    if provider.id == "anthropic":
        return AnthropicClient(provider, model, key)
    return ChatCompletionsClient(provider, base_url_for(config, provider), model, key)
