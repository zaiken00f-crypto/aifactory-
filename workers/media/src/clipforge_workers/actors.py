"""Dramatiq entry point: ``dramatiq clipforge_workers.actors -Q io cpu llm render``.

One actor per queue so each queue can be scaled and rate-limited separately (the render
worker runs with a single process so exports never starve the lighter steps).
"""

from __future__ import annotations

import logging

import dramatiq
import structlog

from clipforge_platform.queue import actor_name, get_broker
from clipforge_workers import runner
from clipforge_workers.steps import analysis, clip, ingest, proxy  # noqa: F401  (register handlers)

structlog.configure(
    processors=[
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.format_exc_info,
        structlog.processors.JSONRenderer(),
    ],
    wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
)

broker = get_broker()

# Steps record their own failures in Postgres and are retried from the UI, so the queue
# must not retry on its own: a second automatic attempt could double a paid model call.
_TIME_LIMIT_MS = 6 * 60 * 60 * 1000


@dramatiq.actor(queue_name="io", actor_name=actor_name("io"), max_retries=0, time_limit=_TIME_LIMIT_MS)
def run_io(step_id: str) -> None:
    runner.run_step(step_id)


@dramatiq.actor(queue_name="cpu", actor_name=actor_name("cpu"), max_retries=0, time_limit=_TIME_LIMIT_MS)
def run_cpu(step_id: str) -> None:
    runner.run_step(step_id)


@dramatiq.actor(queue_name="llm", actor_name=actor_name("llm"), max_retries=0, time_limit=_TIME_LIMIT_MS)
def run_llm(step_id: str) -> None:
    runner.run_step(step_id)


@dramatiq.actor(
    queue_name="render", actor_name=actor_name("render"), max_retries=0, time_limit=_TIME_LIMIT_MS
)
def run_render(step_id: str) -> None:
    runner.run_step(step_id)
