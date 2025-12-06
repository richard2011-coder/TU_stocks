"""股票基础信息与日度指标采集器。"""

from __future__ import annotations

import logging
from typing import Dict, List, Optional, Sequence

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

    def _daily_query_mode(self) -> str:
        raw = self.incremental.get("daily_query_mode")
        if raw is None:
            return "stock"
        if isinstance(raw, str):
            candidate = raw.strip().lower()
        else:
            candidate = str(raw).strip().lower()
        if candidate not in {"stock", "date"}:
            logger.warning("Unsupported daily_query_mode %r, fallback to 'stock'", raw)
            return "stock"
        return candidate

    def _resolve_query_limit(self) -> Optional[int]:
        value = self.incremental.get("daily_query_limit") or self.incremental.get("limit")
        if value is None:
            return None
        try:
            return int(value)
        except (TypeError, ValueError):
            logger.warning("Invalid limit value %r, ignoring", value)
            return None

    def _trade_dates_from_params(self, params: Dict[str, str]) -> List[str]:
        trade_date = params.get("trade_date")
        if trade_date:
            return [trade_date]

        start = params.get("start_date")
        end = params.get("end_date") or start
        if not start:
            logger.warning("Daily query mode 'date' requires trade_date or start_date/end_date")
            return []

        try:
            date_range = pd.date_range(start=start, end=end, freq="D")
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to build date range %s-%s: %s", start, end, exc)
            return []

        return date_range.strftime("%Y%m%d").tolist()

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
        params = self._date_params()
        mode = self._daily_query_mode()
        if mode == "date":
            daily_basic = self._fetch_daily_basic_by_date(params)
        else:
            codes = self._load_stock_list()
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

    def _fetch_daily_basic_by_date(self, params: Dict[str, str]) -> pd.DataFrame:
        trade_dates = self._trade_dates_from_params(params)
        if not trade_dates:
            return pd.DataFrame(columns=self._DAILY_BASIC_FIELDS.split(","))

        frames: List[pd.DataFrame] = []
        total = len(trade_dates)
        limit = self._resolve_query_limit()

        for index, trade_date in enumerate(trade_dates, start=1):
            suffix = None
            api_kwargs: Dict[str, object] = {
                "trade_date": trade_date,
                "fields": self._DAILY_BASIC_FIELDS,
            }
            if limit is not None:
                api_kwargs["limit"] = limit

            try:
                df = self.client.call("daily_basic", **api_kwargs)
            except Exception as exc:  # noqa: BLE001
                logger.warning("daily_basic request failed for trade_date %s: %s", trade_date, exc)
                suffix = f" -> 异常({exc})"
                df = None
            else:
                if df is not None and not df.empty:
                    frames.append(df)
                    suffix = " -> ok"
                else:
                    suffix = " -> empty"

            self._render_progress("daily_basic", index, total, [trade_date], suffix=suffix)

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
        params = self._date_params()
        mode = self._daily_query_mode()
        if mode == "date":
            daily = self._fetch_daily_quotes_by_date(params)
        else:
            codes = self._load_stock_list()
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

    def _fetch_daily_quotes_by_date(self, params: Dict[str, str]) -> pd.DataFrame:
        trade_dates = self._trade_dates_from_params(params)
        if not trade_dates:
            return pd.DataFrame(columns=self._DAILY_FIELDS.split(","))

        frames: List[pd.DataFrame] = []
        total = len(trade_dates)
        limit = self._resolve_query_limit()

        for index, trade_date in enumerate(trade_dates, start=1):
            suffix = None
            api_kwargs: Dict[str, object] = {
                "trade_date": trade_date,
                "fields": self._DAILY_FIELDS,
            }
            if limit is not None:
                api_kwargs["limit"] = limit

            try:
                df = self.client.call("daily", **api_kwargs)
            except Exception as exc:  # noqa: BLE001
                logger.warning("daily request failed for trade_date %s: %s", trade_date, exc)
                suffix = f" -> 异常({exc})"
                df = None
            else:
                if df is not None and not df.empty:
                    frames.append(df)
                    suffix = " -> ok"
                else:
                    suffix = " -> empty"

            self._render_progress("daily", index, total, [trade_date], suffix=suffix)

        self._render_progress("daily", total, total, (), done=True)

        if frames:
            return pd.concat(frames, ignore_index=True)
        return pd.DataFrame(columns=self._DAILY_FIELDS.split(","))
