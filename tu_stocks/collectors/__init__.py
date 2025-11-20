"""采集器模块的导出入口。"""

from .boards import BoardsCollector, BoardsDailyCollector  # noqa: F401
from .news import MacroNewsCollector, StockNewsCollector  # noqa: F401
from .stocks import DailyBasicCollector, StockBasicCollector  # noqa: F401
from .support import SupportCollector  # noqa: F401

