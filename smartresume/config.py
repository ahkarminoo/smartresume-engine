from __future__ import annotations
from pydantic import BaseModel
from typing import Optional, Literal
from .providers.base import ModelProvider


class PipelineConfig(BaseModel):
    """
    Loaded from config.toml or passed programmatically.
    Single model handles all stages — simpler, faster, more coherent.
    """
    provider: Literal["ollama", "openai", "anthropic"] = "ollama"
    model: str = "qwen2.5:7b"

    # Provider connection settings
    ollama_base_url: str = "http://localhost:11434"
    openai_api_key: Optional[str] = None
    openai_base_url: str = "https://api.openai.com/v1"
    anthropic_api_key: Optional[str] = None

    # Pipeline settings
    ocr_backend: Literal["pymupdf", "tesseract", "auto"] = "auto"
    review_mode: bool = False
    output_format: Literal["pdf", "docx", "both"] = "both"
    output_dir: str = "./output"
    template: Literal["classic", "modern", "minimal"] = "classic"
    cover_letter: bool = False

    def make_provider(self) -> ModelProvider:
        if self.provider == "ollama":
            from .providers.ollama import OllamaProvider
            return OllamaProvider(model=self.model, base_url=self.ollama_base_url)
        elif self.provider == "openai":
            from .providers.openai import OpenAIProvider
            return OpenAIProvider(model=self.model, api_key=self.openai_api_key,
                                  base_url=self.openai_base_url)
        elif self.provider == "anthropic":
            from .providers.anthropic import AnthropicProvider
            return AnthropicProvider(model=self.model, api_key=self.anthropic_api_key)
        else:
            raise ValueError(f"Unknown provider: {self.provider}")
