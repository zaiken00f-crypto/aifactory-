"""Gemini via the google-genai SDK (``generate_content`` with a JSON schema)."""

from __future__ import annotations

import json

from google import genai
from google.genai import types

from clipforge_core.config import TaskModel
from clipforge_core.llm.base import LLMError, LLMRequest, LLMResult, Usage, strict_json_schema


class GeminiProvider:
    name = "gemini"

    def __init__(self, client: genai.Client | None = None) -> None:
        self._client = client or genai.Client()  # reads GEMINI_API_KEY

    def complete(self, request: LLMRequest, cfg: TaskModel) -> LLMResult:
        # Gemini caches repeated prefixes implicitly, so cache markers need no translation;
        # block order (stable context first) is what makes the prefix reusable.
        response = self._client.models.generate_content(
            model=cfg.model,
            contents=[b.text for b in request.blocks],
            config=types.GenerateContentConfig(
                system_instruction=request.system,
                response_mime_type="application/json",
                response_json_schema=strict_json_schema(request.schema),
                max_output_tokens=cfg.max_output_tokens,
                thinking_config=types.ThinkingConfig(thinking_level=cfg.effort or "minimal"),
            ),
        )
        text = response.text
        if not text:
            raise LLMError(f"{cfg.model} returned an empty response")
        try:
            parsed = request.schema.model_validate(json.loads(text))
        except ValueError as exc:
            raise LLMError(f"{cfg.model} returned JSON that does not match the schema: {exc}") from exc

        meta = response.usage_metadata
        prompt = (meta.prompt_token_count or 0) if meta else 0
        cached = (meta.cached_content_token_count or 0) if meta else 0
        output = ((meta.candidates_token_count or 0) + (meta.thoughts_token_count or 0)) if meta else 0
        usage = Usage(
            input_tokens=max(0, prompt - cached), output_tokens=output, cache_read_tokens=cached
        )
        return LLMResult(parsed=parsed, usage=usage, provider=self.name, model=cfg.model)
