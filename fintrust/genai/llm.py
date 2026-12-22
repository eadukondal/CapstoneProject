"""LLM abstraction for the GenAI knowledge layer.

Provider selection is via ``FINTRUST_LLM_PROVIDER``:
  * ``heuristic`` (default) — fully offline, deterministic extraction
    helpers so the system is testable without credentials.
  * ``gemini`` — Google Gemini via google-genai (requires
    ``GOOGLE_API_KEY``); used for free-form tasks like summarisation.

Structured extraction is always validated against the Pydantic schema;
any malformed model output falls back to the deterministic extractor.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional

from .. import config


@dataclass
class LLMResult:
    text: str
    provider: str
    model: str


class _HeuristicLLM:
    """Offline stand-in used for development and CI determinism."""

    name = "heuristic"
    model = "deterministic-fallback-v1"

    def complete(self, system: str, prompt: str) -> LLMResult:
        # The heuristic provider only supports the summarisation slot;
        # structured extraction is handled directly by intake.py.
        first = prompt.strip().splitlines()[0][:280] if prompt.strip() else ""
        return LLMResult(text=first, provider=self.name, model=self.model)


class _GeminiLLM:
    name = "gemini"

    def __init__(self) -> None:
        from google import genai  # provided by google-adk dependency

        self._client = genai.Client(api_key=os.environ["GOOGLE_API_KEY"])
        self.model = config.GEMINI_MODEL

    def complete(self, system: str, prompt: str) -> LLMResult:
        resp = self._client.models.generate_content(
            model=self.model,
            contents=prompt,
            config={"system_instruction": system, "temperature": 0.0},
        )
        return LLMResult(text=resp.text or "", provider=self.name,
                         model=self.model)


_LLM: Optional[object] = None


def get_llm():
    """Return the configured LLM provider (cached singleton)."""
    global _LLM
    if _LLM is not None:
        return _LLM
    if config.LLM_PROVIDER == "gemini" and os.getenv("GOOGLE_API_KEY"):
        try:
            _LLM = _GeminiLLM()
            return _LLM
        except Exception:
            pass  # fall back to offline provider
    _LLM = _HeuristicLLM()
    return _LLM


def reset_llm() -> None:
    """Test hook."""
    global _LLM
    _LLM = None
