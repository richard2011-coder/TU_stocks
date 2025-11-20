"""数据管线使用的通用工具函数。"""

from __future__ import annotations

import hashlib
import logging
import re
from html import unescape
from pathlib import Path
from typing import Iterable, Optional

import pandas as pd


logger = logging.getLogger(__name__)


_SCRIPT_STYLE_PATTERN = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_TAG_PATTERN = re.compile(r"<[^>]+>")

def ensure_directory(path: Path) -> None:
    if not path.exists():
        logger.debug("Creating directory %s", path)
        path.mkdir(parents=True, exist_ok=True)


def hash_title(title: str) -> str:
    return hashlib.sha256(title.strip().encode("utf-8")).hexdigest()


def normalize_datetime(df: pd.DataFrame, column: str) -> pd.DataFrame:
    if column in df.columns:
        series = df[column]
        if not isinstance(series, pd.Series):
            series = pd.Series(series)

        stringified = series.astype(str).str.strip()
        stringified = stringified.replace({"": pd.NA, "NaT": pd.NA})

        converted = pd.to_datetime(stringified, errors="coerce", format="mixed")
        try:
            converted = converted.dt.tz_localize(None)
        except TypeError:
            pass

        df[column] = converted
    return df


def ensure_columns(df: pd.DataFrame, columns: Iterable[str]) -> pd.DataFrame:
    for column in columns:
        if column not in df.columns:
            df[column] = pd.NA
    return df


def strip_html(text: Optional[object]) -> str:
    if text is None:
        return ""

    try:
        if pd.isna(text):  # type: ignore[arg-type]
            return ""
    except TypeError:
        pass

    raw = str(text).strip()
    if not raw:
        return ""

    without_scripts = _SCRIPT_STYLE_PATTERN.sub(" ", raw)
    unescaped = unescape(without_scripts)
    without_tags = _TAG_PATTERN.sub(" ", unescaped)
    cleaned = re.sub(r"\s+", " ", without_tags).strip()
    return cleaned

