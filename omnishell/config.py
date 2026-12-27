"""
Settings and credentials.

Precedence, highest first: command-line flags, real environment variables, `.env`
files, the saved config, built-in defaults.

Nothing here is written to ``os.environ``: commands OmniShell runs must not inherit
API keys that only OmniShell needs.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any, ClassVar

from dotenv import dotenv_values

logger = logging.getLogger(__name__)

MODES = ("newbie", "pro", "god")


def config_dir() -> Path:
    """Per-user data directory. Linux and macOS keep the location v3 used."""
    override = os.environ.get("OMNISHELL_HOME")
    if override:
        path = Path(override).expanduser()
    elif sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        path = Path(base) / "OmniShell"
    else:
        path = Path.home() / ".config" / "omnishell"
    path.mkdir(parents=True, exist_ok=True)
    return path


def setup_logging() -> None:
    """Log to the data directory (never the user's current directory)."""
    from logging.handlers import RotatingFileHandler

    handler = RotatingFileHandler(config_dir() / "omnishell.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger("omnishell")
    root.setLevel(logging.INFO)
    root.propagate = False
    if not root.handlers:
        root.addHandler(handler)


@dataclass
class Settings:
    provider: str = "groq"
    models: dict[str, str] = field(default_factory=dict)
    """Chosen model per provider, so switching provider never carries over a wrong model."""
    base_url: str = ""
    """Endpoint for the `custom` provider."""
    mode: str = "pro"
    shell: str = "auto"
    auto_inspect: bool = True
    """Let the assistant run commands that are provably read-only to answer a question."""
    max_heal_attempts: int = 3
    history_output: bool = True
    """Store command output in the history database."""


FIELD_TYPES = {f.name: type(getattr(Settings(), f.name)) for f in fields(Settings)}


def _write_private(path: Path, data: Any) -> None:
    """Atomically write JSON readable only by the current user."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name)  # mkstemp creates 0600
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        logger.warning("Ignoring unreadable %s: %s", path, exc)
        return {}
    return data if isinstance(data, dict) else {}


def coerce(name: str, value: Any) -> Any:
    """Convert a value from the CLI, environment or web UI to the setting's type."""
    if name not in FIELD_TYPES or name == "models":
        raise ValueError(f"Unknown setting: {name}")
    kind = FIELD_TYPES[name]
    if kind is bool:
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if text in ("1", "true", "yes", "on"):
            return True
        if text in ("0", "false", "no", "off"):
            return False
        raise ValueError(f"{name} must be true or false")
    if kind is int:
        try:
            number = int(value)
        except (TypeError, ValueError):
            raise ValueError(f"{name} must be a whole number") from None
        if not 0 <= number <= 10:
            raise ValueError(f"{name} must be between 0 and 10")
        return number
    text = str(value).strip()
    if name == "mode" and text not in MODES:
        raise ValueError(f"mode must be one of: {', '.join(MODES)}")
    if name == "provider":
        from omnishell.llm import PROVIDERS

        if text not in PROVIDERS:
            raise ValueError(f"provider must be one of: {', '.join(PROVIDERS)}")
    if name == "shell":
        from omnishell.platforms import SHELLS

        if text not in ("auto", *SHELLS):
            raise ValueError(f"shell must be one of: auto, {', '.join(SHELLS)}")
    if name == "base_url" and text and not text.startswith(("http://", "https://")):
        raise ValueError("base_url must start with http:// or https://")
    return text


class Config:
    """Saved settings plus the environment on top of them."""

    ENV_FIELDS: ClassVar[dict[str, str]] = {
        "OMNISHELL_PROVIDER": "provider",
        "OMNISHELL_BASE_URL": "base_url",
        "OMNISHELL_MODE": "mode",
        "OMNISHELL_SHELL": "shell",
    }

    def __init__(self) -> None:
        self.dir = config_dir()
        self._config_path = self.dir / "config.json"
        self._keys_path = self.dir / "credentials.json"
        self.saved = self._load_saved()
        self._keys = {k: v for k, v in _read_json(self._keys_path).items() if isinstance(v, str)}
        self.env = self._load_env()
        self.overrides: dict[str, Any] = {}
        self.model_override: str | None = None
        self.settings = self._resolve()

    # -- loading -----------------------------------------------------------------

    def _load_saved(self) -> Settings:
        raw = _read_json(self._config_path)
        settings = Settings()
        for name, value in raw.items():
            if name == "models" and isinstance(value, dict):
                settings.models = {str(k): str(v) for k, v in value.items()}
                continue
            try:
                setattr(settings, name, coerce(name, value))
            except ValueError as exc:
                logger.warning("Ignoring saved setting: %s", exc)
        return settings

    def _load_env(self) -> dict[str, str]:
        # A `.env` in the current directory is deliberately not read: it belongs to
        # whatever project the user is in, and could redirect requests elsewhere.
        env: dict[str, str] = {}
        for path in (Path(__file__).resolve().parent.parent / ".env", self.dir / ".env"):
            if path.is_file():
                env.update({k: v for k, v in dotenv_values(path).items() if v})
        env.update(os.environ)
        return env

    def _resolve(self) -> Settings:
        settings = Settings(**asdict(self.saved))
        for variable, name in self.ENV_FIELDS.items():
            if self.env.get(variable):
                try:
                    setattr(settings, name, coerce(name, self.env[variable]))
                except ValueError as exc:
                    logger.warning("Ignoring %s: %s", variable, exc)
        for name, value in self.overrides.items():
            setattr(settings, name, value)
        return settings

    # -- changing ----------------------------------------------------------------

    def override(self, **values: Any) -> None:
        """Apply values for this process only (command-line flags, `/mode`)."""
        for name, value in values.items():
            if value is not None:
                self.overrides[name] = coerce(name, value)
        self.settings = self._resolve()

    def save(self, **values: Any) -> None:
        """Validate and persist settings. All-or-nothing."""
        clean = {name: coerce(name, value) for name, value in values.items()}
        for name, value in clean.items():
            setattr(self.saved, name, value)
            self.overrides.pop(name, None)
        _write_private(self._config_path, asdict(self.saved))
        self.settings = self._resolve()

    def save_model(self, provider: str, model: str) -> None:
        model = model.strip()
        if model:
            self.saved.models[provider] = model
        else:
            self.saved.models.pop(provider, None)
        if provider == self.settings.provider:
            self.model_override = None
        _write_private(self._config_path, asdict(self.saved))
        self.settings = self._resolve()

    # -- provider details --------------------------------------------------------

    def model_for(self, provider: str) -> str:
        from omnishell.llm import PROVIDERS

        if provider == self.settings.provider:
            if self.model_override:
                return self.model_override
            if self.env.get("OMNISHELL_MODEL"):
                return self.env["OMNISHELL_MODEL"]
        return self.settings.models.get(provider) or PROVIDERS[provider].default_model

    def key_for(self, provider: str) -> str:
        from omnishell.llm import PROVIDERS

        for variable in PROVIDERS[provider].key_env:
            value = self.env.get(variable, "")
            if value and not value.endswith("your_key_here"):
                return value
        return self._keys.get(provider, "")

    def save_key(self, provider: str, key: str) -> None:
        key = key.strip()
        if any(ch.isspace() or not ch.isprintable() for ch in key):
            raise ValueError("That key contains spaces or control characters.")
        if key:
            self._keys[provider] = key
        else:
            self._keys.pop(provider, None)
        _write_private(self._keys_path, self._keys)
