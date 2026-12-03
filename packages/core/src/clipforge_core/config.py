"""Typed access to the YAML files in ``config/``."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from clipforge_core.selection import DEFAULT_WEIGHTS


class TaskModel(BaseModel):
    model_config = ConfigDict(extra="allow")

    provider: str
    model: str
    max_output_tokens: int = 8000
    max_input_tokens: int = 90000
    effort: str | None = None
    shortlist: int = 14
    language: str | None = None
    secondary_languages: list[str] = Field(default_factory=list)
    diarize: bool = True


class ModelsConfig(BaseModel):
    tasks: dict[str, TaskModel]
    fallbacks: dict[str, TaskModel] = Field(default_factory=dict)


class LlmRate(BaseModel):
    input: float
    output: float
    cache_read: float | None = None
    cache_write: float | None = None


class LlmPrice(LlmRate):
    long_prompt_threshold: int | None = None
    long_prompt: LlmRate | None = None


class SttPrice(BaseModel):
    per_hour: float


class PricingConfig(BaseModel):
    verified_at: str = ""
    llm: dict[str, LlmPrice] = Field(default_factory=dict)
    stt: dict[str, SttPrice] = Field(default_factory=dict)


class ClipPolicy(BaseModel):
    min_seconds: float = 15
    max_seconds: float = 90
    target_min_seconds: float = 20
    target_max_seconds: float = 60


class PlatformsConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    clip: ClipPolicy = Field(default_factory=ClipPolicy)
    weights: dict[str, float] = Field(default_factory=lambda: dict(DEFAULT_WEIGHTS))


class BudgetsConfig(BaseModel):
    per_video: float = 3.0
    per_call: float = 2.0


class AppConfig(BaseModel):
    models: ModelsConfig
    pricing: PricingConfig
    platforms: PlatformsConfig
    budgets: BudgetsConfig


def _read(path: Path) -> dict[str, object]:
    with path.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a mapping")
    return data


@lru_cache(maxsize=4)
def load_config(config_dir: str) -> AppConfig:
    root = Path(config_dir)
    return AppConfig(
        models=ModelsConfig.model_validate(_read(root / "models.yaml")),
        pricing=PricingConfig.model_validate(_read(root / "pricing.yaml")),
        platforms=PlatformsConfig.model_validate(_read(root / "platforms.yaml")),
        budgets=BudgetsConfig.model_validate(_read(root / "budgets.yaml")),
    )
