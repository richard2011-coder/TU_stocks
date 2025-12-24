"""带去重逻辑的数据持久化工具。"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Iterable, Optional, Sequence

import pandas as pd

from .utils import ensure_directory, strip_html


logger = logging.getLogger(__name__)


class DataStorage:
    """管理数据合并、去重并输出单文件格式。"""

    def __init__(self, *, raw_path: Path, csv_path: Path) -> None:
        self.raw_path = raw_path
        self.csv_path = csv_path

    def save(
        self,
        module: str,
        table: str,
        df: pd.DataFrame,
        *,
        primary_keys: Optional[Iterable[str]] = None,
        sort_by: Optional[Iterable[str]] = None,
        partition_by: Optional[Sequence[str]] = None,
    ) -> None:
        if df is None or df.empty:
            logger.info("%s/%s 无数据，跳过写入", module, table)
            return

        if partition_by:
            missing = [col for col in partition_by if col not in df.columns]
            if missing:
                logger.warning(
                    "Partition columns %s missing for %s/%s; skipping partitioned save",
                    missing,
                    module,
                    table,
                )
                return
            total_rows = 0
            partition_count = 0
            for keys, group in df.groupby(list(partition_by), dropna=False):
                if group.empty:
                    continue
                key_tuple = keys if isinstance(keys, tuple) else (keys,)
                file_stem = self._compose_file_stem(key_tuple)
                # 避免 module/table 双重目录，当表名等于模块名时只用模块目录
                if table == module:
                    raw_dir = self.raw_path / module
                    csv_dir = self.csv_path / module
                else:
                    raw_dir = self.raw_path / module / table
                    csv_dir = self.csv_path / module / table
                rows = self._store_dataframe(
                    raw_dir,
                    csv_dir,
                    file_stem,
                    group,
                    primary_keys=primary_keys,
                    sort_by=sort_by,
                )
                if rows is not None:
                    total_rows += rows
                    partition_count += 1
            if partition_count:
                    logger.info(
                        "已写入 %s/%s ，分区数: %d，合计行数: %d",
                        module,
                        table,
                        partition_count,
                        total_rows,
                    )
            return

        raw_dir = self.raw_path / module
        csv_dir = self.csv_path / module
        file_stem = f"{table}_all"
        rows = self._store_dataframe(
            raw_dir,
            csv_dir,
            file_stem,
            df,
            primary_keys=primary_keys,
            sort_by=sort_by,
        )
        if rows is not None:
            logger.info("已写入 %s/%s，行数: %d", module, table, rows)

    def _store_dataframe(
        self,
        raw_dir: Path,
        csv_dir: Path,
        file_stem: str,
        df: pd.DataFrame,
        *,
        primary_keys: Optional[Iterable[str]],
        sort_by: Optional[Iterable[str]],
    ) -> Optional[int]:
        ensure_directory(raw_dir)
        ensure_directory(csv_dir)

        parquet_path = raw_dir / f"{file_stem}.parquet"
        csv_path = csv_dir / f"{file_stem}.csv"

        merged = self._merge_existing(parquet_path, df, primary_keys)

        sort_columns: Sequence[str] = tuple(sort_by or ())
        if not sort_columns and primary_keys:
            sort_columns = tuple(primary_keys)

        available_sort = [col for col in sort_columns if col in merged.columns]
        if available_sort:
            merged = merged.sort_values(available_sort)

        merged = merged.reset_index(drop=True)

        if "content" in merged.columns:
            merged["content"] = merged["content"].map(strip_html)
            merged.loc[merged["content"] == "", "content"] = pd.NA

        self._write_parquet(parquet_path, merged)
        self._write_csv(csv_path, merged)
        return len(merged)

    def _merge_existing(
        self,
        parquet_path: Path,
        df: pd.DataFrame,
        primary_keys: Optional[Iterable[str]],
    ) -> pd.DataFrame:
        existing = self._read_existing(parquet_path)
        if existing is not None and not existing.empty:
            combined = pd.concat([existing, df], ignore_index=True)
        else:
            combined = df

        if primary_keys:
            combined = combined.drop_duplicates(subset=list(primary_keys), keep="last")
        else:
            combined = combined.drop_duplicates()
        return combined.reset_index(drop=True)

    def _read_existing(self, parquet_path: Path) -> Optional[pd.DataFrame]:
        if not parquet_path.exists():
            return None
        try:
            return pd.read_parquet(parquet_path)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to load parquet %s: %s", parquet_path, exc)
            return None

    def _write_parquet(self, path: Path, df: pd.DataFrame) -> None:
        try:
            df.to_parquet(path, index=False)
            logger.debug("Wrote Parquet %s", path)
        except ImportError as exc:  # pragma: no cover
            logger.error("pyarrow or fastparquet is required to write parquet: %s", exc)

    def _write_csv(self, path: Path, df: pd.DataFrame) -> None:
        df.to_csv(path, index=False)
        logger.debug("Wrote CSV %s", path)

    @staticmethod
    def _compose_file_stem(keys: Sequence[object]) -> str:
        parts = []
        for key in keys:
            if pd.isna(key):
                parts.append("unknown")
            else:
                parts.append(str(key).replace("/", "_"))
        return "__".join(parts) if parts else "default"

