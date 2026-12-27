"""
Conversation memory: what was said and done earlier in a session.

    USER > install nginx
    AI   > sudo pacman -S nginx
    USER > now enable and start it      ("it" is nginx)
"""

from __future__ import annotations

from omnishell.redact import clip

MAX_MESSAGES = 24
MAX_CHARS = 24_000


class ConversationMemory:
    def __init__(self) -> None:
        self._messages: list[dict[str, str]] = []

    def add_user(self, content: str) -> None:
        self._add("user", content)

    def add_assistant(self, content: str) -> None:
        self._add("assistant", content)

    def add_result(self, command: str, exit_code: int, output: str) -> None:
        """Record what happened when a command ran, so follow-up questions can refer to it."""
        outcome = "succeeded" if exit_code == 0 else f"failed with exit code {exit_code}"
        self._add("user", f"[OmniShell ran this command: {command}\nIt {outcome}. Output:\n{clip(output, 3000)}]")

    def messages(self) -> list[dict[str, str]]:
        """History with strictly alternating roles, starting with the user."""
        merged: list[dict[str, str]] = []
        for message in self._messages:
            if merged and merged[-1]["role"] == message["role"]:
                merged[-1]["content"] += "\n\n" + message["content"]
            else:
                merged.append(dict(message))
        while merged and merged[0]["role"] != "user":
            merged.pop(0)
        return merged

    def clear(self) -> None:
        self._messages.clear()

    def _add(self, role: str, content: str) -> None:
        self._messages.append({"role": role, "content": content})
        while len(self._messages) > 1 and (
            len(self._messages) > MAX_MESSAGES or sum(len(m["content"]) for m in self._messages) > MAX_CHARS
        ):
            self._messages.pop(0)

    def __len__(self) -> int:
        return len(self._messages)
