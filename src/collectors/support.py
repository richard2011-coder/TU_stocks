"""交易日历与宏观基准的支撑数据采集器。

这是专用采集器，因为 support 模块同时使用多个 API：
- trade_cal: 交易日历
- index_daily: 指数日线
"""

from __future__ import annotations

import logging
from typing import Dict

import pandas as pd

from .base import BaseCollector
from ..api.schemas import TRADE_CAL, INDEX_DAILY


logger = logging.getLogger(__name__)


class SupportCollector(BaseCollector):
    """采集交易日历与基准指数行情，用于调度与参照。"""
    module = "support"

    def collect(self) -> Dict[str, pd.DataFrame]:
        self.log_start()
        trade_cal = self._fetch_trade_cal()
        index_daily = self._fetch_index_daily()
        tables = {"trade_cal": trade_cal, "index_daily": index_daily}
        self.log_end(tables.keys())
        return tables

    def _fetch_trade_cal(self) -> pd.DataFrame:
        params = {k: self.incremental.get(k) for k in ("start_date", "end_date") if self.incremental.get(k)}
        logger.debug("Fetching trade_cal with params %s", params)
        return self.client.call("trade_cal", exchange="SSE", **params)

    def _fetch_index_daily(self) -> pd.DataFrame:
        params = {k: self.incremental.get(k) for k in ("ts_code", "start_date", "end_date") if self.incremental.get(k)}
        if "ts_code" not in params:
            params["ts_code"] = "000001.SH"
        logger.debug("Fetching index_daily with params %s", params)
        return self.client.call("index_daily", **params)

