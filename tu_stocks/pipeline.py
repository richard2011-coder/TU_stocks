"""TU Stocks 数据采集流程的调度与编排。"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Dict, Iterable, Mapping, Optional

import pandas as pd

from .clients import TuShareClient
from .collectors.boards import BoardsCollector, BoardsDailyCollector
from .collectors.news import MacroNewsCollector, StockNewsCollector
from .collectors.stocks import DailyBasicCollector, DailyBasicV2Collector, StockBasicCollector
from .collectors.support import SupportCollector
from .config import Config, get_module_config
from .storage import DataStorage


logger = logging.getLogger(__name__)


PRIMARY_KEYS: Dict[str, Dict[str, Iterable[str]]] = {
    "stocks_list": {"stock_basic": ("ts_code",)},
    "stocks_daily_basic": {"daily_basic": ("ts_code", "trade_date")},
    "stocks_daily_basic_v2": {"daily": ("ts_code", "trade_date")},
    "stock_news": {"news": ("pub_time", "title")},
    "macro_news": {"macro_news": ("pub_time", "title")},
    "boards": {
        "boards_l1": ("index_code",),
        "boards_l2": ("index_code",),
        "boards_l3": ("index_code",),
        "board_members": ("board_code", "ts_code", "in_date"),
    },
    "boards_daily": {"sw_daily": ("ts_code", "trade_date")},
    "support": {
        "trade_cal": ("exchange", "cal_date"),
        "index_daily": ("ts_code", "trade_date"),
    },
}


SORT_KEYS: Dict[str, Dict[str, Iterable[str]]] = {
    "stocks_list": {"stock_basic": ("ts_code",)},
    "stocks_daily_basic": {"daily_basic": ("trade_date", "ts_code")},
    "stocks_daily_basic_v2": {"daily": ("trade_date", "ts_code")},
    "stock_news": {"news": ("pub_time",)},
    "macro_news": {"macro_news": ("pub_time",)},
    "boards": {
        "boards_l1": ("index_code",),
        "boards_l2": ("index_code",),
        "boards_l3": ("index_code",),
        "board_members": ("board_code", "ts_code", "in_date"),
    },
    "boards_daily": {"sw_daily": ("trade_date",)},
}


PARTITION_KEYS: Dict[str, Dict[str, Iterable[str]]] = {
    "stocks_daily_basic": {"daily_basic": ("ts_code",)},
    "stocks_daily_basic_v2": {"daily": ("ts_code",)},
    "boards_daily": {"sw_daily": ("ts_code",)},
}


COLLECTOR_REGISTRY = {
    "stocks_list": StockBasicCollector,
    "stocks_daily_basic": DailyBasicCollector,
    "stocks_daily_basic_v2": DailyBasicV2Collector,
    "stock_news": StockNewsCollector,
    "macro_news": MacroNewsCollector,
    "boards": BoardsCollector,
    "boards_daily": BoardsDailyCollector,
    "support": SupportCollector,
}


@dataclass(slots=True)
class PipelineResult:
    """描述单个模块的执行结果。"""

    module: str
    tables: Mapping[str, pd.DataFrame]


class DataPipeline:
    """负责协调采集器执行顺序、并行策略与存储落地。"""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.client = TuShareClient(
            config.tushare_token,
            config.rate_limit,
            config.api_limits,
        )
        self.storage = DataStorage(
            raw_path=config.storage.raw_path,
            csv_path=config.storage.csv_path,
        )

    def run(
        self,
        modules: Optional[Iterable[str]] = None,
        incremental: Optional[Mapping[str, object]] = None,
    ) -> Dict[str, PipelineResult]:
        incremental = incremental or {}
        modules = list(modules or self.config.default_modules)
        logger.info("Pipeline starting for modules: %s", modules)
        results: Dict[str, PipelineResult] = {}

        serial_modules = [
            m
            for m in ("stocks_list", "stocks_daily_basic", "stocks_daily_basic_v2")
            if m in modules
        ]
        for serial in serial_modules:
            result = self._run_single(serial, incremental)
            results[result.module] = result
            modules.remove(serial)

        if modules:
            with ThreadPoolExecutor(max_workers=len(modules)) as executor:
                futures = {
                    executor.submit(self._run_single, module, incremental): module
                    for module in modules
                }
                for future in as_completed(futures):
                    result = future.result()
                    results[result.module] = result

        logger.info("Pipeline finished")
        return results

    def _run_single(
        self,
        module: str,
        incremental: Mapping[str, object],
    ) -> PipelineResult:
        collector_cls = COLLECTOR_REGISTRY.get(module)
        if collector_cls is None:
            raise ValueError(f"Unknown module {module}")

        module_cfg = get_module_config(self.config, module)
        if not module_cfg.enabled:
            logger.info("Module %s disabled; skipping", module)
            return PipelineResult(module=module, tables={})

        collector = collector_cls(
            self.client,
            incremental={**incremental, **module_cfg.params},
        )
        tables = collector.collect()
        self._store_tables(module, tables)
        return PipelineResult(module=module, tables=tables)

    def _store_tables(self, module: str, tables: Mapping[str, pd.DataFrame]) -> None:
        pk_map = PRIMARY_KEYS.get(module, {})
        sort_map = SORT_KEYS.get(module, {})
        partition_map = PARTITION_KEYS.get(module, {})
        for table, df in tables.items():
            primary_keys = pk_map.get(table)
            sort_by = sort_map.get(table)

            if primary_keys is None and "_" in table:
                base_table = table.split("_", 1)[0]
                primary_keys = pk_map.get(base_table)
                sort_by = sort_map.get(base_table) if sort_by is None else sort_by

            if sort_by is None and primary_keys is not None:
                sort_by = primary_keys

            partition_by = partition_map.get(table)
            self.storage.save(
                module,
                table,
                df,
                primary_keys=primary_keys,
                sort_by=sort_by,
                partition_by=partition_by,
            )

