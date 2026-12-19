"""Нереляционный слой кеширования и фоновой очереди задач (Redis + RQ с fallback)."""

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Optional

from app.config import REDIS_URL

logger = logging.getLogger(__name__)

_local_cache: dict[str, str] = {}
_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="fs-eco-bg")


class QueueBackend:
    """Адаптер к Redis и RQ с автоматическим переключением на локальный режим."""

    def __init__(self, redis_url: str = REDIS_URL):
        self.redis_url = redis_url
        self._redis = None
        self._rq_queue = None
        self.mode = "local-fallback"
        self._connect()

    def _connect(self):
        try:
            import redis
            from rq import Queue

            client = redis.from_url(self.redis_url, socket_connect_timeout=0.5, socket_timeout=0.5)
            client.ping()
            self._redis = client
            self._rq_queue = Queue("benchmarks", connection=client)
            self.mode = "redis+rq"
        except Exception:
            self._redis = None
            self._rq_queue = None
            self.mode = "local-fallback"

    def cache_get(self, key: str) -> Optional[Any]:
        try:
            if self._redis is not None:
                raw = self._redis.get(key)
                return json.loads(raw) if raw else None
        except Exception:
            pass
        raw = _local_cache.get(key)
        return json.loads(raw) if raw else None

    def cache_set(self, key: str, value: Any, ttl_seconds: int = 300) -> None:
        encoded = json.dumps(value, ensure_ascii=False, default=str)
        try:
            if self._redis is not None:
                self._redis.setex(key, ttl_seconds, encoded)
                return
        except Exception:
            pass
        _local_cache[key] = encoded

    def cache_delete(self, key: str) -> None:
        try:
            if self._redis is not None:
                self._redis.delete(key)
        except Exception:
            pass
        _local_cache.pop(key, None)

    def enqueue(self, func: Callable, *args, sync: bool = False, **kwargs) -> str:
        if sync:
            func(*args, **kwargs)
            return "sync-done"
        if self._rq_queue is not None:
            try:
                job = self._rq_queue.enqueue(func, *args, **kwargs)
                return str(job.id)
            except Exception as exc:
                logger.warning("RQ enqueue failed, fallback to local executor: %s", exc)
        _executor.submit(func, *args, **kwargs)
        return "local-async"


queue_backend = QueueBackend()
