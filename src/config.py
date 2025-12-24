"""TU Stocks 项目级配置。

注意：API 接口的限流配置已迁移到 api/schemas.py 中的各 Schema 定义。
此文件只保留项目级配置（Token、存储路径、模块启用状态等）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Tuple


PROJECT_ROOT = Path(__file__).resolve().parents[2]  # MARKETS/
DATA_ROOT = PROJECT_ROOT / "data"
RAW_DATA_DIR = DATA_ROOT / "raw"
CSV_DATA_DIR = DATA_ROOT / "csv"


@dataclass(slots=True)
class StorageConfig:
    """存储路径配置。"""
    raw_path: Path
    csv_path: Path


def _default_storage_paths() -> StorageConfig:
    return StorageConfig(raw_path=RAW_DATA_DIR, csv_path=CSV_DATA_DIR)


@dataclass(slots=True)
class WorkerConfig:
    """并发线程配置。"""
    date_workers: int = 4      # BY_DATE 模块默认并发数
    stock_workers: int = 4     # BY_STOCK 模块默认并发数


@dataclass(slots=True)
class ModuleConfig:
    """单个模块的配置。"""
    enabled: bool = True
    params: Dict[str, object] = field(default_factory=dict)


def _default_worker_config() -> WorkerConfig:
    return WorkerConfig()


@dataclass(slots=True)
class Config:
    """项目全局配置。"""
    tushare_token: str
    storage: StorageConfig = field(default_factory=_default_storage_paths)
    workers: WorkerConfig = field(default_factory=_default_worker_config)
    default_modules: Tuple[str, ...] = (
        "daily_quote",
        "daily_basic",
        "moneyflow",
        "margin_detail",
        "stk_auction_o",
        "stk_auction_c",
    )
    modules: Dict[str, ModuleConfig] = field(default_factory=dict)


DEFAULT_CONFIG = Config(
    tushare_token="ab50b0280a5e04b968926be373addfa576ca0052e593564ba1977419",
    storage=_default_storage_paths(),
    modules={
        "news": ModuleConfig(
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
                    "major_news",
                ],
            }
        ),
        "boards_daily": ModuleConfig(params={"window_days": 400}),
    },
)


def ensure_token(config: Config) -> None:
    """检查 Token 是否有效。"""
    if "请填写" in config.tushare_token or not config.tushare_token.strip():
        raise RuntimeError("请在 tu_stocks/config.py 中填写有效的 TuShare Token")


def get_module_config(config: Config, name: str) -> ModuleConfig:
    """获取模块配置。"""
    return config.modules.get(name, ModuleConfig())
