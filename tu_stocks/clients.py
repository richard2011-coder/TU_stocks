"""对接 TuShare 的客户端封装。"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable, Deque, Dict, Optional

import pandas as pd

from .config import DEFAULT_CONFIG, RateLimit

try:
    import tushare as ts
except ImportError as exc:  # pragma: no cover - library provided at runtime
    raise RuntimeError("tushare library is required to use TuShareClient") from exc


logger = logging.getLogger(__name__)


@dataclass(slots=True)
class _RetryState:
    attempts: int
    backoff_factor: float
    initial_delay: float
    max_backoff: float

    def sleep(self, attempt: int) -> None:
        delay = self.initial_delay * (self.backoff_factor ** (attempt - 1))
        delay = min(delay, self.max_backoff)
        logger.debug("Retrying in %.2f seconds", delay)
        time.sleep(delay)


class RateLimiter:
    """带滑动窗口与最小间隔控制的线程安全限流器。"""

    def __init__(self, limit: RateLimit) -> None:
        self.limit = limit
        self._lock = threading.Lock()
        self._calls: Deque[float] = deque()

    def acquire(self) -> None:
        while True:
            with self._lock:
                now = time.time()
                self._trim(now)
                sleep_for = self._required_sleep(now)
                if sleep_for <= 0:
                    self._calls.append(now)
                    return
            time.sleep(max(sleep_for, 0.01))

    def _trim(self, now: float) -> None:
        period = self.limit.period_seconds
        while self._calls and now - self._calls[0] >= period:
            self._calls.popleft()

    def _required_sleep(self, now: float) -> float:
        sleeps = []
        if self.limit.min_interval and self._calls:
            delta = now - self._calls[-1]
            sleeps.append(self.limit.min_interval - delta)
        if self.limit.calls and len(self._calls) >= self.limit.calls:
            delta = now - self._calls[0]
            sleeps.append(self.limit.period_seconds - delta)
        return max(sleeps, default=0.0)


class TuShareClient:
    """在 TuShare Pro 客户端外提供限流与重试逻辑的轻量封装。"""

    def __init__(
        self,
        token: Optional[str],
        rate_limit: Optional[RateLimit] = None,
        api_limits: Optional[Dict[str, RateLimit]] = None,
    ) -> None:
        self._token = token or os.getenv("TUSHARE_TOKEN")
        if not self._token:
            raise RuntimeError("TuShare token must be provided via config or TUSHARE_TOKEN")

        self._rate_limit = rate_limit or DEFAULT_CONFIG.rate_limit
        self._pro = ts.pro_api(self._token)
        self._limiters: Dict[str, RateLimiter] = {
            "__default__": RateLimiter(self._rate_limit)
        }
        self._api_limits = api_limits or DEFAULT_CONFIG.api_limits
        for api_name, limit in self._api_limits.items():
            self._limiters[api_name] = RateLimiter(limit)

    def _get_limiter(self, api_name: str) -> RateLimiter:
        return self._limiters.get(api_name, self._limiters["__default__"])

    @staticmethod
    def _is_rate_limit_error(exc: Exception) -> bool:
        message = str(exc).lower()
        keywords = ("频次", "rate limit", "超过限制", "too many requests", "429")
        return any(keyword in message for keyword in keywords)

    def call(self, api_name: str, **kwargs) -> pd.DataFrame:
        """调用 TuShare 接口并附带限流与重试处理。"""

        api: Callable[..., pd.DataFrame] = getattr(self._pro, api_name)
        limiter = self._get_limiter(api_name)
        retry_state = _RetryState(
            attempts=limiter.limit.retry_attempts,
            backoff_factor=limiter.limit.backoff_factor,
            initial_delay=limiter.limit.initial_delay,
            max_backoff=limiter.limit.max_backoff,
        )
        attempt = 1
        while True:
            try:
                limiter.acquire()
                logger.debug("Calling TuShare API %s with params %s", api_name, kwargs)
                result = api(**kwargs)
            except Exception as exc:  # noqa: BLE001 broad to capture API errors
                if attempt >= retry_state.attempts:
                    logger.exception(
                        "TuShare API %s failed after %s attempts", api_name, attempt
                    )
                    raise
                if self._is_rate_limit_error(exc):
                    cooldown = limiter.limit.cooldown_seconds
                    logger.warning(
                        "Rate limited on %s (attempt %s/%s); sleeping %.2f seconds",
                        api_name,
                        attempt,
                        retry_state.attempts,
                        cooldown,
                    )
                    time.sleep(cooldown)
                else:
                    logger.warning(
                        "TuShare API %s failed (attempt %s/%s): %s",
                        api_name,
                        attempt,
                        retry_state.attempts,
                        exc,
                    )
                    retry_state.sleep(attempt)
                attempt += 1
                continue
            break

        return result

