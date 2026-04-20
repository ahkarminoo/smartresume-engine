from __future__ import annotations
from abc import ABC, abstractmethod
from typing import Optional
import json


class ModelProvider(ABC):
    """
    Abstract base class. Every model backend implements exactly this interface.
    Pipeline stages import ModelProvider and call provider.complete().
    They never import provider-specific libraries directly.

    complete() contract:
    - system: the system prompt (role instructions)
    - user: the user message (data + task)
    - schema: if provided, the model MUST return valid JSON matching this dict structure.
              If the model does not support structured output natively,
              the provider appends "Respond ONLY with valid JSON. No markdown." to the system prompt.
    - Returns: a string. If schema was provided, caller parses it as JSON.
    """

    @abstractmethod
    def complete(
        self,
        system: str,
        user: str,
        schema: Optional[dict] = None,
        max_tokens: int = 2048,
        temperature: float = 0.3,
    ) -> str:
        pass

    def _json_instruction(self, schema: dict) -> str:
        """Appends JSON instruction to system prompt if provider needs it."""
        return (
            f"\n\nYou MUST respond with ONLY a valid JSON object. "
            f"No markdown, no explanation, no code blocks. "
            f"The JSON must have exactly these top-level keys: {list(schema.keys())}"
        )

    def stream_complete(
        self,
        system: str,
        user: str,
        schema: Optional[dict] = None,
        max_tokens: int = 2048,
        temperature: float = 0.3,
    ):
        """Yields text chunks. Default: yields full response as one chunk."""
        yield self.complete(system, user, schema, max_tokens, temperature)

    def parse_json_response(self, raw: str) -> dict:
        """
        Strips think blocks + markdown fences, then parses JSON.
        Falls back to regex extraction if direct parse fails.
        """
        import re
        text = raw.strip()

        # strip deepseek <think>...</think> blocks (handles multiline)
        text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()

        # strip markdown fences
        if text.startswith("```"):
            lines = text.split("\n")
            text = "\n".join(lines[1:-1]).strip()

        # direct parse
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # fallback: extract first {...} or [...] block
        m = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", text)
        if m:
            try:
                return json.loads(m.group(1))
            except json.JSONDecodeError:
                pass

        raise ValueError(
            f"Model returned invalid JSON.\nRaw output (first 500 chars):\n{raw[:500]}"
        )
