"""Gemini through Google's OpenAI-compatible endpoint."""

from __future__ import annotations

from .base import Capabilities
from .openai_compatible import OpenAICompatibleProvider

DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"


class GeminiProvider(OpenAICompatibleProvider):
    name = "gemini"

    def __init__(self, model: str, *, base_url: str = DEFAULT_BASE_URL, **kwargs):
        super().__init__(model, base_url=base_url, **kwargs)

    def capabilities(self) -> Capabilities:
        # Family-level table; context size differs per model and is not guessed.
        return Capabilities(json_mode=self._json_mode, tool_use=True, vision=True, streaming=True)
