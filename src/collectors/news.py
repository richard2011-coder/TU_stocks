"""新闻采集器 - 按月份采集和存储。

存储结构:
    data/news/{年月}/{来源}.parquet
    data/news/2024-01/sina.parquet
    data/news/2024-01/major_news.parquet
"""

from __future__ import annotations

import logging
from calendar import monthrange
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import pandas as pd

from .base import BaseCollector
from ..api.schemas import NEWS_SOURCES, NEWS_SOURCE_CODES
from ..config import RAW_DATA_DIR, CSV_DATA_DIR
from ..utils import ensure_columns, ensure_directory, hash_title, normalize_datetime, strip_html


logger = logging.getLogger(__name__)


class NewsCollector(BaseCollector):
    """统一新闻采集器，按月份采集和存储。
    
    特点：
    - 合并 stock_news 和 macro_news
    - 按月份分文件存储
    - 每个月份采集完立即存储并去重
    """

    module = "news"
    
    # 新闻字段（API 实际返回：datetime, content, title）
    REQUIRED_COLUMNS = ("pub_time", "title", "content", "src")
    DEFAULT_FIELDS = "datetime,title,content"  # 仅请求实际存在的字段
    DEFAULT_LIMIT = 1000
    MAX_LIMIT = 1500

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # 解析来源
        raw_sources = self.incremental.pop("news_sources", None)
        self._sources = self._normalize_sources(raw_sources)

    @staticmethod
    def _normalize_sources(raw: Optional[object]) -> List[str]:
        """解析新闻来源配置。"""
        if raw is None:
            return list(NEWS_SOURCE_CODES)

        if isinstance(raw, str):
            candidates = [raw]
        elif isinstance(raw, Sequence):
            candidates = list(raw)
        else:
            candidates = [str(raw)]

        valid_sources = set(NEWS_SOURCE_CODES)
        normalized: List[str] = []
        seen = set()
        for item in candidates:
            code = str(item).strip().lower()
            if code in valid_sources and code not in seen:
                normalized.append(code)
                seen.add(code)

        return normalized or list(NEWS_SOURCE_CODES)

    def collect(self) -> Dict[str, pd.DataFrame]:
        """按月份采集新闻数据。"""
        self.log_start()
        
        # 解析日期范围
        months = self._parse_month_range()
        if not months:
            logger.warning("No valid date range provided")
            self.log_end(["news"])
            return {"news": pd.DataFrame()}
        
        print(f"将采集 {len(months)} 个月份，来源: {', '.join(self._sources)}")
        
        # 按月份采集
        for month_idx, (year, month, start_day, end_day) in enumerate(months, 1):
            month_str = f"{year}-{month:02d}"
            print(f"\n[{month_idx}/{len(months)}] 处理月份: {month_str} (日期: {start_day}~{end_day})")
            
            # 按来源采集该月数据
            for source in self._sources:
                df = self._fetch_month_source(year, month, start_day, end_day, source)
                if df is not None and not df.empty:
                    self._save_month_source(year, month, source, df)
                    print(f"  {source}: 已存储 {len(df)} 条")
                else:
                    print(f"  {source}: 无数据")
        
        self.log_end(["news"])
        # 返回空 DataFrame，因为数据已按月份存储
        return {"news": pd.DataFrame()}

    def _parse_month_range(self) -> List[Tuple[int, int, int, int]]:
        """解析日期范围，返回月份列表。
        
        Returns:
            [(year, month, start_day, end_day), ...]
        """
        start_raw = self.incremental.get("start_date") or self.incremental.get("trade_date")
        end_raw = self.incremental.get("end_date") or start_raw
        
        if not start_raw:
            return []
        
        try:
            start_dt = datetime.strptime(str(start_raw)[:8], "%Y%m%d")
            end_dt = datetime.strptime(str(end_raw)[:8], "%Y%m%d")
        except ValueError as e:
            logger.error("Invalid date format: %s", e)
            return []
        
        if start_dt > end_dt:
            start_dt, end_dt = end_dt, start_dt
        
        months = []
        current = start_dt.replace(day=1)
        
        while current <= end_dt:
            year, month = current.year, current.month
            _, last_day = monthrange(year, month)
            
            # 确定该月的实际起止日
            if current.year == start_dt.year and current.month == start_dt.month:
                start_day = start_dt.day
            else:
                start_day = 1
            
            if current.year == end_dt.year and current.month == end_dt.month:
                end_day = end_dt.day
            else:
                end_day = last_day
            
            months.append((year, month, start_day, end_day))
            
            # 下个月
            if month == 12:
                current = current.replace(year=year + 1, month=1)
            else:
                current = current.replace(month=month + 1)
        
        return months

    def _fetch_month_source(
        self,
        year: int,
        month: int,
        start_day: int,
        end_day: int,
        source: str,
    ) -> Optional[pd.DataFrame]:
        """采集指定月份的指定来源数据。"""
        frames: List[pd.DataFrame] = []
        
        # 遍历该月的每一天
        current_day = start_day
        _, last_day = monthrange(year, month)
        end_day = min(end_day, last_day)
        
        while current_day <= end_day:
            day_start = datetime(year, month, current_day, 0, 0, 0)
            day_end = datetime(year, month, current_day, 23, 59, 59)
            
            df = self._fetch_day(source, day_start, day_end)
            if df is not None and not df.empty:
                frames.append(df)
            
            current_day += 1
        
        if frames:
            combined = pd.concat(frames, ignore_index=True)
            return self._finalize_frame(combined)
        return None

    def _fetch_day(self, source: str, day_start: datetime, day_end: datetime) -> Optional[pd.DataFrame]:
        """采集单天单来源的数据。"""
        batches: List[pd.DataFrame] = []
        
        if source == "major_news":
            # major_news 接口：单次最大 400 行，返回 title, pub_time, src(来源网站), content
            # src 是可选输入参数（筛选来源），这里获取所有来源
            try:
                df = self.client.call(
                    "major_news",
                    start_date=day_start.strftime("%Y-%m-%d %H:%M:%S"),
                    end_date=day_end.strftime("%Y-%m-%d %H:%M:%S"),
                    fields="pub_time,title,content,src",
                )
                if df is not None and not df.empty:
                    df = df.copy()
                    # major_news 返回的 src 是来源网站名（如"新浪财经"），保留它
                    if "content" not in df.columns:
                        df["content"] = pd.NA
                    else:
                        df["content"] = df["content"].map(strip_html)
                        df.loc[df["content"] == "", "content"] = pd.NA
                    batches.append(df)
            except Exception as exc:
                logger.warning("major_news fetch failed on %s: %s", day_start.date(), exc)
        else:
            # news 接口：单次最大 1500 行，支持分页
            limit = int(self.incremental.get("limit", self.DEFAULT_LIMIT))
            limit = max(1, min(limit, self.MAX_LIMIT))
            offset = 0
            
            while True:
                try:
                    df = self.client.call(
                        "news",
                        src=source,
                        start_date=day_start.strftime("%Y-%m-%d %H:%M:%S"),
                        end_date=day_end.strftime("%Y-%m-%d %H:%M:%S"),
                        limit=limit,
                        offset=offset,
                        fields=self.DEFAULT_FIELDS,
                    )
                except Exception as exc:
                    logger.warning("News fetch failed for %s on %s: %s", source, day_start.date(), exc)
                    break
                
                if df is None or df.empty:
                    break
                
                df = df.copy()
                # news 接口返回 datetime，转为 pub_time
                if "datetime" in df.columns and "pub_time" not in df.columns:
                    df = df.rename(columns={"datetime": "pub_time"})
                # news 接口没有 src 输出，用输入的 source 标识
                df["src"] = source
                
                if "content" not in df.columns:
                    df["content"] = pd.NA
                else:
                    df["content"] = df["content"].map(strip_html)
                    df.loc[df["content"] == "", "content"] = pd.NA
                
                batches.append(df)
                
                if len(df) < limit:
                    break
                offset += limit
        
        if batches:
            return pd.concat(batches, ignore_index=True)
        return None

    def _finalize_frame(self, df: pd.DataFrame) -> pd.DataFrame:
        """清洗和去重数据。"""
        df = ensure_columns(df, self.REQUIRED_COLUMNS)
        df = normalize_datetime(df, "pub_time")
        
        # 计算标题哈希用于去重
        title_hash = df["title"].fillna("").map(hash_title)
        df = df.assign(title_hash=title_hash)
        df = df.drop_duplicates(subset=["pub_time", "title_hash"])
        df = df.reset_index(drop=True)
        
        return df[["pub_time", "title", "content", "src"]]

    def _save_month_source(
        self,
        year: int,
        month: int,
        source: str,
        df: pd.DataFrame,
    ) -> None:
        """存储指定月份来源的数据，与现有数据合并去重。"""
        month_str = f"{year}-{month:02d}"
        
        # 构建路径
        raw_dir = RAW_DATA_DIR / "news" / month_str
        csv_dir = CSV_DATA_DIR / "news" / month_str
        ensure_directory(raw_dir)
        ensure_directory(csv_dir)
        
        parquet_path = raw_dir / f"{source}.parquet"
        csv_path = csv_dir / f"{source}.csv"
        
        # 合并现有数据
        existing = self._read_existing(parquet_path)
        if existing is not None and not existing.empty:
            combined = pd.concat([existing, df], ignore_index=True)
        else:
            combined = df
        
        # 去重
        title_hash = combined["title"].fillna("").map(hash_title)
        combined = combined.assign(title_hash=title_hash)
        combined = combined.drop_duplicates(subset=["pub_time", "title_hash"], keep="last")
        combined = combined.drop(columns=["title_hash"], errors="ignore")
        
        # 排序
        combined = combined.sort_values("pub_time", ascending=False)
        combined = combined.reset_index(drop=True)
        
        # 保存
        combined.to_parquet(parquet_path, index=False)
        combined.to_csv(csv_path, index=False)
        
        logger.debug("Saved %d records to %s", len(combined), parquet_path)

    def _read_existing(self, parquet_path: Path) -> Optional[pd.DataFrame]:
        """读取现有数据。"""
        if not parquet_path.exists():
            return None
        try:
            return pd.read_parquet(parquet_path)
        except Exception as exc:
            logger.warning("Failed to read existing parquet %s: %s", parquet_path, exc)
            return None


# 保持向后兼容的别名
StockNewsCollector = NewsCollector
MacroNewsCollector = NewsCollector
