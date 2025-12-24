"""对接 TuShare 的客户端封装。

提供限流与重试逻辑，限流配置从 Schema 自动获取。
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable, Deque, Dict, Optional

import pandas as pd

from .api.schemas import RateLimitConfig, DEFAULT_RATE_LIMIT
from .api.registry import get_rate_limit_config

try:
    import tushare as ts
except ImportError as exc:
    raise RuntimeError("tushare library is required to use TuShareClient") from exc


logger = logging.getLogger(__name__)


@dataclass(slots=True)
class _RetryState:
    """重试状态管理。"""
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

    def __init__(self, config: RateLimitConfig) -> None:
        self.config = config
        self._lock = threading.Lock()
        self._calls: Deque[float] = deque()

    def acquire(self) -> None:
        """获取调用许可，必要时阻塞等待。"""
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
        """清理过期的调用记录。"""
        period = 60.0  # 1 分钟窗口
        while self._calls and now - self._calls[0] >= period:
            self._calls.popleft()

    def _required_sleep(self, now: float) -> float:
        """计算需要等待的时间。"""
        sleeps = []
        
        # 检查最小间隔
        if self.config.min_interval and self._calls:
            delta = now - self._calls[-1]
            sleeps.append(self.config.min_interval - delta)
        
        # 检查每分钟调用次数
        if self.config.calls_per_minute and len(self._calls) >= self.config.calls_per_minute:
            delta = now - self._calls[0]
            sleeps.append(60.0 - delta)
        
        return max(sleeps, default=0.0)


class TuShareClient:
    """TuShare Pro 客户端封装，提供限流与重试逻辑。
    
    限流配置自动从 Schema 获取，也可以通过构造函数覆盖。
    """

    def __init__(
        self,
        token: Optional[str] = None,
        default_rate_limit: Optional[RateLimitConfig] = None,
    ) -> None:
        """初始化客户端。
        
        Args:
            token: TuShare API token，也可通过环境变量 TUSHARE_TOKEN 提供
            default_rate_limit: 默认限流配置，用于未定义 Schema 的接口
        """
        self._token = token or os.getenv("TUSHARE_TOKEN")
        if not self._token:
            raise RuntimeError("TuShare token must be provided via argument or TUSHARE_TOKEN env")

        self._default_rate_limit = default_rate_limit or DEFAULT_RATE_LIMIT
        self._pro = ts.pro_api(self._token)
        
        # 限流器缓存（按 API 名称）
        self._limiters: Dict[str, RateLimiter] = {}
        self._limiter_lock = threading.Lock()

    def _get_limiter(self, api_name: str) -> RateLimiter:
        """获取或创建指定 API 的限流器。"""
        with self._limiter_lock:
            if api_name not in self._limiters:
                # 尝试从 Schema 获取限流配置
                config = get_rate_limit_config(api_name)
                if config is None:
                    config = self._default_rate_limit
                self._limiters[api_name] = RateLimiter(config)
            return self._limiters[api_name]

    @staticmethod
    def _is_rate_limit_error(exc: Exception) -> bool:
        """判断是否为限流错误。"""
        message = str(exc).lower()
        keywords = ("频次", "rate limit", "超过限制", "too many requests", "429")
        return any(keyword in message for keyword in keywords)

    def call(self, api_name: str, **kwargs) -> pd.DataFrame:
        """调用 TuShare 接口。
        
        Args:
            api_name: 接口名称
            **kwargs: 接口参数
            
        Returns:
            接口返回的 DataFrame
        """
        api: Callable[..., pd.DataFrame] = getattr(self._pro, api_name)
        limiter = self._get_limiter(api_name)
        
        retry_state = _RetryState(
            attempts=limiter.config.retry_attempts,
            backoff_factor=limiter.config.backoff_factor,
            initial_delay=limiter.config.initial_delay,
            max_backoff=limiter.config.max_backoff,
        )
        
        attempt = 1
        while True:
            try:
                limiter.acquire()
                logger.debug("Calling TuShare API %s with params %s", api_name, kwargs)
                result = api(**kwargs)
            except Exception as exc:
                if attempt >= retry_state.attempts:
                    logger.exception(
                        "TuShare API %s failed after %s attempts", api_name, attempt
                    )
                    raise
                
                if self._is_rate_limit_error(exc):
                    cooldown = limiter.config.cooldown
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
