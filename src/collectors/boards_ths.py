"""同花顺板块元数据采集器：指数列表 + 成分股。

逻辑：
- 先拉取 ths_index 全量列表（可选 exchange/type 过滤）
- 按板块代码遍历 ths_member 获取成分
- 支持简单并发（threads 参数）
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, List, Mapping, Optional

import pandas as pd

from .base import BaseCollector
from ..api.schemas import THS_INDEX, THS_MEMBER

logger = logging.getLogger(__name__)


class BoardsThsCollector(BaseCollector):
    """采集同花顺板块指数及成分股。"""

    module = "boards_meta"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._threads = max(1, int(self.incremental.get("threads", 4)))
        self._exchange = self.incremental.get("exchange")
        self._type = self.incremental.get("type")

    def collect(self) -> Dict[str, pd.DataFrame]:
        self.log_start()

        index_df = self._fetch_index()
        if index_df.empty:
            self.log_end(["ths_index", "ths_member"])
            return {"ths_index": index_df, "ths_member": pd.DataFrame(columns=THS_MEMBER.field_names)}

        members_df = self._fetch_members(index_df)
        self.log_end(["ths_index", "ths_member"])
        return {"ths_index": index_df, "ths_member": members_df}

    # ------------------------------------------------------------------
    def _fetch_index(self) -> pd.DataFrame:
        params: Dict[str, object] = {"fields": THS_INDEX.fields_str, "limit": THS_INDEX.max_rows_per_call}
        if self._exchange:
            params["exchange"] = self._exchange
        if self._type:
            params["type"] = self._type
        try:
            df = self.client.call(THS_INDEX.name, **params)
        except Exception as exc:  # noqa: BLE001
            logger.warning("ths_index request failed: %s", exc)
            return pd.DataFrame(columns=THS_INDEX.field_names)
        if df is None or df.empty:
            return pd.DataFrame(columns=THS_INDEX.field_names)
        return df

    def _fetch_members(self, index_df: pd.DataFrame) -> pd.DataFrame:
        codes: List[str] = index_df.get("ts_code", pd.Series(dtype=str)).dropna().astype(str).tolist()
        if not codes:
            return pd.DataFrame(columns=THS_MEMBER.field_names)

        frames: List[pd.DataFrame] = []

        def _task(code: str) -> tuple[str, pd.DataFrame]:
            params: Dict[str, object] = {
                "ts_code": code,
                "fields": THS_MEMBER.fields_str,
                "limit": THS_MEMBER.max_rows_per_call,
            }
            df = self.client.call(THS_MEMBER.name, **params)
            if df is None or df.empty:
                df = pd.DataFrame(columns=THS_MEMBER.field_names)
            return code, df

        threads = min(self._threads, len(codes))
        if threads <= 1:
            for code in codes:
                try:
                    _, df = _task(code)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("ths_member failed for %s: %s", code, exc)
                    continue
                if not df.empty:
                    frames.append(df)
            return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=THS_MEMBER.field_names)

        with ThreadPoolExecutor(max_workers=threads) as executor:
            future_map = {executor.submit(_task, code): code for code in codes}
            for future in as_completed(future_map):
                code = future_map[future]
                try:
                    _, df = future.result()
                except Exception as exc:  # noqa: BLE001
                    logger.warning("ths_member failed for %s: %s", code, exc)
                    continue
                if not df.empty:
                    frames.append(df)

        if frames:
            return pd.concat(frames, ignore_index=True)
        return pd.DataFrame(columns=THS_MEMBER.field_names)
