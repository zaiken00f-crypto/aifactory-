"""Model-spend accounting: every call becomes a ``model_calls`` row; budgets are checked first."""

from __future__ import annotations

from sqlalchemy import func, select

from clipforge_core.config import AppConfig, load_config
from clipforge_core.llm.pricing import stt_cost
from clipforge_core.llm.router import BudgetExceeded, CallRecord, ModelRouter
from clipforge_platform.db import session_scope
from clipforge_platform.models import ModelCall, PipelineStep, Video, new_id
from clipforge_platform.settings import get_settings


def get_config() -> AppConfig:
    return load_config(str(get_settings().config_dir))


def video_spend(video_id: str) -> float:
    with session_scope() as session:
        total = session.scalar(
            select(func.coalesce(func.sum(ModelCall.cost_usd), 0.0)).where(ModelCall.video_id == video_id)
        )
        return float(total or 0.0)


def video_budget(video_id: str) -> float:
    with session_scope() as session:
        video = session.get(Video, video_id)
        override = video.budget_usd if video else None
    return override if override is not None else get_config().budgets.per_video


def check_video_budget(video_id: str, estimate: float) -> None:
    spent, limit = video_spend(video_id), video_budget(video_id)
    if spent + estimate > limit:
        raise BudgetExceeded(
            f"video budget ${limit:.2f} would be exceeded: spent ${spent:.2f}, "
            f"next call estimated at up to ${estimate:.2f}. Raise the limit and retry the step."
        )


def record_call(video_id: str, step_id: str, step: str, record: CallRecord) -> None:
    with session_scope() as session:
        session.add(
            ModelCall(
                id=new_id(),
                video_id=video_id,
                step_id=step_id,
                step=step,
                task=record.task,
                provider=record.provider,
                model=record.model,
                input_tokens=record.input_tokens,
                output_tokens=record.output_tokens,
                cache_read_tokens=record.cache_read_tokens,
                cache_write_tokens=record.cache_write_tokens,
                audio_seconds=record.audio_seconds,
                cost_usd=record.cost_usd,
                duration_ms=record.duration_ms,
                ok=record.ok,
                error=record.error,
            )
        )
        row = session.get(PipelineStep, step_id)
        if row is not None:
            row.cost_usd = (row.cost_usd or 0.0) + record.cost_usd


def make_router(video_id: str, step_id: str, step: str) -> ModelRouter:
    return ModelRouter(
        get_config(),
        record=lambda rec: record_call(video_id, step_id, step, rec),
        check_budget=lambda estimate: check_video_budget(video_id, estimate),
    )


def estimate_stt(model: str, audio_seconds: float) -> float:
    return stt_cost(get_config().pricing, model, audio_seconds)
