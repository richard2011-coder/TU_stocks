"""新闻与快讯采集器。"""

from __future__ import annotations

import logging
from datetime import datetime, time, timedelta
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import pandas as pd

from .base import BaseCollector
from ..utils import ensure_columns, hash_title, normalize_datetime, strip_html


logger = logging.getLogger(__name__)


STOCK_NEWS_SOURCE_CHOICES: Tuple[Tuple[str, str], ...] = (
    ("sina", "新浪财经"),
    ("wallstreetcn", "华尔街见闻"),
    ("10jqka", "同花顺"),
    ("eastmoney", "东方财富"),
    ("yuncaijing", "云财经"),
    ("fenghuang", "凤凰新闻"),
    ("jinrongjie", "金融界"),
    ("cls", "财联社"),
    ("yicai", "第一财经"),
)

STOCK_NEWS_SOURCE_CODES: Tuple[str, ...] = tuple(code for code, _ in STOCK_NEWS_SOURCE_CHOICES)
_STOCK_NEWS_SOURCE_SET = set(STOCK_NEWS_SOURCE_CODES)


class _BaseNewsCollector(BaseCollector):
    """封装多源新闻抓取与字段整理的通用逻辑。"""
    required_columns = ("pub_time", "title", "content", "src")
    default_fields = "datetime,title,content,url,ts_code,src"
    default_limit = 400
    max_limit = 1500
    split_sources = False

    def __init__(self, *args, sources: Iterable[str], **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._sources = list(sources)

    def collect(self) -> Dict[str, pd.DataFrame]:
        self.log_start()
        frames: List[Tuple[str, pd.DataFrame]] = []
        for src in self._sources:
            df = self._fetch_source(src)
            if df is None or df.empty:
                continue
            frames.append((src, self._finalize_frame(df)))

        if not frames:
            empty = self._finalize_frame(pd.DataFrame())
            tables = {self.table_name: empty}
        elif self.split_sources:
            tables = {
                f"{self.table_name}_{src}": frame.sort_values(by="pub_time", ascending=False)
                for src, frame in frames
            }
        else:
            combined = pd.concat([frame for _, frame in frames], ignore_index=True)
            combined = self._finalize_frame(combined)
            tables = {self.table_name: combined.sort_values(by="pub_time", ascending=False)}
        self.log_end(tables.keys())
        return tables

    def _params(self) -> Dict[str, str]:
        params: Dict[str, str] = {}
        for key in ("start_date", "end_date", "start_time", "end_time"):
            value = self.incremental.get(key)
            if value:
                params[key] = str(value)
        return params

    def _finalize_frame(self, df: pd.DataFrame) -> pd.DataFrame:
        df = ensure_columns(df, self.required_columns)
        df = normalize_datetime(df, "pub_time")
        title_hash = df["title"].fillna("").map(hash_title)
        df = df.assign(title_hash=title_hash)
        df = df.drop_duplicates(subset=["pub_time", "title_hash"])
        df = df.reset_index(drop=True)
        return df[["pub_time", "title", "content", "src"]]

    def _render_progress(
        self,
        source: str,
        batch_index: int,
        total_batches: Optional[int],
        batch_size: int,
        *,
        cumulative: int,
        done: bool = False,
    ) -> None:
        total_str = f"{total_batches}" if total_batches is not None else "?"
        label = f"{self.module}:{source} batch {batch_index}/{total_str} rows+={batch_size}".ljust(70)
        suffix = f" total={cumulative}" + (" (done)" if done else "")
        print(label + suffix, end="\n" if done else "\r", flush=True)

    @staticmethod
    def _normalize_datetime(value: Optional[str], *, is_end: bool) -> Optional[str]:
        if not value:
            return None

        raw = value.strip()
        if not raw:
            return None

        # Try ISO format first (YYYY-MM-DD HH:MM:SS)
        try:
            parsed = datetime.fromisoformat(raw)
            return parsed.strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            pass

        digits = "".join(ch for ch in raw if ch.isdigit())
        try:
            if len(digits) == 14:
                parsed = datetime.strptime(digits, "%Y%m%d%H%M%S")
            elif len(digits) == 8:
                parsed_date = datetime.strptime(digits, "%Y%m%d").date()
                parsed = datetime.combine(
                    parsed_date,
                    time(23, 59, 59) if is_end else time(0, 0, 0),
                )
            else:
                logger.debug("Unsupported datetime format '%s'", value)
                return None
        except ValueError:
            logger.debug("Failed to parse datetime '%s'", value)
            return None

        return parsed.strftime("%Y-%m-%d %H:%M:%S")


class StockNewsCollector(_BaseNewsCollector):
    """负责采集个股相关新闻与快讯。"""
    module = "stock_news"
    table_name = "news"
    default_limit = 1000
    max_limit = 1500
    split_sources = True

    def __init__(self, *args, **kwargs):
        incremental: Dict[str, object] = dict(kwargs.get("incremental") or {})
        raw_sources = incremental.pop("stock_news_sources", None)
        sources = self._normalize_sources(raw_sources)
        kwargs = {**kwargs, "incremental": incremental}
        super().__init__(*args, sources=sources, **kwargs)

    @staticmethod
    def _normalize_sources(raw: Optional[object]) -> Sequence[str]:
        if raw is None:
            return STOCK_NEWS_SOURCE_CODES

        if isinstance(raw, str):
            candidates: Iterable[str] = [raw]
        elif isinstance(raw, Sequence):
            candidates = raw  # type: ignore[assignment]
        else:
            candidates = [str(raw)]

        normalized: List[str] = []
        seen = set()
        for item in candidates:
            code = str(item).strip().lower()
            if code in _STOCK_NEWS_SOURCE_SET and code not in seen:
                normalized.append(code)
                seen.add(code)

        return normalized or STOCK_NEWS_SOURCE_CODES

    def _fetch_source(self, source: str) -> pd.DataFrame:
        params = self._params()
        logger.debug("Fetching %s stock news with raw params %s", source, params)

        start_raw = params.get("start_time") or params.get("start_date")
        end_raw = params.get("end_time") or params.get("end_date")

        start_date = self._normalize_datetime(start_raw, is_end=False)
        end_date = self._normalize_datetime(end_raw, is_end=True)

        if not start_date or not end_date:
            logger.debug("Skipping %s due to missing normalized time range", source)
            return pd.DataFrame(columns=self.required_columns)

        start_dt = datetime.strptime(start_date, "%Y-%m-%d %H:%M:%S")
        end_dt = datetime.strptime(end_date, "%Y-%m-%d %H:%M:%S")

        frames: List[pd.DataFrame] = []
        current = start_dt
        day_index = 0
        total_rows = 0

        while current <= end_dt:
            day_start = current.replace(hour=0, minute=0, second=0)
            day_end = min(day_start.replace(hour=23, minute=59, second=59), end_dt)

            df = self._fetch_day(source, day_start, day_end)
            if df is not None and not df.empty:
                frames.append(df)
                total_rows += len(df)

            day_index += 1
            self._render_progress(
                source,
                day_index,
                None,
                len(df) if df is not None else 0,
                cumulative=total_rows,
            )

            current = day_start + timedelta(days=1)

        if day_index:
            self._render_progress(
                source,
                day_index,
                day_index,
                0,
                cumulative=total_rows,
                done=True,
            )

        if frames:
            return pd.concat(frames, ignore_index=True)
        return pd.DataFrame(columns=self.required_columns)

    def _fetch_day(self, source: str, day_start: datetime, day_end: datetime) -> pd.DataFrame:
        raw_limit = int(self.incremental.get("limit", self.default_limit))
        limit = max(1, min(raw_limit, self.max_limit))
        offset = 0
        batches: List[pd.DataFrame] = []
        batch_index = 0
        total_rows = 0

        while True:
            df = self._call_endpoint_day(
                source,
                day_start.strftime("%Y-%m-%d %H:%M:%S"),
                day_end.strftime("%Y-%m-%d %H:%M:%S"),
                limit=limit,
                offset=offset,
            )
            if df is None or df.empty:
                break

            df = df.copy()
            if "datetime" in df.columns and "pub_time" not in df.columns:
                df = df.rename(columns={"datetime": "pub_time"})
            df["src"] = source
            if "content" not in df.columns:
                df["content"] = pd.NA
            else:
                df["content"] = df["content"].map(strip_html)
                df.loc[df["content"] == "", "content"] = pd.NA

            batches.append(df)

            batch_index += 1
            total_rows += len(df)
            self._render_progress(
                source,
                batch_index,
                None,
                len(df),
                cumulative=total_rows,
            )

            if len(df) < limit:
                break
            offset += limit

        if batch_index:
            self._render_progress(
                source,
                batch_index,
                batch_index,
                0,
                cumulative=total_rows,
                done=True,
            )

        if batches:
            return pd.concat(batches, ignore_index=True)
        return pd.DataFrame(columns=self.required_columns)

    def _call_endpoint_day(
        self,
        source: str,
        start_date: str,
        end_date: str,
        *,
        limit: int,
        offset: int,
    ) -> pd.DataFrame:
        kwargs: Dict[str, str] = {}
        fields = self.incremental.get("fields") or self.default_fields
        if fields:
            kwargs["fields"] = fields
        return self.client.call(
            "news",
            src=source,
            start_date=start_date,
            end_date=end_date,
            limit=limit,
            offset=offset,
            **kwargs,
        )


class MacroNewsCollector(_BaseNewsCollector):
    """负责采集宏观新闻与重大资讯。"""
    module = "macro_news"
    table_name = "macro_news"
    default_fields = "pub_time,title,content,url,src"
    default_limit = 400
    max_limit = 400
    split_sources = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, sources=("major_news",), **kwargs)

    def _fetch_source(self, source: str) -> pd.DataFrame:
        params = self._params()
        logger.debug("Fetching macro news with raw params %s", params)

        start_raw = params.get("start_time") or params.get("start_date")
        end_raw = params.get("end_time") or params.get("end_date")

        start_date = self._normalize_datetime(start_raw, is_end=False)
        end_date = self._normalize_datetime(end_raw, is_end=True)

        if not start_date or not end_date:
            logger.debug("Skipping macro news due to missing normalized time range")
            return pd.DataFrame(columns=self.required_columns)

        start_dt = datetime.strptime(start_date, "%Y-%m-%d %H:%M:%S")
        end_dt = datetime.strptime(end_date, "%Y-%m-%d %H:%M:%S")

        frames: List[pd.DataFrame] = []
        total_rows = 0
        day_index = 0

        current = start_dt.date()
        end_date_only = end_dt.date()

        while current <= end_date_only:
            day_start = datetime.combine(current, time(0, 0, 0))
            day_end = datetime.combine(current, time(23, 59, 59))
            if day_start < start_dt:
                day_start = start_dt
            if day_end > end_dt:
                day_end = end_dt

            df = self._call_endpoint_day(day_start, day_end)
            rows = 0
            if df is not None and not df.empty:
                df = df.copy()
                if "datetime" in df.columns and "pub_time" not in df.columns:
                    df = df.rename(columns={"datetime": "pub_time"})
                if "src" not in df.columns:
                    df["src"] = pd.NA
                if "content" not in df.columns:
                    df["content"] = pd.NA
                else:
                    df["content"] = df["content"].map(strip_html)
                    df.loc[df["content"] == "", "content"] = pd.NA
                frames.append(df)
                rows = len(df)
                total_rows += rows

            day_index += 1
            self._render_progress(
                "major_news",
                day_index,
                None,
                rows,
                cumulative=total_rows,
            )

            if current == end_date_only:
                break
            current = current + timedelta(days=1)

        if day_index:
            self._render_progress(
                "major_news",
                day_index,
                day_index,
                0,
                cumulative=total_rows,
                done=True,
            )

        if frames:
            return pd.concat(frames, ignore_index=True)
        return pd.DataFrame(columns=self.required_columns)

    def _call_endpoint_day(self, start_dt: datetime, end_dt: datetime) -> pd.DataFrame:
        fields = self.incremental.get("fields") or self.default_fields
        kwargs: Dict[str, str] = {}
        if fields:
            kwargs["fields"] = fields
        kwargs["src"] = ""
        return self.client.call(
            "major_news",
            start_date=start_dt.strftime("%Y-%m-%d %H:%M:%S"),
            end_date=end_dt.strftime("%Y-%m-%d %H:%M:%S"),
            **kwargs,
        )

