import json
from typing import Any, Optional

import redis

from app.config import settings

# decode_responses + short timeouts so a missing Redis server fails fast
# instead of hanging requests. All helpers below catch connection errors so
# the app works fully (minus caching) with no Redis running at all.
redis_client = redis.from_url(
    settings.REDIS_URL,
    decode_responses=True,
    socket_connect_timeout=1,
    socket_timeout=1,
)

_redis_available = True


def cache_set(key: str, value: Any, ttl_seconds: int = 300) -> None:
    global _redis_available
    try:
        redis_client.set(key, json.dumps(value, default=str), ex=ttl_seconds)
        _redis_available = True
    except redis.exceptions.RedisError:
        _redis_available = False


def cache_get(key: str) -> Optional[Any]:
    global _redis_available
    try:
        raw = redis_client.get(key)
        _redis_available = True
        return json.loads(raw) if raw else None
    except redis.exceptions.RedisError:
        _redis_available = False
        return None


def cache_delete(*keys: str) -> None:
    if not keys:
        return
    try:
        redis_client.delete(*keys)
    except redis.exceptions.RedisError:
        pass


def cache_delete_pattern(pattern: str) -> None:
    try:
        for key in redis_client.scan_iter(match=pattern):
            redis_client.delete(key)
    except redis.exceptions.RedisError:
        pass
