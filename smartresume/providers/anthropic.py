from __future__ import annotations
from typing import Optional
import httpx
import os
from .base import ModelProvider


class AnthropicProvider(ModelProvider):
    """
    Calls the Anthropic API.
    Set ANTHROPIC_API_KEY in environment.
    model: "claude-haiku-4-5-20251001" (fast/cheap), "claude-sonnet-4-6" (best)
    """

    def __init__(
        self,
        model: str = "claude-haiku-4-5-20251001",
        api_key: Optional[str] = None,
    ):
        self.model = model
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY", "")

    def complete(
        self,
        system: str,
        user: str,
        schema: Optional[dict] = None,
        max_tokens: int = 2048,
        temperature: float = 0.3,
    ) -> str:
        sys_prompt = system
        if schema:
            sys_prompt += self._json_instruction(schema)

        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }

        payload = {
            "model": self.model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "system": sys_prompt,
            "messages": [{"role": "user", "content": user}],
        }

        with httpx.Client(timeout=60.0) as client:
            resp = client.post("https://api.anthropic.com/v1/messages", headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            return data["content"][0]["text"]
