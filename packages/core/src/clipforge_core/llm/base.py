"""Provider-neutral request/response types for structured LLM calls."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic import BaseModel

from clipforge_core.config import TaskModel


@dataclass(frozen=True)
class Block:
    """A piece of user content. ``cache=True`` marks the end of a reusable prefix."""

    text: str
    cache: bool = False


@dataclass(frozen=True)
class LLMRequest:
    system: str
    blocks: tuple[Block, ...]
    schema: type[BaseModel]

    @property
    def prompt_text(self) -> str:
        return "\n\n".join(b.text for b in self.blocks)


@dataclass
class Usage:
    input_tokens: int = 0  # uncached prompt tokens
    output_tokens: int = 0  # includes thinking tokens where the provider bills them as output
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0

    @property
    def prompt_tokens(self) -> int:
        return self.input_tokens + self.cache_read_tokens + self.cache_write_tokens


@dataclass
class LLMResult:
    parsed: BaseModel
    usage: Usage
    provider: str
    model: str  # model that actually served the request
    extra: dict[str, Any] = field(default_factory=dict)


class LLMError(RuntimeError):
    """The provider answered but the result is unusable (refusal, truncation, bad JSON)."""


class LLMProvider(Protocol):
    name: str

    def complete(self, request: LLMRequest, cfg: TaskModel) -> LLMResult: ...


def strict_json_schema(model: type[BaseModel]) -> dict[str, Any]:
    """Pydantic schema -> the strict subset accepted by structured-output APIs.

    Inlines ``$ref``s, makes every property required, forbids extra properties and drops
    keywords that providers reject (titles, defaults, numeric and length constraints).
    """
    schema = model.model_json_schema()
    defs: dict[str, Any] = schema.get("$defs", {})
    drop = {
        "title",
        "default",
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "exclusiveMaximum",
        "minLength",
        "maxLength",
        "minItems",
        "maxItems",
        "pattern",
        "format",
        "$defs",
    }

    def walk(node: Any) -> Any:
        if isinstance(node, list):
            return [walk(item) for item in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            return walk(defs[node["$ref"].split("/")[-1]])
        out = {k: walk(v) for k, v in node.items() if k not in drop}
        if out.get("type") == "object" and "properties" in out:
            out["required"] = list(out["properties"].keys())
            out["additionalProperties"] = False
        return out

    result = walk(schema)
    assert isinstance(result, dict)
    return result
