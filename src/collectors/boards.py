"""行业与概念板块采集器。

这是专用采集器，因为板块数据需要：
1. 按 L1/L2/L3 分别查询分类
2. 遍历所有板块获取成员
3. 申万日线有严格的限流要求
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence

import pandas as pd

from .base import BaseCollector
from ..api.schemas import INDEX_CLASSIFY, INDEX_MEMBER_ALL, SW_DAILY
from ..config import RAW_DATA_DIR


logger = logging.getLogger(__name__)


class BoardsCollector(BaseCollector):
    """采集分级板块列表及成份股关系。"""

    module = "boards"
    LEVELS: tuple[str, ...] = ("L1", "L2", "L3")

    def collect(self) -> Dict[str, pd.DataFrame]:
        self.log_start()

        src = str(self.incremental.get("boards_src") or self.incremental.get("src") or "SW2021")
        tables: Dict[str, pd.DataFrame] = {}
        codes_by_level: Dict[str, List[str]] = {}

        for index, level in enumerate(self.LEVELS, start=1):
            df = self._fetch_classify(level, src)
            if df.empty:
                tables[f"boards_{level.lower()}"] = pd.DataFrame(columns=self._classify_columns())
                codes_by_level[level] = []
                self._render_progress(f"classify[{level}]", index, len(self.LEVELS), 0)
                continue

            tables[f"boards_{level.lower()}"] = df
            codes_by_level[level] = df["index_code"].tolist()
            self._render_progress(f"classify[{level}]", index, len(self.LEVELS), len(df))
        print()

        members = self._fetch_members(codes_by_level, src)
        tables["board_members"] = members
        self.log_end(tables.keys())
        return tables

    @staticmethod
    def _render_progress(label: str, current: int, total: int, rows: int) -> None:
        total_str = total if total else "?"
        message = f"boards:{label} {current}/{total_str} rows={rows}"
        print(message.ljust(90), end="\r", flush=True)

    def _fetch_classify(self, level: str, src: str) -> pd.DataFrame:
        logger.debug("Fetching index_classify level=%s src=%s", level, src)
        df = self.client.call("index_classify", level=level, src=src)
        if df.empty:
            return df

        cleaned = df.drop_duplicates(subset=["index_code"], keep="last").copy()
        cleaned["level"] = cleaned["level"].fillna(level)
        if level == "L1":
            cleaned["parent_code"] = cleaned["parent_code"].fillna("0")
        cleaned["src"] = cleaned["src"].fillna(src)
        cleaned["index_code"] = cleaned["index_code"].astype(str)
        cleaned["industry_name"] = cleaned["industry_name"].astype(str)
        cleaned["parent_code"] = cleaned["parent_code"].astype(str)
        cleaned["industry_code"] = cleaned["industry_code"].fillna(cleaned["index_code"])

        for column in self._classify_columns():
            if column not in cleaned.columns:
                cleaned[column] = pd.NA

        return cleaned[self._classify_columns()]

    def _fetch_members(self, codes_by_level: Dict[str, List[str]], src: str) -> pd.DataFrame:
        if not codes_by_level:
            return pd.DataFrame(columns=self._member_columns())

        frames = []
        total = sum(len(codes) for codes in codes_by_level.values())
        processed = 0
        is_new = self.incremental.get("is_new", "Y")

        for level, codes in codes_by_level.items():
            key = f"l{level[-1]}_code"
            for code in codes:
                processed += 1
                params = {key: code, "is_new": is_new}
                logger.debug("Fetching index_member_all for %s=%s", key, code)
                df = self.client.call("index_member_all", **params)
                if df.empty:
                    self._render_progress(f"members[{code}]", processed, total, 0)
                    continue
                df = df.copy()
                df["board_code"] = code
                df["level"] = level
                df["is_new"] = df["is_new"].fillna(is_new)
                frames.append(df)
                self._render_progress(f"members[{code}]", processed, total, len(df))
        print()

        if not frames:
            return pd.DataFrame(columns=self._member_columns())

        combined = pd.concat(frames, ignore_index=True)
        for column in self._member_columns():
            if column not in combined.columns:
                combined[column] = pd.NA
        combined = combined[self._member_columns()]
        return combined.drop_duplicates(subset=["board_code", "ts_code", "in_date"], keep="last")

    @staticmethod
    def _member_columns() -> List[str]:
        return [
            "board_code",
            "level",
            "l1_code",
            "l1_name",
            "l2_code",
            "l2_name",
            "l3_code",
            "l3_name",
            "ts_code",
            "name",
            "in_date",
            "out_date",
            "is_new",
        ]

    def _classify_columns(self) -> List[str]:
        return [
            "index_code",
            "industry_name",
            "parent_code",
            "level",
            "industry_code",
            "is_pub",
            "src",
        ]


class BoardsDailyCollector(BaseCollector):
    """按日采集申万行业指数行情。"""

    module = "boards_daily"
    table_name = "sw_daily"
    DEFAULT_LEVELS: Sequence[str] = ("L1", "L2", "L3")
    DEFAULT_WINDOW_DAYS = 90
    RATE_LIMIT_SECONDS = 6.1

    def collect(self) -> Dict[str, pd.DataFrame]:
        self.log_start()

        levels = self._determine_levels()
        codes_by_level = self._load_board_codes(levels)
        start_date, end_date = self._resolve_date_range()
        window_days = int(self.incremental.get("window_days", self.DEFAULT_WINDOW_DAYS))

        frames: List[pd.DataFrame] = []
        total_boards = sum(len(codes) for codes in codes_by_level.values())
        processed = 0

        for level in levels:
            codes = codes_by_level.get(level, [])
            for code in codes:
                processed += 1
                daily = self._fetch_sw_daily(code, level, start_date, end_date, window_days)
                if daily is not None and not daily.empty:
                    frames.append(daily)
                self._render_progress(
                    code,
                    processed,
                    total_boards,
                    len(daily) if daily is not None else 0,
                )

        if frames:
            combined = pd.concat(frames, ignore_index=True)
        else:
            combined = pd.DataFrame(columns=self._output_columns())

        combined = combined[self._output_columns()]
        print()
        self.log_end([self.table_name])
        return {self.table_name: combined}

    def _determine_levels(self) -> Sequence[str]:
        raw = self.incremental.get("levels")
        if raw is None:
            return self.DEFAULT_LEVELS
        if isinstance(raw, str):
            tokens = [item.strip().upper() for item in raw.split(",") if item.strip()]
        else:
            tokens = [str(item).strip().upper() for item in raw if str(item).strip()]
        levels = [token for token in tokens if token in self.DEFAULT_LEVELS]
        return levels or self.DEFAULT_LEVELS

    def _load_board_codes(self, levels: Sequence[str]) -> Dict[str, List[str]]:
        codes: Dict[str, List[str]] = {level: [] for level in levels}
        helper = BoardsCollector(self.client, incremental=self.incremental)
        src = str(self.incremental.get("boards_src") or self.incremental.get("src") or "SW2021")
        for level in levels:
            df = helper._fetch_classify(level, src)
            if df.empty:
                continue
            extracted = df["index_code"].dropna().astype(str).unique().tolist()
            codes[level] = extracted
        return codes

    def _resolve_date_range(self) -> tuple[str, str]:
        start = self.incremental.get("start_date") or self.incremental.get("trade_date")
        end = self.incremental.get("end_date") or start
        if not start or not end:
            raise ValueError("boards_daily 模块需要指定 start_date/end_date 或 trade_date")
        start_str = str(start)
        end_str = str(end)
        if start_str > end_str:
            start_str, end_str = end_str, start_str
        return start_str, end_str

    def _fetch_sw_daily(
        self,
        ts_code: str,
        level: str,
        start_date: str,
        end_date: str,
        window_days: int,
    ) -> Optional[pd.DataFrame]:
        windows = list(self._iter_windows(start_date, end_date, window_days))
        frames: List[pd.DataFrame] = []

        for idx, (window_start, window_end) in enumerate(windows, start=1):
            df = self.client.call(
                "sw_daily",
                ts_code=ts_code,
                start_date=window_start,
                end_date=window_end,
            )
            if df is None or df.empty:
                time.sleep(self.RATE_LIMIT_SECONDS)
                continue
            df = df.copy()
            df["level"] = level
            frames.append(df)
            self._render_progress(
                f"{ts_code}[{idx}/{len(windows)}]",
                idx,
                len(windows),
                len(df),
            )
            time.sleep(self.RATE_LIMIT_SECONDS)

        if frames:
            combined = pd.concat(frames, ignore_index=True)
            combined = self._finalize_daily(combined)
            combined["ts_code"] = ts_code
            combined["level"] = level
            existing = self._read_existing_daily(ts_code)
            if existing is not None and not existing.empty:
                combined = pd.concat([existing, combined], ignore_index=True)
                combined = combined.drop_duplicates(subset=["ts_code", "trade_date"], keep="last")
            return combined
        return None

    def _read_existing_daily(self, ts_code: str) -> Optional[pd.DataFrame]:
        path = self._daily_path(ts_code)
        if not path.exists():
            return None
        try:
            return pd.read_parquet(path)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to read existing sw_daily %s: %s", path, exc)
            return None

    def _daily_path(self, ts_code: str) -> Path:
        return RAW_DATA_DIR / "boards_daily" / "sw_daily" / f"{ts_code}.parquet"

    def _iter_windows(self, start: str, end: str, window_days: int) -> Iterable[tuple[str, str]]:
        start_dt = datetime.strptime(start, "%Y%m%d")
        end_dt = datetime.strptime(end, "%Y%m%d")
        delta = timedelta(days=window_days - 1)
        current = start_dt
        while current <= end_dt:
            window_end = min(current + delta, end_dt)
            yield current.strftime("%Y%m%d"), window_end.strftime("%Y%m%d")
            current = window_end + timedelta(days=1)

    def _finalize_daily(self, df: pd.DataFrame) -> pd.DataFrame:
        columns = self._output_columns()
        for column in columns:
            if column not in df.columns:
                df[column] = pd.NA
        df = df.drop_duplicates(subset=["ts_code", "trade_date"])
        return df[columns]

    def _output_columns(self) -> List[str]:
        return [
            "ts_code",
            "trade_date",
            "name",
            "open",
            "low",
            "high",
            "close",
            "change",
            "pct_change",
            "vol",
            "amount",
            "pe",
            "pb",
            "float_mv",
            "total_mv",
            "level",
        ]

    def _render_progress(self, label: str, current: int, total: int, rows: int) -> None:
        total_str = total if total else "?"
        message = f"{self.module}:{label} {current}/{total_str} rows={rows}"
        print(message.ljust(90), end="\r", flush=True)

