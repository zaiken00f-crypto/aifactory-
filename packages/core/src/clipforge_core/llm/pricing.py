"""Cost calculation from recorded usage and the price table in ``config/pricing.yaml``."""

from __future__ import annotations

from clipforge_core.config import LlmRate, PricingConfig
from clipforge_core.llm.base import Usage


class UnknownPrice(KeyError):
    """A model is used that has no entry in pricing.yaml; refuse to guess its cost."""


def _rate(pricing: PricingConfig, model: str, prompt_tokens: int) -> LlmRate:
    price = pricing.llm.get(model)
    if price is None:
        raise UnknownPrice(f"no price for model '{model}' in config/pricing.yaml")
    if (
        price.long_prompt is not None
        and price.long_prompt_threshold is not None
        and prompt_tokens > price.long_prompt_threshold
    ):
        return price.long_prompt
    return price


def llm_cost(pricing: PricingConfig, model: str, usage: Usage) -> float:
    rate = _rate(pricing, model, usage.prompt_tokens)
    cache_read = rate.cache_read if rate.cache_read is not None else rate.input
    cache_write = rate.cache_write if rate.cache_write is not None else rate.input
    total = (
        usage.input_tokens * rate.input
        + usage.output_tokens * rate.output
        + usage.cache_read_tokens * cache_read
        + usage.cache_write_tokens * cache_write
    )
    return total / 1_000_000


def estimate_llm_cost(
    pricing: PricingConfig, model: str, prompt_tokens: int, max_output_tokens: int
) -> float:
    """Upper bound used for the pre-call budget check: full-price input, full output cap."""
    return llm_cost(
        pricing, model, Usage(input_tokens=prompt_tokens, output_tokens=max_output_tokens)
    )


def stt_cost(pricing: PricingConfig, model: str, audio_seconds: float) -> float:
    price = pricing.stt.get(model)
    if price is None:
        raise UnknownPrice(f"no price for STT model '{model}' in config/pricing.yaml")
    return price.per_hour * audio_seconds / 3600
