from __future__ import annotations
from typing import Optional
import httpx
import json
import os
from .base import ModelProvider


class OpenAIProvider(ModelProvider):
    """
    Calls the OpenAI API (or any OpenAI-compatible API like Together, Groq, etc.)
    Set OPENAI_API_KEY in environment.
    For compatible APIs, set base_url to their endpoint.

    model: "gpt-4o-mini", "gpt-4o", "gpt-3.5-turbo", etc.
    """

    def __init__(
        self,
        model: str = "gpt-4o-mini",
        api_key: Optional[str] = None,
        base_url: str = "https://api.openai.com/v1",
    ):
        self.model = model
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY", "")
        self.base_url = base_url.rstrip("/")

    def complete(
        self,
        system: str,
        user: str,
        schema: Optional[dict] = None,
        max_tokens: int = 2048,
        temperature: float = 0.3,
    ) -> str:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        payload: dict = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }

        if schema:
            payload["response_format"] = {"type": "json_object"}
            payload["messages"][0]["content"] += self._json_instruction(schema)

        with httpx.Client(timeout=60.0) as client:
            resp = client.post(f"{self.base_url}/chat/completions", headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"]
