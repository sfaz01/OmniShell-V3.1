"""Remove secrets from text before it is sent to an AI provider or written to history."""

from __future__ import annotations

import re

MASK = "[hidden]"

_WHOLE = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|\Z)"
    r"|\b(sk-[A-Za-z0-9_-]{16,}|gsk_[A-Za-z0-9]{16,}|gh[pousr]_[A-Za-z0-9]{20,}"
    r"|github_pat_[A-Za-z0-9_]{20,}|glpat-[A-Za-z0-9_-]{16,}|xox[abposr]-[A-Za-z0-9-]{10,}"
    r"|A(KIA|SIA)[A-Z0-9]{16}|AIza[A-Za-z0-9_-]{30,}|npm_[A-Za-z0-9]{30,}|hf_[A-Za-z0-9]{20,}"
    r"|eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]+)",
    re.DOTALL,
)
# `password=...`, `API_KEY: ...`, `--token ...`
_NAMED = re.compile(
    r"""((?:[\w-]*(?:password|passwd|passphrase|secret|api[_-]?key|access[_-]?key|token|private[_-]?key))"""
    r"""["']?\s*(?:[=:]|(?<=\w)\s(?=\S))\s*["']?)([^\s"',;]{6,})""",
    re.IGNORECASE,
)
_URL_LOGIN = re.compile(r"(\b[a-z][a-z0-9+.-]*://[^\s/:@]+:)[^\s/@]+(@)", re.IGNORECASE)
_BEARER = re.compile(r"(\b(?:bearer|basic)\s+)[A-Za-z0-9._~+/=-]{12,}", re.IGNORECASE)


def redact(text: str) -> str:
    text = _WHOLE.sub(MASK, text)
    text = _URL_LOGIN.sub(rf"\1{MASK}\2", text)
    text = _BEARER.sub(rf"\1{MASK}", text)
    return _NAMED.sub(_mask_value, text)


def _mask_value(match: re.Match[str]) -> str:
    name, value = match.group(1), match.group(2)
    if MASK in value or value.startswith(("[", "$", "%", "<")):
        return match.group(0)
    # "token expired yesterday" is prose; only mask after a space for command-line options.
    if name[-1].isspace() and not re.search(r"[=:]\s*[\"']?$", name) and not name.startswith("--"):
        return match.group(0)
    return name + MASK


def clip(text: str, limit: int) -> str:
    """Shorten the middle: errors are usually at the end, headings at the start."""
    if len(text) <= limit:
        return text
    head = limit // 3
    return f"{text[:head]}\n... ({len(text) - limit} characters left out) ...\n{text[-(limit - head) :]}"
