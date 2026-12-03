"""Single entry point for LLM calls: model from config, budget before, accounting after."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

from clipforge_core.config import AppConfig, TaskModel
from clipforge_core.llm.base import LLMError, LLMProvider, LLMRequest, LLMResult
from clipforge_core.llm.pricing import estimate_llm_cost, llm_cost
from clipforge_core.transcript.compress import estimate_tokens


class BudgetExceeded(RuntimeError):
    pass


@dataclass(frozen=True)
class CallRecord:
    task: str
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    audio_seconds: float
    cost_usd: float
    duration_ms: int
    ok: bool
    error: str | None = None


Recorder = Callable[[CallRecord], None]
BudgetCheck = Callable[[float], None]  # receives the estimated cost; raises BudgetExceeded


def make_provider(name: str) -> LLMProvider:
    """Construct a provider lazily so unused SDKs need no credentials."""
    if name == "anthropic":
        from clipforge_core.llm.anthropic_provider import AnthropicProvider

        return AnthropicProvider()
    if name == "gemini":
        from clipforge_core.llm.gemini_provider import GeminiProvider

        return GeminiProvider()
    if name == "fake":
        from clipforge_core.llm.fake_provider import FakeProvider

        return FakeProvider()
    raise ValueError(f"unknown LLM provider '{name}'")


class ModelRouter:
    def __init__(
        self,
        config: AppConfig,
        *,
        record: Recorder,
        check_budget: BudgetCheck,
        provider_factory: Callable[[str], LLMProvider] = make_provider,
    ) -> None:
        self._config = config
        self._record = record
        self._check_budget = check_budget
        self._factory = provider_factory
        self._providers: dict[str, LLMProvider] = {}

    def task(self, task: str) -> TaskModel:
        return self._config.models.tasks[task]

    def complete(self, task: str, request: LLMRequest) -> LLMResult:
        primary = self._config.models.tasks[task]
        fallback = self._config.models.fallbacks.get(task)
        try:
            return self._call(task, primary, request)
        except BudgetExceeded:
            raise
        except Exception:
            if fallback is None:
                raise
            return self._call(task, fallback, request)

    def _call(self, task: str, cfg: TaskModel, request: LLMRequest) -> LLMResult:
        prompt_tokens = estimate_tokens(request.system) + estimate_tokens(request.prompt_text)
        estimate = estimate_llm_cost(self._config.pricing, cfg.model, prompt_tokens, cfg.max_output_tokens)
        if estimate > self._config.budgets.per_call:
            raise BudgetExceeded(
                f"{task}: estimated ${estimate:.2f} exceeds per_call limit "
                f"${self._config.budgets.per_call:.2f}"
            )
        self._check_budget(estimate)

        provider = self._providers.get(cfg.provider)
        if provider is None:
            provider = self._providers[cfg.provider] = self._factory(cfg.provider)

        started = time.monotonic()
        try:
            result = provider.complete(request, cfg)
        except Exception as exc:
            self._record(
                CallRecord(
                    task=task,
                    provider=cfg.provider,
                    model=cfg.model,
                    input_tokens=0,
                    output_tokens=0,
                    cache_read_tokens=0,
                    cache_write_tokens=0,
                    audio_seconds=0.0,
                    cost_usd=0.0,
                    duration_ms=int((time.monotonic() - started) * 1000),
                    ok=False,
                    error=f"{type(exc).__name__}: {exc}"[:500],
                )
            )
            if isinstance(exc, LLMError):
                raise
            raise LLMError(f"{cfg.provider}/{cfg.model} call failed: {exc}") from exc

        # Price by the configured model: a server-side fallback may report another id.
        price_model = result.model if result.model in self._config.pricing.llm else cfg.model
        cost = llm_cost(self._config.pricing, price_model, result.usage)
        self._record(
            CallRecord(
                task=task,
                provider=result.provider,
                model=result.model,
                input_tokens=result.usage.input_tokens,
                output_tokens=result.usage.output_tokens,
                cache_read_tokens=result.usage.cache_read_tokens,
                cache_write_tokens=result.usage.cache_write_tokens,
                audio_seconds=0.0,
                cost_usd=cost,
                duration_ms=int((time.monotonic() - started) * 1000),
                ok=True,
            )
        )
        return result
