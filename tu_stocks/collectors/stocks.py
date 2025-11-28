"""股票基础信息与日度指标采集器。"""

from __future__ import annotations

import logging
from typing import Dict, List, Sequence

import pandas as pd

from .base import BaseCollector
from ..config import RAW_DATA_DIR


logger = logging.getLogger(__name__)


class StockCollectorBase(BaseCollector):
    """公共工具方法。"""

    _BASIC_FIELDS = "ts_code,symbol,name,area,industry,fullname,enname,market,exchange,list_status,list_date"

    def _fetch_stock_basic(self) -> pd.DataFrame:
        logger.debug("Fetching stock_basic metadata")
        return self.client.call(
            "stock_basic",
            exchange="",
            list_status="L",
            fields=self._BASIC_FIELDS,
        )

    def _date_params(self) -> Dict[str, str]:
        params: Dict[str, str] = {}
        for key in ("trade_date", "start_date", "end_date"):
            value = self.incremental.get(key)
            if value:
                params[key] = str(value)
        return params

    def _load_stock_list(self) -> List[str]:
        stored = RAW_DATA_DIR / "stocks_list" / "stock_basic_all.parquet"
        if stored.exists():
            try:
                df = pd.read_parquet(stored)
                logger.info("Loaded stock list from %s", stored)
                return df.get("ts_code", pd.Series(dtype=str)).dropna().astype(str).tolist()
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed to load stock list %s: %s", stored, exc)
        basics = self._fetch_stock_basic()
        return basics.get("ts_code", pd.Series(dtype=str)).dropna().astype(str).tolist()

    def _render_progress(
        self,
        api_name: str,
        current: int,
        total: int,
        chunk: Sequence[str],
        *,
        done: bool = False,
        suffix: str | None = None,
    ) -> None:
        label = f"{self.module}:{api_name} {current}/{total}"
        if chunk:
            label += f" ts_codes[{chunk[0]}…]"
        if suffix:
            label += suffix
        end_char = "\n" if done else "\r"
        print(label.ljust(70), end=end_char, flush=True)


class StockBasicCollector(StockCollectorBase):
    """只采集股票基础信息。"""

    module = "stocks_list"

    def collect(self) -> Dict[str, pd.DataFrame]:
        self.log_start()
        basics = self._fetch_stock_basic()
        self.log_end(["stock_basic"])
        return {"stock_basic": basics}


class DailyBasicCollector(StockCollectorBase):
    """逐个股票采集 daily_basic 指标。"""

    module = "stocks_daily_basic"

    _DAILY_BASIC_FIELDS = (
        "ts_code,trade_date,close,turnover_rate,turnover_rate_f,volume_ratio,pe,pe_ttm,pb,ps,ps_ttm,total_share,float_share,free_share,total_mv,circ_mv"
    )
    def collect(self) -> Dict[str, pd.DataFrame]:
        self.log_start()
        codes = self._load_stock_list()
        params = self._date_params()
        daily_basic = self._fetch_daily_basic(codes, params)
        self.log_end(["daily_basic"])
        return {"daily_basic": daily_basic}

    def _fetch_daily_basic(self, codes: List[str], params: Dict[str, str]) -> pd.DataFrame:
        logger.debug("Fetching daily_basic with params %s", params)

        if "ts_code" in params:
            params = {**params}
            codes = params.pop("ts_code").split(",")

        if not codes:
            return pd.DataFrame(columns=self._DAILY_BASIC_FIELDS.split(","))

        frames: List[pd.DataFrame] = []
        total = len(codes)

        for index, code in enumerate(codes, start=1):
            suffix = None
            try:
                df = self.client.call(
                    "daily_basic",
                    ts_code=code,
                    fields=self._DAILY_BASIC_FIELDS,
                    **params,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("daily_basic request failed for %s: %s", code, exc)
                suffix = f" -> 异常({exc})"
                df = None
            else:
                if df is not None and not df.empty:
                    frames.append(df)
                    suffix = " -> ok"
                else:
                    suffix = " -> empty"

            self._render_progress("daily_basic", index, total, [code], suffix=suffix)

        self._render_progress("daily_basic", total, total, (), done=True)

        if frames:
            return pd.concat(frames, ignore_index=True)
        return pd.DataFrame(columns=self._DAILY_BASIC_FIELDS.split(","))


class DailyBasicV2Collector(StockCollectorBase):
    """逐个股票采集 daily 行情（未复权日线）。"""

    module = "stocks_daily_basic_v2"

    _DAILY_FIELDS = (
        "ts_code,trade_date,open,high,low,close,pre_close,change,pct_chg,vol,amount"
    )

    def collect(self) -> Dict[str, pd.DataFrame]:
        self.log_start()
        codes = self._load_stock_list()
        params = self._date_params()
        daily = self._fetch_daily_quotes(codes, params)
        self.log_end(["daily"])
        return {"daily": daily}

    def _fetch_daily_quotes(self, codes: List[str], params: Dict[str, str]) -> pd.DataFrame:
        logger.debug("Fetching daily quotes with params %s", params)

        if "ts_code" in params:
            params = {**params}
            codes = params.pop("ts_code").split(",")

        if not codes:
            return pd.DataFrame(columns=self._DAILY_FIELDS.split(","))

        frames: List[pd.DataFrame] = []
        total = len(codes)

        for index, code in enumerate(codes, start=1):
            suffix = None
            try:
                df = self.client.call(
                    "daily",
                    ts_code=code,
                    fields=self._DAILY_FIELDS,
                    **params,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("daily request failed for %s: %s", code, exc)
                suffix = f" -> 异常({exc})"
                df = None
            else:
                if df is not None and not df.empty:
                    frames.append(df)
                    suffix = " -> ok"
                else:
                    suffix = " -> empty"

            self._render_progress("daily", index, total, [code], suffix=suffix)

        self._render_progress("daily", total, total, (), done=True)

        if frames:
            return pd.concat(frames, ignore_index=True)
        return pd.DataFrame(columns=self._DAILY_FIELDS.split(","))
