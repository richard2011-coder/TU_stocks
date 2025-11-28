"""TU Stocks 项目级配置（常量版）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Tuple


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = PROJECT_ROOT / "data"
RAW_DATA_DIR = DATA_ROOT / "raw"
CSV_DATA_DIR = DATA_ROOT / "csv"


@dataclass(slots=True)
class RateLimit:
    calls: int
    period_seconds: float
    min_interval: float
    cooldown_seconds: float
    retry_attempts: int
    backoff_factor: float
    initial_delay: float
    max_backoff: float


@dataclass(slots=True)
class StorageConfig:
    raw_path: Path
    csv_path: Path


def _default_storage_paths() -> StorageConfig:
    return StorageConfig(raw_path=RAW_DATA_DIR, csv_path=CSV_DATA_DIR)


@dataclass(slots=True)
class ModuleConfig:
    enabled: bool = True
    params: Dict[str, object] = field(default_factory=dict)


@dataclass(slots=True)
class Config:
    tushare_token: str
    rate_limit: RateLimit
    api_limits: Dict[str, RateLimit] = field(default_factory=dict)
    storage: StorageConfig = field(
        default_factory=_default_storage_paths
    )
    default_modules: Tuple[str, ...] = (
        "stocks_list",
        "stocks_daily_basic",
        "stock_news",
        "macro_news",
        "boards",
        "boards_daily",
    )
    modules: Dict[str, ModuleConfig] = field(default_factory=dict)


DEFAULT_CONFIG = Config(
    tushare_token="ab50b0280a5e04b968926be373addfa576ca0052e593564ba1977419",
    rate_limit=RateLimit(
        calls=200,
        period_seconds=60,
        min_interval=0.3,
        cooldown_seconds=10,
        retry_attempts=5,
        backoff_factor=2.0,
        initial_delay=0.5,
        max_backoff=8.0,
    ),
    api_limits={
        "stock_basic": RateLimit(
            calls=0,
            period_seconds=60,
            min_interval=0.0,
            cooldown_seconds=2,
            retry_attempts=3,
            backoff_factor=1.5,
            initial_delay=0.1,
            max_backoff=2.0,
        ),
        "daily_basic": RateLimit(
            calls=0,
            period_seconds=60,
            min_interval=0.0,
            cooldown_seconds=5,
            retry_attempts=5,
            backoff_factor=1.5,
            initial_delay=0.2,
            max_backoff=4.0,
        ),
        "daily": RateLimit(
            calls=500,
            period_seconds=60,
            min_interval=0.0,
            cooldown_seconds=5,
            retry_attempts=5,
            backoff_factor=1.5,
            initial_delay=0.2,
            max_backoff=4.0,
        ),
        "news": RateLimit(
            calls=400,
            period_seconds=60,
            min_interval=0.15,
            cooldown_seconds=10,
            retry_attempts=5,
            backoff_factor=2.0,
            initial_delay=0.5,
            max_backoff=8.0,
        )
    },
    storage=_default_storage_paths(),
    modules={
        "stock_news": ModuleConfig(
            params={
                "limit": 1000,
                "sources": [
                    "sina",
                    "wallstreetcn",
                    "10jqka",
                    "eastmoney",
                    "yuncaijing",
                    "fenghuang",
                    "jinrongjie",
                    "cls",
                    "yicai",
                ],
            }
        ),
        "macro_news": ModuleConfig(params={"limit": 400}),
        "boards_daily": ModuleConfig(params={"window_days": 400}),
    },
)


def ensure_token(config: Config) -> None:
    if "请填写" in config.tushare_token or not config.tushare_token.strip():
        raise RuntimeError("请在 tu_stocks/config.py 中填写有效的 TuShare Token")


def get_module_config(config: Config, name: str) -> ModuleConfig:
    return config.modules.get(name, ModuleConfig())

