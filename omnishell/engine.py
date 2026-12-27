"""
The assistant, independent of any user interface.

``Engine`` turns a request into events that the terminal and the web app both display:

    {"type": "inspect", "command", "output", "exit_code"}   a read-only check that ran
    {"type": "answer", "text"}                              Markdown
    {"type": "plan", "steps": [{"command", "explanation", "assessment", "decision"}]}

It never runs anything that changes the computer. The interface shows the plan, gets
approval according to each step's ``decision`` and runs it.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable, Iterator
from typing import Any

from omnishell import prompts
from omnishell.config import Config
from omnishell.llm import Client, get_client
from omnishell.memory import ConversationMemory
from omnishell.platforms import Platform
from omnishell.redact import clip, redact
from omnishell.runner import plain_text, run_quiet
from omnishell.safety import assess, decide

logger = logging.getLogger(__name__)

Event = dict[str, Any]
MAX_INSPECTIONS = 4
MAX_STEPS = 8


def parse_reply(text: str) -> Event:
    """Read the model's JSON reply.

    A reply that is not in the agreed format is shown as an answer. It is never treated as
    a command, because a sentence is not something to run.
    """
    data = _find_json(text)
    if isinstance(data, dict):
        kind = data.get("type")
        if kind == "answer" and isinstance(data.get("text"), str) and data["text"].strip():
            return {"type": "answer", "text": data["text"].strip()}
        if kind == "inspect" and isinstance(data.get("command"), str) and data["command"].strip():
            return {"type": "inspect", "command": data["command"].strip()}
        if kind == "plan" and isinstance(data.get("steps"), list):
            steps = []
            for step in data["steps"][:MAX_STEPS]:
                if isinstance(step, str):
                    step = {"command": step}
                if isinstance(step, dict) and isinstance(step.get("command"), str):
                    command = step["command"].strip()
                    if command:
                        steps.append({"command": command, "explanation": str(step.get("explanation") or "").strip()})
            if steps:
                return {"type": "plan", "steps": steps}
        logger.warning("Unexpected reply: %s", redact(text[:500]))
        return {"type": "answer", "text": "The model's reply was not usable. Try rephrasing, or pick another model."}
    return {"type": "answer", "text": text.strip()}


def _find_json(text: str) -> Any:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)  # some local models
    start = text.find("{")
    if start < 0:
        return None
    # Models often forget to escape Windows paths: "C:\Users" is not valid JSON.
    for candidate in (text[start:], re.sub(r'\\(?!["\\/bfnrtu])', r"\\\\", text[start:])):
        try:
            return json.JSONDecoder(strict=False).raw_decode(candidate)[0]
        except ValueError:
            continue
    return None


class Engine:
    def __init__(
        self,
        config: Config,
        platform: Platform,
        client_factory: Callable[[Config], Client] = get_client,
    ) -> None:
        self.config = config
        self.platform = platform
        self._client_factory = client_factory
        self._client: Client | None = None
        self._client_key: tuple | None = None

    @property
    def client(self) -> Client:
        """The current provider's client, rebuilt when the settings change."""
        settings = self.config.settings
        provider = settings.provider
        key = (provider, self.config.model_for(provider), self.config.key_for(provider), settings.base_url)
        if self._client is None or key != self._client_key:
            self._client, self._client_key = self._client_factory(self.config), key
        return self._client

    # -- requests ----------------------------------------------------------------

    def ask(
        self, text: str, memory: ConversationMemory, cwd: str, attachment: str = "", inspect: bool = True
    ) -> Iterator[Event]:
        prompt = prompts.request_prompt(text, cwd, clip(redact(attachment), 40_000))
        yield from self._converse(prompt, text, memory, cwd, inspect)

    def heal(
        self, command: str, exit_code: int, output: str, memory: ConversationMemory, cwd: str,
        tried: list[str] | None = None,
    ) -> Iterator[Event]:  # fmt: skip
        """Work out why a command failed and propose a fix."""
        error = clip(redact(plain_text(output)), 6000)
        prompt = prompts.heal_prompt(redact(command), exit_code, error, cwd, tried or [])
        yield from self._converse(prompt, f"[Fix the failed command: {command}]", memory, cwd, True)

    def explain(self, command: str) -> str:
        return self.client.complete(prompts.explain_messages(redact(command), self.platform))

    def remember_run(self, memory: ConversationMemory, command: str, exit_code: int, output: str) -> None:
        memory.add_result(redact(command), exit_code, redact(plain_text(output)))

    def step(self, command: str, explanation: str = "", cwd: str = "") -> Event:
        """Describe a command, with the safety verdict for the current mode."""
        assessment = assess(command, self.platform.family, cwd)
        return {
            "command": command,
            "explanation": explanation,
            "assessment": assessment.to_dict(),
            "decision": decide(self.config.settings.mode, assessment),
        }

    def _converse(
        self, prompt: str, remembered: str, memory: ConversationMemory, cwd: str, inspect: bool
    ) -> Iterator[Event]:
        can_inspect = inspect and self.config.settings.auto_inspect
        system = prompts.system_prompt(self.platform, self.config.settings.mode, can_inspect)
        messages = [{"role": "system", "content": system}, *memory.messages()]
        if messages[-1]["role"] == "user":
            messages[-1] = {"role": "user", "content": f"{messages[-1]['content']}\n\n{prompt}"}
        else:
            messages.append({"role": "user", "content": prompt})

        for _ in range(MAX_INSPECTIONS + 1):
            raw = self.client.complete(messages, json_mode=True)
            reply = parse_reply(raw)
            if reply["type"] != "inspect":
                break
            command = reply["command"]
            if not can_inspect or not assess(command, self.platform.family).read_only:
                # Not provably harmless: the user decides, like for any other command.
                reply = {
                    "type": "plan",
                    "steps": [{"command": command, "explanation": "Looks up information needed to continue."}],
                }
                break
            result = run_quiet(command, self.platform, cwd)
            output = clip(redact(plain_text(result.output)), 6000)
            logger.info("Inspected: %s (exit %s)", redact(command), result.exit_code)
            yield {"type": "inspect", "command": command, "output": output, "exit_code": result.exit_code}
            messages += [
                {"role": "assistant", "content": json.dumps(reply)},
                {"role": "user", "content": prompts.inspection_prompt(command, result.exit_code, output)},
            ]
        else:
            reply = {
                "type": "answer",
                "text": "I looked in several places but could not settle this. Try asking about one part of it.",
            }

        memory.add_user(redact(remembered))
        memory.add_assistant(json.dumps(reply, ensure_ascii=False))
        if reply["type"] == "plan":
            reply["steps"] = [self.step(s["command"], s["explanation"], cwd) for s in reply["steps"]]
        yield reply
