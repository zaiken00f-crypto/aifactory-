"""Progress events over Redis pub/sub. Workers publish; the API relays them as SSE."""

from __future__ import annotations

import contextlib
import json
from functools import lru_cache
from typing import Any

import redis

from clipforge_platform.settings import get_settings

CHANNEL = "clipforge:events"


@lru_cache(maxsize=1)
def _client() -> redis.Redis:
    return redis.Redis.from_url(get_settings().redis_url)


def publish(event: str, **data: Any) -> None:
    """Best effort: a lost event only delays the UI until its next refetch."""
    with contextlib.suppress(redis.RedisError):
        _client().publish(CHANNEL, json.dumps({"event": event, **data}, default=str))
