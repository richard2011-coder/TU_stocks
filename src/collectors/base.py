"""采集器基类定义。

提供两种基类：
- BaseCollector: 最基础的采集器接口
- SchemaCollector: 基于 Schema 的通用采集器，自动处理常见查询模式
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from pathlib import Path
from typing import ClassVar, Dict, Iterable, List, Mapping, Optional, Sequence

import pandas as pd

from ..api.schemas import APISchema, QueryMode
from ..clients import TuShareClient
from ..config import RAW_DATA_DIR


logger = logging.getLogger(__name__)


class BaseCollector(ABC):
    """采集器基类，定义基本接口。"""

    module: ClassVar[str]

    def __init__(
        self,
        client: TuShareClient,
        *,
        incremental: Optional[Mapping[str, object]] = None,
    ) -> None:
        self.client = client
        self.incremental = dict(incremental or {})

    @abstractmethod
    def collect(self) -> Dict[str, pd.DataFrame]:
        """从远端接口拉取数据，返回表名到 DataFrame 的映射。"""

    def log_start(self) -> None:
        logger.info("Starting collector %s", self.__class__.__name__)

    def log_end(self, tables: Iterable[str]) -> None:
        joined = ", ".join(tables)
        logger.info("采集器 %s 完成，生成数据表: %s", self.__class__.__name__, joined)


class SchemaCollector(BaseCollector):
    """基于 Schema 的通用采集器。
    
    根据 Schema 的 query_mode 自动选择查询策略：
    - SINGLE: 单次全量查询
    - BY_BATCH: 按指定字段分批查询
    - BY_STOCK: 按股票代码遍历
    - BY_DATE: 按交易日期遍历
    - CUSTOM: 需要子类实现 _collect_custom()
    """

    schema: ClassVar[APISchema]

    def __init__(
        self,
        client: TuShareClient,
        *,
        incremental: Optional[Mapping[str, object]] = None,
    ) -> None:
        super().__init__(client, incremental=incremental)
        # 从类属性获取 module
        if hasattr(self.__class__, 'schema'):
            self.__class__.module = self.schema.module

    def collect(self) -> Dict[str, pd.DataFrame]:
        self.log_start()
        
        mode = self._resolve_query_mode()
        
        if mode == QueryMode.SINGLE:
            df = self._collect_single()
        elif mode == QueryMode.BY_BATCH:
            df = self._collect_by_batch()
        elif mode == QueryMode.BY_STOCK:
            df = self._collect_by_stock()
        elif mode == QueryMode.BY_DATE:
            df = self._collect_by_date()
        elif mode == QueryMode.CUSTOM:
            df = self._collect_custom()
        else:
            raise ValueError(f"Unsupported query mode: {mode}")
        
        self.log_end([self.schema.name])
        return {self.schema.name: df}

    def _resolve_query_mode(self) -> QueryMode:
        """解析实际使用的查询模式。"""
        # 检查是否支持模式切换
        if self.schema.supports_mode_switch:
            raw = self.incremental.get("query_mode")
            if raw == "date":
                return QueryMode.BY_DATE
            elif raw == "stock":
                return QueryMode.BY_STOCK
        return self.schema.query_mode

    # =========================================================================
    # 查询策略实现
    # =========================================================================

    def _collect_single(self) -> pd.DataFrame:
        """单次全量查询。"""
        params = self._build_params()
        if getattr(self.schema, "max_rows_per_call", None):
            params.setdefault("limit", self.schema.max_rows_per_call)
        df = self.client.call(
            self.schema.name,
            fields=self.schema.fields_str,
            **params,
        )
        return df if df is not None else self._empty_df()

    def _collect_by_batch(self) -> pd.DataFrame:
        """按指定字段分批查询。"""
        if not self.schema.batch_field or not self.schema.batch_values:
            return self._collect_single()
        
        frames: List[pd.DataFrame] = []
        total = len(self.schema.batch_values)
        params = self._build_params()
        if getattr(self.schema, "max_rows_per_call", None):
            params.setdefault("limit", self.schema.max_rows_per_call)
        
        for i, value in enumerate(self.schema.batch_values, 1):
            batch_params = {
                **params,
                self.schema.batch_field: value,
            }
            suffix = None
            try:
                df = self.client.call(
                    self.schema.name,
                    fields=self.schema.fields_str,
                    **batch_params,
                )
            except Exception as exc:
                logger.warning(
                    "%s request failed for %s=%s: %s",
                    self.schema.name, self.schema.batch_field, value, exc
                )
                suffix = f" -> 异常({exc})"
                df = None
            else:
                if df is not None and not df.empty:
                    frames.append(df)
                    suffix = f" -> ok ({len(df)} 条)"
                else:
                    suffix = " -> empty"
            
            self._render_progress(i, total, value, suffix=suffix)
        
        self._render_progress(total, total, "", done=True)
        
        if frames:
            return pd.concat(frames, ignore_index=True)
        return self._empty_df()

    def _collect_by_stock(self) -> pd.DataFrame:
        """按股票代码遍历查询，支持并行。"""
        codes = self._load_stock_list()
        if not codes:
            logger.warning("No stock codes found")
            return self._empty_df()
        
        frames: List[pd.DataFrame] = []
        total = len(codes)
        params = self._date_params()
        workers = max(1, int(self.incremental.get("stock_workers", 1)))

        def _fetch(code: str) -> tuple[str, pd.DataFrame]:
            df = self.client.call(
                self.schema.name,
                ts_code=code,
                fields=self.schema.fields_str,
                **params,
            )
            return code, df if df is not None else self._empty_df()

        if workers == 1 or len(codes) == 1:
            # 串行模式
            for i, code in enumerate(codes, 1):
                suffix = None
                try:
                    _, df = _fetch(code)
                except Exception as exc:
                    logger.warning("%s request failed for %s: %s", self.schema.name, code, exc)
                    suffix = f" -> 异常({exc})"
                    df = self._empty_df()
                else:
                    if not df.empty:
                        frames.append(df)
                        suffix = f" -> ok ({len(df)} 条)"
                    else:
                        suffix = " -> empty"
                self._render_progress(i, total, code, suffix=suffix)
        else:
            # 并行模式
            from concurrent.futures import ThreadPoolExecutor, as_completed

            with ThreadPoolExecutor(max_workers=workers) as executor:
                future_map = {executor.submit(_fetch, code): code for code in codes}
                completed = 0
                for future in as_completed(future_map):
                    code = future_map[future]
                    completed += 1
                    suffix = None
                    try:
                        _, df = future.result()
                    except Exception as exc:
                        logger.warning("%s request failed for %s: %s", self.schema.name, code, exc)
                        suffix = f" -> 异常({exc})"
                        df = self._empty_df()
                    else:
                        if not df.empty:
                            frames.append(df)
                            suffix = f" -> ok ({len(df)} 条)"
                        else:
                            suffix = " -> empty"
                    self._render_progress(completed, total, code, suffix=suffix)

        self._render_progress(total, total, "", done=True)
        
        if frames:
            return pd.concat(frames, ignore_index=True)
        return self._empty_df()

    def _collect_by_date(self) -> pd.DataFrame:
        """按交易日期遍历查询。"""
        dates = self._get_trade_dates()
        if not dates:
            logger.warning("No trade dates found")
            return self._empty_df()
        
        frames: List[pd.DataFrame] = []
        total = len(dates)
        limit = self._resolve_query_limit()
        if limit is None and getattr(self.schema, "max_rows_per_call", None):
            limit = self.schema.max_rows_per_call

        workers = max(1, int(self.incremental.get("date_workers", 1)))

        def _fetch(date: str) -> tuple[str, pd.DataFrame]:
            api_kwargs: Dict[str, object] = {
                "trade_date": date,
                "fields": self.schema.fields_str,
            }
            if limit is not None:
                api_kwargs["limit"] = limit
            df = self.client.call(self.schema.name, **api_kwargs)
            return date, df if df is not None else self._empty_df()

        if workers == 1 or len(dates) == 1:
            for i, date in enumerate(dates, 1):
                suffix = None
                try:
                    _, df = _fetch(date)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("%s request failed for date %s: %s", self.schema.name, date, exc)
                    suffix = f" -> 异常({exc})"
                    df = self._empty_df()
                else:
                    if not df.empty:
                        frames.append(df)
                        suffix = f" -> ok ({len(df)} 条)"
                    else:
                        suffix = " -> empty"
                self._render_progress(i, total, date, suffix=suffix)
        else:
            from concurrent.futures import ThreadPoolExecutor, as_completed

            with ThreadPoolExecutor(max_workers=workers) as executor:
                future_map = {executor.submit(_fetch, date): date for date in dates}
                completed = 0
                for future in as_completed(future_map):
                    date = future_map[future]
                    completed += 1
                    suffix = None
                    try:
                        _, df = future.result()
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("%s request failed for date %s: %s", self.schema.name, date, exc)
                        suffix = f" -> 异常({exc})"
                        df = self._empty_df()
                    else:
                        if not df.empty:
                            frames.append(df)
                            suffix = f" -> ok ({len(df)} 条)"
                        else:
                            suffix = " -> empty"
                    self._render_progress(completed, total, date, suffix=suffix)

        self._render_progress(total, total, "", done=True)

        if frames:
            return pd.concat(frames, ignore_index=True)
        return self._empty_df()

    def _collect_custom(self) -> pd.DataFrame:
        """自定义采集逻辑，子类需要覆盖。"""
        raise NotImplementedError(
            f"{self.__class__.__name__} has CUSTOM query mode but _collect_custom() not implemented"
        )

    # =========================================================================
    # 辅助方法
    # =========================================================================

    def _build_params(self) -> Dict[str, str]:
        """构建通用请求参数。"""
        params: Dict[str, str] = {}
        if self.schema.requires_date:
            params.update(self._date_params())
        return params

    def _date_params(self) -> Dict[str, str]:
        """提取日期相关参数。"""
        params: Dict[str, str] = {}
        for key in ("trade_date", "start_date", "end_date"):
            value = self.incremental.get(key)
            if value:
                params[key] = str(value)
        return params

    def _load_stock_list(self) -> List[str]:
        """加载股票代码列表。"""
        stored = RAW_DATA_DIR / "stock_basic" / "stock_basic_all.parquet"
        if stored.exists():
            try:
                df = pd.read_parquet(stored)
                logger.info("Loaded stock list from %s", stored)
                return df.get("ts_code", pd.Series(dtype=str)).dropna().astype(str).tolist()
            except Exception as exc:
                logger.warning("Failed to load stock list %s: %s", stored, exc)
        
        # 回退：从 API 获取
        logger.debug("Fetching stock_basic for stock list")
        basics = self.client.call(
            "stock_basic",
            exchange="",
            list_status="L",
            fields="ts_code",
        )
        return basics.get("ts_code", pd.Series(dtype=str)).dropna().astype(str).tolist()

    def _get_trade_dates(self) -> List[str]:
        """获取交易日期列表。"""
        params = self._date_params()
        trade_date = params.get("trade_date")
        if trade_date:
            return [trade_date]
        
        start = params.get("start_date")
        end = params.get("end_date") or start
        if not start:
            logger.warning("BY_DATE mode requires trade_date or start_date/end_date")
            return []
        
        try:
            date_range = pd.date_range(start=start, end=end, freq="D")
        except Exception as exc:
            logger.warning("Failed to build date range %s-%s: %s", start, end, exc)
            return []
        
        return date_range.strftime("%Y%m%d").tolist()

    def _resolve_query_limit(self) -> Optional[int]:
        """解析查询限制数量。"""
        value = self.incremental.get("query_limit") or self.incremental.get("limit")
        if value is None:
            return None
        try:
            return int(value)
        except (TypeError, ValueError):
            logger.warning("Invalid limit value %r, ignoring", value)
            return None

    def _empty_df(self) -> pd.DataFrame:
        """返回空的 DataFrame，包含 Schema 定义的列。"""
        return pd.DataFrame(columns=self.schema.field_names)

    def _render_progress(
        self,
        current: int,
        total: int,
        label: str,
        *,
        suffix: Optional[str] = None,
        done: bool = False,
    ) -> None:
        """渲染进度信息。"""
        progress = f"{self.schema.module}:{self.schema.name} {current}/{total}"
        if label:
            progress += f" [{label}]"
        if suffix:
            progress += suffix
        end_char = "\n" if done else "\r"
        print(progress.ljust(80), end=end_char, flush=True)
