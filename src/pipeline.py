"""TU Stocks 数据采集流程的调度与编排。

核心职责：
- 协调采集器执行顺序
- 处理并行策略
- 存储落地
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Dict, Iterable, Mapping, Optional

import pandas as pd

from .api.registry import get_schema, ALL_SCHEMAS, AUXILIARY_SCHEMAS
from .api.schemas import APISchema
from .clients import TuShareClient
from .collectors import get_collector, COLLECTOR_REGISTRY
from .config import Config, get_module_config
from .storage import DataStorage


logger = logging.getLogger(__name__)


@dataclass(slots=True)
class PipelineResult:
    """描述单个模块的执行结果。"""
    module: str
    tables: Mapping[str, pd.DataFrame]


class DataPipeline:
    """负责协调采集器执行顺序、并行策略与存储落地。"""

    # 需要串行执行的模块（依赖关系或资源竞争）
    SERIAL_MODULES: tuple[str, ...] = ()

    def __init__(self, config: Config) -> None:
        self.config = config
        self.client = TuShareClient(config.tushare_token)
        self.storage = DataStorage(
            raw_path=config.storage.raw_path,
            csv_path=config.storage.csv_path,
        )

    def run(
        self,
        modules: Optional[Iterable[str]] = None,
        incremental: Optional[Mapping[str, object]] = None,
    ) -> Dict[str, PipelineResult]:
        """执行数据采集流程。
        
        Args:
            modules: 要执行的模块列表，None 表示使用默认模块
            incremental: 增量参数（日期范围等）
            
        Returns:
            模块名到执行结果的映射
        """
        incremental = incremental or {}
        modules = list(modules or self.config.default_modules)
        logger.info("开始执行模块: %s", modules)
        results: Dict[str, PipelineResult] = {}

        # 串行执行的模块
        serial_modules = [m for m in self.SERIAL_MODULES if m in modules]
        for serial in serial_modules:
            result = self._run_single(serial, incremental)
            results[result.module] = result
            modules.remove(serial)

        # 并行执行剩余模块
        if modules:
            with ThreadPoolExecutor(max_workers=len(modules)) as executor:
                futures = {
                    executor.submit(self._run_single, module, incremental): module
                    for module in modules
                }
                for future in as_completed(futures):
                    result = future.result()
                    results[result.module] = result

        logger.info("全部模块执行完成")
        return results

    def _run_single(
        self,
        module: str,
        incremental: Mapping[str, object],
    ) -> PipelineResult:
        """执行单个模块的采集。"""
        collector_cls = get_collector(module)
        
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
        """存储采集结果。"""
        for table_name, df in tables.items():
            # 尝试从 Schema 获取存储配置
            schema = self._find_schema(table_name, module)
            
            if schema:
                primary_keys = schema.primary_keys or None
                sort_by = schema.sort_keys or primary_keys
                partition_by = schema.partition_by
            else:
                # 回退到默认配置
                primary_keys = None
                sort_by = None
                partition_by = None
                logger.debug("No schema found for table %s, using defaults", table_name)
            
            self.storage.save(
                module,
                table_name,
                df,
                primary_keys=primary_keys,
                sort_by=sort_by,
                partition_by=partition_by,
            )

    def _find_schema(self, table_name: str, module: str) -> Optional[APISchema]:
        """查找表对应的 Schema。"""
        # 1. 直接匹配表名
        for schema in ALL_SCHEMAS.values():
            if schema.name == table_name:
                return schema
        
        for schema in AUXILIARY_SCHEMAS.values():
            if schema.name == table_name:
                return schema
        
        # 2. 匹配模块名
        if module in ALL_SCHEMAS:
            return ALL_SCHEMAS[module]
        
        # 3. 特殊处理：boards 模块的多个表
        if module == "boards":
            if table_name.startswith("boards_"):
                return get_schema("boards")
            if table_name == "board_members":
                return get_schema("index_member_all")
        
        return None
