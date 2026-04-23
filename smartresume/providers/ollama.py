from __future__ import annotations
from typing import Optional
import httpx
import json
from .base import ModelProvider


class OllamaProvider(ModelProvider):
    """
    Calls a locally running Ollama instance.
    Install Ollama: https://ollama.ai
    Pull a model: ollama pull qwen2.5:1.5b

    base_url: default "http://localhost:11434"
    model: any model name available in your Ollama instance
    """

    def __init__(self, model: str = "qwen2.5:7b", base_url: str = "http://localhost:11434"):
        self.model = model
        self.base_url = base_url.rstrip("/")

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

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user},
            ],
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
                "num_ctx": 8192,
                "repeat_penalty": 1.1,
                "num_gpu": -1,   # offload all layers to GPU; 0 = CPU only
            },
        }

        if schema:
            payload["format"] = "json"

        with httpx.Client(timeout=300.0) as client:
            resp = client.post(f"{self.base_url}/api/chat", json=payload)
            resp.raise_for_status()
            data = resp.json()
            return data["message"]["content"]

    def stream_complete(
        self,
        system: str,
        user: str,
        schema: Optional[dict] = None,
        max_tokens: int = 2048,
        temperature: float = 0.3,
    ):
        """Yields text chunks as the model generates them."""
        sys_prompt = system
        if schema:
            sys_prompt += self._json_instruction(schema)

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user},
            ],
            "stream": True,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
                "num_ctx": 8192,
                "repeat_penalty": 1.1,
                "num_gpu": -1,
            },
        }
        if schema:
            payload["format"] = "json"

        with httpx.Client(timeout=300.0) as client:
            with client.stream("POST", f"{self.base_url}/api/chat", json=payload) as resp:
                resp.raise_for_status()
                for line in resp.iter_lines():
                    if not line:
                        continue
                    try:
                        data = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    chunk = data.get("message", {}).get("content", "")
                    if chunk:
                        yield chunk
                    if data.get("done"):
                        return
