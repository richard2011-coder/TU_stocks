"""采集器模块。

提供两种类型的采集器：
1. 通用采集器：基于 Schema 自动生成，适用于简单查询模式
2. 专用采集器：针对复杂逻辑的手工实现（boards, news 等）
"""

from __future__ import annotations

from typing import Dict, Type

from .base import BaseCollector, SchemaCollector
from .boards import BoardsCollector, BoardsDailyCollector
from .news import NewsCollector
from .support import SupportCollector
from .boards_ths import BoardsThsCollector

from ..api.schemas import (
    APISchema,
    STOCK_BASIC,
    STOCK_COMPANY,
    DAILY,
    DAILY_BASIC,
    REPORT_RC,
    STK_FACTOR_PRO,
    STK_NINETURN,
    CYQ_PERF,
    CYQ_CHIPS,
    STK_AUCTION_O,
    STK_AUCTION_C,
    STK_AUCTION_LIVE,
    MARGIN_DETAIL,
    MONEYFLOW,
    THS_INDEX,
    THS_MEMBER,
)


def create_schema_collector(schema: APISchema) -> Type[SchemaCollector]:
    """根据 Schema 动态创建采集器类。
    
    Args:
        schema: API Schema 定义
        
    Returns:
        SchemaCollector 子类
    """
    class _GeneratedCollector(SchemaCollector):
        pass
    
    _GeneratedCollector.schema = schema
    _GeneratedCollector.module = schema.module
    _GeneratedCollector.__name__ = f"{schema.module.title().replace('_', '')}Collector"
    _GeneratedCollector.__qualname__ = _GeneratedCollector.__name__
    
    return _GeneratedCollector


# =============================================================================
# 采集器注册表
# =============================================================================

# 通用采集器（基于 Schema 自动生成）
StockBasicCollector = create_schema_collector(STOCK_BASIC)
StockCompanyCollector = create_schema_collector(STOCK_COMPANY)
DailyBasicCollector = create_schema_collector(DAILY_BASIC)
DailyQuoteCollector = create_schema_collector(DAILY)
ReportRcCollector = create_schema_collector(REPORT_RC)
StkFactorProCollector = create_schema_collector(STK_FACTOR_PRO)
StkNineturnCollector = create_schema_collector(STK_NINETURN)
CyqPerfCollector = create_schema_collector(CYQ_PERF)
CyqChipsCollector = create_schema_collector(CYQ_CHIPS)
StkAuctionOCollector = create_schema_collector(STK_AUCTION_O)
StkAuctionCCollector = create_schema_collector(STK_AUCTION_C)
StkAuctionLiveCollector = create_schema_collector(STK_AUCTION_LIVE)
MarginDetailCollector = create_schema_collector(MARGIN_DETAIL)
MoneyflowCollector = create_schema_collector(MONEYFLOW)
ThsIndexCollector = create_schema_collector(THS_INDEX)
ThsMemberCollector = create_schema_collector(THS_MEMBER)

# 所有采集器映射（模块名 -> 采集器类）
COLLECTOR_REGISTRY: Dict[str, Type[BaseCollector]] = {
    # 通用采集器
    "stock_basic": StockBasicCollector,
    "stock_company": StockCompanyCollector,
    "daily_basic": DailyBasicCollector,
    "daily_quote": DailyQuoteCollector,
    "report_rc": ReportRcCollector,
    "stk_factor_pro": StkFactorProCollector,
    "stk_nineturn": StkNineturnCollector,
    "cyq_perf": CyqPerfCollector,
    "cyq_chips": CyqChipsCollector,
    "stk_auction_o": StkAuctionOCollector,
    "stk_auction_c": StkAuctionCCollector,
    "stk_auction": StkAuctionLiveCollector,
    "margin_detail": MarginDetailCollector,
    "moneyflow": MoneyflowCollector,
    # 同花顺板块元数据
    "boards_meta": BoardsThsCollector,
    "ths_index": ThsIndexCollector,
    "ths_member": ThsMemberCollector,
    
    # 专用采集器（复杂逻辑）
    "boards": BoardsCollector,
    "boards_daily": BoardsDailyCollector,
    "news": NewsCollector,              # 统一的新闻采集器
    "support": SupportCollector,
}


def get_collector(module: str) -> Type[BaseCollector]:
    """获取指定模块的采集器类。
    
    Args:
        module: 模块名
        
    Returns:
        采集器类
        
    Raises:
        KeyError: 模块不存在
    """
    if module not in COLLECTOR_REGISTRY:
        raise KeyError(f"Unknown module: {module}")
    return COLLECTOR_REGISTRY[module]


__all__ = [
    # 基类
    "BaseCollector",
    "SchemaCollector",
    
    # 工厂函数
    "create_schema_collector",
    "get_collector",
    
    # 注册表
    "COLLECTOR_REGISTRY",
    
    # 通用采集器
    "StockBasicCollector",
    "StockCompanyCollector",
    "DailyBasicCollector",
    "DailyQuoteCollector",
    "ReportRcCollector",
    "CyqPerfCollector",
    "CyqChipsCollector",
    "StkAuctionOCollector",
    "StkAuctionCCollector",
    "StkAuctionLiveCollector",
    "MarginDetailCollector",
    "MoneyflowCollector",
    
    # 专用采集器
    "BoardsCollector",
    "BoardsDailyCollector",
    "NewsCollector",
    "SupportCollector",
]
