"""日志初始化工具。"""

from __future__ import annotations

import logging
from logging import Logger
from typing import Optional


def setup_logging(level: int = logging.INFO) -> Logger:
    logging.basicConfig(
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        level=level,
    )
    return logging.getLogger("tu_stocks")

