"""采集器基类定义。"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import Dict, Iterable, Mapping, Optional

import pandas as pd

from ..clients import TuShareClient


logger = logging.getLogger(__name__)


class BaseCollector(ABC):
    """为各类数据采集器提供统一接口。"""

    module: str

    def __init__(self, client: TuShareClient, *, incremental: Optional[Mapping[str, object]] = None) -> None:
        self.client = client
        self.incremental = incremental or {}

    @abstractmethod
    def collect(self) -> Dict[str, pd.DataFrame]:
        """从远端接口拉取数据，并返回表名到 DataFrame 的映射。"""

    def log_start(self) -> None:
        logger.info("Starting collector %s", self.__class__.__name__)

    def log_end(self, tables: Iterable[str]) -> None:
        joined = ", ".join(tables)
        logger.info("Collector %s completed with tables: %s", self.__class__.__name__, joined)

