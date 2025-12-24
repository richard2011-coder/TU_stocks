"""API 接口注册中心。

提供接口 Schema 的统一访问入口，包括：
- 所有可用接口的 Schema 映射
- 菜单显示顺序
- 无需日期参数的模块列表
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from .schemas import (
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
    INDEX_CLASSIFY,
    INDEX_MEMBER_ALL,
    SW_DAILY,
    NEWS,
    TRADE_CAL,
    INDEX_DAILY,
)


# =============================================================================
# 接口注册表
# =============================================================================

# 所有可用的 API Schema（按模块名索引）
ALL_SCHEMAS: Dict[str, APISchema] = {
    "stock_basic": STOCK_BASIC,
    "stock_company": STOCK_COMPANY,
    "daily_basic": DAILY_BASIC,
    "daily_quote": DAILY,
    "report_rc": REPORT_RC,
    "stk_factor_pro": STK_FACTOR_PRO,
    "stk_nineturn": STK_NINETURN,
    "cyq_perf": CYQ_PERF,
    "cyq_chips": CYQ_CHIPS,
    "stk_auction_o": STK_AUCTION_O,
    "stk_auction_c": STK_AUCTION_C,
    "stk_auction": STK_AUCTION_LIVE,
    "margin_detail": MARGIN_DETAIL,
    "moneyflow": MONEYFLOW,
    "boards_meta": THS_INDEX,
    "boards": INDEX_CLASSIFY,          # 板块模块使用多个接口
    "boards_daily": SW_DAILY,
    "news": NEWS,                      # 统一的新闻模块
    "support": TRADE_CAL,              # 支撑模块使用多个接口
}

# 辅助 Schema（不直接作为模块，但被其他模块使用）
AUXILIARY_SCHEMAS: Dict[str, APISchema] = {
    "index_member_all": INDEX_MEMBER_ALL,
    "index_daily": INDEX_DAILY,
}


# =============================================================================
# 菜单配置
# =============================================================================

# 菜单显示顺序和描述
MENU_ORDER: List[Tuple[str, str]] = [
    ("daily_quote", "日线行情（未复权）"),
    ("daily_basic", "每日指标（估值、市值）"),
    ("moneyflow", "个股资金流向"),
    ("margin_detail", "融资融券明细"),
    ("stk_factor_pro", "技术面因子（专业版，精简字段）"),
    ("stk_nineturn", "神奇九转（TD 序列）"),
    ("cyq_perf", "每日筹码胜率"),
    ("cyq_chips", "每日筹码分布"),
    ("stk_auction_o", "开盘集合竞价"),
    ("stk_auction_c", "收盘集合竞价"),
    ("stk_auction", "盘前集合竞价成交"),
    ("report_rc", "卖方盈利预测"),
    ("boards_meta", "同花顺板块元数据"),
    ("stock_basic", "股票基础信息"),
    ("stock_company", "上市公司基本信息"),
    ("boards", "行业与概念板块"),
    ("boards_daily", "行业指数日线"),
    ("news", "新闻与快讯（按月份存储）"),
    ("support", "交易日历与基准指数"),
]

# 无需日期参数的模块
DATELESS_MODULES: frozenset[str] = frozenset({
    "stock_basic",
    "stock_company",
    "boards",
})

# 支持查询模式切换的模块（BY_STOCK / BY_DATE）
SWITCHABLE_MODULES: frozenset[str] = frozenset({
    "daily_basic",
    "daily_quote",
})

# 默认启用的模块
DEFAULT_MODULES: Tuple[str, ...] = (
    "daily_basic",
    "moneyflow",
    "margin_detail",
    "stk_factor_pro",
)


# =============================================================================
# 访问函数
# =============================================================================

def get_schema(module: str) -> APISchema:
    """获取指定模块的 Schema。
    
    Args:
        module: 模块名
        
    Returns:
        APISchema 实例
        
    Raises:
        KeyError: 模块不存在
    """
    if module in ALL_SCHEMAS:
        return ALL_SCHEMAS[module]
    if module in AUXILIARY_SCHEMAS:
        return AUXILIARY_SCHEMAS[module]
    raise KeyError(f"Unknown module: {module}")


def get_menu_items() -> List[Tuple[str, str]]:
    """获取菜单项列表。
    
    Returns:
        (模块名, 描述) 元组列表
    """
    return MENU_ORDER.copy()


def is_dateless(module: str) -> bool:
    """判断模块是否无需日期参数。"""
    return module in DATELESS_MODULES


def is_switchable(module: str) -> bool:
    """判断模块是否支持查询模式切换。"""
    return module in SWITCHABLE_MODULES


def get_rate_limit_config(api_name: str):
    """获取指定 API 的限流配置。
    
    Args:
        api_name: Tushare API 名称
        
    Returns:
        RateLimitConfig 实例，如未找到返回 None
    """
    # 先在主 Schema 中查找
    for schema in ALL_SCHEMAS.values():
        if schema.name == api_name:
            return schema.rate_limit
    
    # 再在辅助 Schema 中查找
    for schema in AUXILIARY_SCHEMAS.values():
        if schema.name == api_name:
            return schema.rate_limit
    
    return None
