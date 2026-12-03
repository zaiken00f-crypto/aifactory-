"""Dramatiq broker and step dispatch.

The queue only delivers "run step <id>". All state lives in Postgres, so a lost or
duplicated message is harmless: the worker re-reads the step row and acts on its status.
"""

from __future__ import annotations

from collections.abc import Iterable
from functools import lru_cache

import dramatiq
from dramatiq.brokers.redis import RedisBroker

from clipforge_platform.settings import get_settings

QUEUES: tuple[str, ...] = ("io", "cpu", "llm", "render")

STEP_QUEUE: dict[str, str] = {
    "ingest": "io",
    "proxy": "cpu",
    "transcribe": "llm",
    "signals": "cpu",
    "understand": "llm",
    "rank": "llm",
    "edit": "cpu",
    "render": "render",
}


def actor_name(queue: str) -> str:
    return f"run_{queue}"


@lru_cache(maxsize=1)
def get_broker() -> dramatiq.Broker:
    broker = RedisBroker(url=get_settings().redis_url)  # type: ignore[no-untyped-call]
    dramatiq.set_broker(broker)
    return broker


def enqueue_step(step_id: str, step: str) -> None:
    queue = STEP_QUEUE[step]
    broker = get_broker()
    broker.declare_queue(queue)
    broker.enqueue(
        dramatiq.Message(
            queue_name=queue,
            actor_name=actor_name(queue),
            args=(step_id,),
            kwargs={},
            options={},
        )
    )


def dispatch(steps: Iterable[tuple[str, str]]) -> None:
    """Enqueue (step_id, step_name) pairs. Call after the transaction has committed."""
    for step_id, step in steps:
        enqueue_step(step_id, step)
