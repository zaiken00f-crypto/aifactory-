"""Claude via the official Anthropic SDK, with structured outputs and prompt caching."""

from __future__ import annotations

import json
from typing import Any

import anthropic

from clipforge_core.config import TaskModel
from clipforge_core.llm.base import LLMError, LLMRequest, LLMResult, Usage, strict_json_schema

# Models whose safety classifiers can decline a request; for these we opt into the
# server-side fallback so a decline is re-run on another model inside the same call.
_FALLBACK_MODELS = ("claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5")
_FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, client: anthropic.Anthropic | None = None) -> None:
        # Credentials are resolved by the SDK (ANTHROPIC_API_KEY or an `ant auth login` profile).
        self._client = client or anthropic.Anthropic()

    def complete(self, request: LLMRequest, cfg: TaskModel) -> LLMResult:
        content: list[dict[str, Any]] = []
        for block in request.blocks:
            item: dict[str, Any] = {"type": "text", "text": block.text}
            if block.cache:
                item["cache_control"] = {"type": "ephemeral"}
            content.append(item)

        output_config: dict[str, Any] = {
            "format": {"type": "json_schema", "schema": strict_json_schema(request.schema)}
        }
        if cfg.effort:
            output_config["effort"] = cfg.effort

        kwargs: dict[str, Any] = {
            "model": cfg.model,
            "max_tokens": cfg.max_output_tokens,
            "system": request.system,
            "messages": [{"role": "user", "content": content}],
            "output_config": output_config,
        }
        # Streaming keeps long generations clear of HTTP timeouts.
        if cfg.model.startswith(_FALLBACK_MODELS):
            with self._client.beta.messages.stream(
                **kwargs, betas=[_FALLBACK_BETA], fallbacks="default"
            ) as beta_stream:
                message: Any = beta_stream.get_final_message()
        else:
            with self._client.messages.stream(**kwargs) as stream:
                message = stream.get_final_message()

        if message.stop_reason == "refusal":
            raise LLMError(f"{cfg.model} declined the request")
        if message.stop_reason == "max_tokens":
            raise LLMError(
                f"{cfg.model} hit max_output_tokens={cfg.max_output_tokens}; raise it in models.yaml"
            )
        text = next((b.text for b in message.content if b.type == "text"), None)
        if text is None:
            raise LLMError(f"{cfg.model} returned no text block")
        try:
            parsed = request.schema.model_validate(json.loads(text))
        except ValueError as exc:
            raise LLMError(f"{cfg.model} returned JSON that does not match the schema: {exc}") from exc

        u = message.usage
        usage = Usage(
            input_tokens=u.input_tokens or 0,
            output_tokens=u.output_tokens or 0,
            cache_read_tokens=getattr(u, "cache_read_input_tokens", 0) or 0,
            cache_write_tokens=getattr(u, "cache_creation_input_tokens", 0) or 0,
        )
        return LLMResult(parsed=parsed, usage=usage, provider=self.name, model=message.model)
