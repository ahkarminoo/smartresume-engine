from __future__ import annotations
from pydantic import BaseModel
from typing import Optional, Literal
from .providers.base import ModelProvider


class PipelineConfig(BaseModel):
    """
    Loaded from config.toml or passed programmatically.
    Controls which provider and models are used for each stage.
    """
    provider: Literal["ollama", "openai", "anthropic", "llamacpp"] = "ollama"

    # Model names for each stage (can use different models per stage)
    parse_model: str = "qwen2.5:1.5b"
    analyse_model: str = "qwen2.5:1.5b"
    build_model: str = "deepseek-r1:1.5b"

    # Provider settings
    ollama_base_url: str = "http://localhost:11434"
    openai_api_key: Optional[str] = None
    openai_base_url: str = "https://api.openai.com/v1"
    anthropic_api_key: Optional[str] = None

    # Pipeline settings
    ocr_backend: Literal["pymupdf", "tesseract", "auto"] = "auto"
    review_mode: bool = False
    output_format: Literal["pdf", "docx", "both"] = "docx"
    output_dir: str = "./output"

    def make_provider(self, model: str) -> ModelProvider:
        if self.provider == "ollama":
            from .providers.ollama import OllamaProvider
            return OllamaProvider(model=model, base_url=self.ollama_base_url)
        elif self.provider == "openai":
            from .providers.openai import OpenAIProvider
            return OpenAIProvider(model=model, api_key=self.openai_api_key,
                                  base_url=self.openai_base_url)
        elif self.provider == "anthropic":
            from .providers.anthropic import AnthropicProvider
            return AnthropicProvider(model=model, api_key=self.anthropic_api_key)
        else:
            raise ValueError(f"Unknown provider: {self.provider}")
