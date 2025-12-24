"""Tushare API Schema 定义。

每个 Schema 包含接口的完整配置：
- 基本信息（名称、描述、积分要求）
- 限流配置
- 查询策略
- 输出字段
- 存储配置
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional, Tuple

from .fields import APIField


class QueryMode(Enum):
    """查询模式枚举。"""
    SINGLE = "single"          # 单次全量查询
    BY_STOCK = "stock"         # 按股票代码遍历
    BY_DATE = "date"           # 按交易日期遍历
    BY_BATCH = "batch"         # 按指定字段分批（如交易所）
    CUSTOM = "custom"          # 自定义逻辑（需要专用采集器）


@dataclass(frozen=True, slots=True)
class RateLimitConfig:
    """接口限流配置。"""
    calls_per_minute: int = 200
    min_interval: float = 0.0
    cooldown: float = 5.0
    retry_attempts: int = 3
    backoff_factor: float = 1.5
    initial_delay: float = 0.3
    max_backoff: float = 8.0


# 默认限流配置
DEFAULT_RATE_LIMIT = RateLimitConfig()
STRICT_RATE_LIMIT = RateLimitConfig(
    calls_per_minute=10,
    min_interval=6.0,
    cooldown=30.0,
)


@dataclass(slots=True)
class APISchema:
    """Tushare API 接口元数据定义。"""
    
    # === 基本信息 ===
    name: str                                    # Tushare 接口名
    module: str                                  # 模块名（用于菜单和存储）
    description: str                             # 中文描述
    
    # === 积分与限制 ===
    min_points: int = 0
    max_rows_per_call: int = 5000
    rate_limit: RateLimitConfig = field(default_factory=lambda: DEFAULT_RATE_LIMIT)
    
    # === 输出字段 ===
    output_fields: List[APIField] = field(default_factory=list)
    
    # === 查询策略 ===
    query_mode: QueryMode = QueryMode.SINGLE
    batch_field: Optional[str] = None
    batch_values: List[str] = field(default_factory=list)
    requires_date: bool = False
    supports_mode_switch: bool = False           # 是否支持 BY_STOCK/BY_DATE 切换
    
    # === 存储配置 ===
    primary_keys: List[str] = field(default_factory=list)
    sort_keys: List[str] = field(default_factory=list)
    partition_by: Optional[List[str]] = None
    
    @property
    def fields_str(self) -> str:
        """返回逗号分隔的字段名字符串。"""
        return ",".join(f.name for f in self.output_fields)
    
    @property
    def field_names(self) -> List[str]:
        """返回字段名列表。"""
        return [f.name for f in self.output_fields]


@dataclass(slots=True)
class DailyAPISchema(APISchema):
    """日线类 API Schema，支持按股票/日期双模式查询。"""
    supports_mode_switch: bool = True


# =============================================================================
# 股票基础数据接口
# =============================================================================

STOCK_BASIC = APISchema(
    name="stock_basic",
    module="stock_basic",
    description="股票基础信息",
    min_points=0,
    max_rows_per_call=10000,
    rate_limit=RateLimitConfig(
        calls_per_minute=200,
        min_interval=0.0,
        cooldown=2.0,
        retry_attempts=3,
    ),
    query_mode=QueryMode.SINGLE,
    requires_date=False,
    output_fields=[
        APIField("ts_code", "str", "股票代码"),
        APIField("symbol", "str", "股票简称"),
        APIField("name", "str", "股票名称"),
        APIField("area", "str", "地域"),
        APIField("industry", "str", "所属行业"),
        APIField("fullname", "str", "股票全称"),
        APIField("enname", "str", "英文全称"),
        APIField("market", "str", "市场类型"),
        APIField("exchange", "str", "交易所代码"),
        APIField("list_status", "str", "上市状态"),
        APIField("list_date", "str", "上市日期"),
    ],
    primary_keys=["ts_code"],
    sort_keys=["ts_code"],
)


STOCK_COMPANY = APISchema(
    name="stock_company",
    module="stock_company",
    description="上市公司基本信息",
    min_points=120,
    max_rows_per_call=4500,
    rate_limit=RateLimitConfig(
        calls_per_minute=60,
        min_interval=1.0,
        cooldown=10.0,
    ),
    query_mode=QueryMode.BY_BATCH,
    batch_field="exchange",
    batch_values=["SSE", "SZSE", "BSE"],
    requires_date=False,
    output_fields=[
        APIField("ts_code", "str", "股票代码"),
        APIField("com_name", "str", "公司全称"),
        APIField("com_id", "str", "统一社会信用代码"),
        APIField("exchange", "str", "交易所代码"),
        APIField("chairman", "str", "法人代表"),
        APIField("manager", "str", "总经理"),
        APIField("secretary", "str", "董秘"),
        APIField("reg_capital", "float", "注册资本(万元)"),
        APIField("setup_date", "str", "注册日期"),
        APIField("province", "str", "所在省份"),
        APIField("city", "str", "所在城市"),
        APIField("introduction", "str", "公司介绍", required=False),
        APIField("website", "str", "公司主页"),
        APIField("email", "str", "电子邮件"),
        APIField("office", "str", "办公室", required=False),
        APIField("employees", "int", "员工人数"),
        APIField("main_business", "str", "主要业务及产品", required=False),
        APIField("business_scope", "str", "经营范围", required=False),
    ],
    primary_keys=["ts_code"],
    sort_keys=["ts_code"],
)


# =============================================================================
# 日线行情接口
# =============================================================================

DAILY = DailyAPISchema(
    name="daily",
    module="daily_quote",
    description="日线行情（未复权）",
    min_points=120,
    max_rows_per_call=5000,
    rate_limit=RateLimitConfig(
        calls_per_minute=500,
        min_interval=0.0,
        cooldown=5.0,
        retry_attempts=5,
    ),
    query_mode=QueryMode.BY_DATE,
    requires_date=True,
    output_fields=[
        APIField("ts_code", "str", "股票代码"),
        APIField("trade_date", "str", "交易日期"),
        APIField("open", "float", "开盘价"),
        APIField("high", "float", "最高价"),
        APIField("low", "float", "最低价"),
        APIField("close", "float", "收盘价"),
        APIField("pre_close", "float", "昨收价"),
        APIField("change", "float", "涨跌额"),
        APIField("pct_chg", "float", "涨跌幅"),
        APIField("vol", "float", "成交量"),
        APIField("amount", "float", "成交额"),
    ],
    primary_keys=["ts_code", "trade_date"],
    sort_keys=["trade_date", "ts_code"],
    partition_by=["ts_code"],
)


DAILY_BASIC = DailyAPISchema(
    name="daily_basic",
    module="daily_basic",
    description="每日指标（估值、市值）",
    min_points=120,
    max_rows_per_call=5000,
    rate_limit=RateLimitConfig(
        calls_per_minute=200,
        min_interval=0.0,
        cooldown=5.0,
        retry_attempts=5,
    ),
    query_mode=QueryMode.BY_DATE,
    requires_date=True,
    output_fields=[
        APIField("ts_code", "str", "股票代码"),
        APIField("trade_date", "str", "交易日期"),
        APIField("close", "float", "收盘价"),
        APIField("turnover_rate", "float", "换手率"),
        APIField("turnover_rate_f", "float", "换手率(自由流通股)"),
        APIField("volume_ratio", "float", "量比"),
        APIField("pe", "float", "市盈率(总)"),
        APIField("pe_ttm", "float", "市盈率(TTM)"),
        APIField("pb", "float", "市净率"),
        APIField("ps", "float", "市销率"),
        APIField("ps_ttm", "float", "市销率(TTM)"),
        APIField("total_share", "float", "总股本"),
        APIField("float_share", "float", "流通股本"),
        APIField("free_share", "float", "自由流通股本"),
        APIField("total_mv", "float", "总市值"),
        APIField("circ_mv", "float", "流通市值"),
    ],
    primary_keys=["ts_code", "trade_date"],
    sort_keys=["trade_date", "ts_code"],
    partition_by=["ts_code"],
)


# =============================================================================
# 卖方盈利预测（研报）
# =============================================================================

REPORT_RC = APISchema(
    name="report_rc",
    module="report_rc",
    description="卖方盈利预测数据",
    min_points=8000,
    max_rows_per_call=3000,
    rate_limit=RateLimitConfig(
        calls_per_minute=400,
        min_interval=0.0,
        cooldown=10.0,
        retry_attempts=5,
    ),
    query_mode=QueryMode.BY_DATE,
    requires_date=True,
    output_fields=[
        APIField("ts_code", "str", "股票代码"),
        APIField("name", "str", "股票名称"),
        APIField("report_date", "str", "研报日期"),
        APIField("report_title", "str", "报告标题", required=False),
        APIField("report_type", "str", "报告类型", required=False),
        APIField("classify", "str", "报告分类", required=False),
        APIField("org_name", "str", "机构名称"),
        APIField("author_name", "str", "作者", required=False),
        APIField("quarter", "str", "预测报告期"),
        APIField("op_rt", "float", "预测营业收入(万元)", required=False),
        APIField("op_pr", "float", "预测营业利润(万元)", required=False),
        APIField("tp", "float", "预测利润总额(万元)", required=False),
        APIField("np", "float", "预测净利润(万元)", required=False),
        APIField("eps", "float", "预测每股收益(元)", required=False),
        APIField("pe", "float", "预测市盈率", required=False),
        APIField("rd", "float", "预测股息率", required=False),
        APIField("roe", "float", "预测净资产收益率", required=False),
        APIField("ev_ebitda", "float", "预测EV/EBITDA", required=False),
        APIField("rating", "str", "卖方评级", required=False),
        APIField("max_price", "float", "预测最高目标价", required=False),
        APIField("min_price", "float", "预测最低目标价", required=False),
        APIField("imp_dg", "str", "机构关注度", required=False),
        APIField("create_time", "datetime", "TS数据更新时间", required=False),
    ],
    primary_keys=["ts_code", "report_date", "org_name", "quarter"],
    sort_keys=["report_date", "ts_code", "org_name", "quarter"],
    partition_by=["ts_code"],
)


# =============================================================================
# 技术面因子（专业版，精简字段）
# =============================================================================

STK_FACTOR_PRO = APISchema(
    name="stk_factor_pro",
    module="stk_factor_pro",
    description="技术面因子（专业版，精简字段，仅 QFQ）",
    min_points=8000,
    max_rows_per_call=10000,
    rate_limit=RateLimitConfig(
        calls_per_minute=500,
        min_interval=0.0,
        cooldown=5.0,
        retry_attempts=5,
    ),
    query_mode=QueryMode.BY_DATE,
    requires_date=True,
    output_fields=[
        # 键
        APIField("ts_code", "str", "股票代码"),
        APIField("trade_date", "str", "交易日期"),

        # 价格与成交（QFQ）
        APIField("open_qfq", "float", "开盘价（前复权）"),
        APIField("high_qfq", "float", "最高价（前复权）"),
        APIField("low_qfq", "float", "最低价（前复权）"),
        APIField("close_qfq", "float", "收盘价（前复权）"),
        APIField("pct_chg", "float", "涨跌幅"),
        APIField("vol", "float", "成交量（手）"),
        APIField("amount", "float", "成交额（千元）"),
        APIField("turnover_rate_f", "float", "换手率（自由流通股）"),
        APIField("volume_ratio", "float", "量比"),
        APIField("adj_factor", "float", "复权因子"),

        # 估值与规模
        APIField("pe_ttm", "float", "市盈率(TTM)", required=False),
        APIField("pb", "float", "市净率", required=False),
        APIField("ps_ttm", "float", "市销率(TTM)", required=False),
        APIField("total_mv", "float", "总市值", required=False),
        APIField("circ_mv", "float", "流通市值", required=False),

        # 简单均线（QFQ）
        APIField("ma_qfq_5", "float", "MA5", required=False),
        APIField("ma_qfq_10", "float", "MA10", required=False),
        APIField("ma_qfq_20", "float", "MA20", required=False),
        APIField("ma_qfq_60", "float", "MA60", required=False),
        APIField("ma_qfq_120", "float", "MA120", required=False),
        APIField("ma_qfq_250", "float", "MA250", required=False),

        # 指数均线（QFQ）
        APIField("ema_qfq_5", "float", "EMA5", required=False),
        APIField("ema_qfq_10", "float", "EMA10", required=False),
        APIField("ema_qfq_20", "float", "EMA20", required=False),
        APIField("ema_qfq_60", "float", "EMA60", required=False),
        APIField("ema_qfq_120", "float", "EMA120", required=False),
        APIField("ema_qfq_250", "float", "EMA250", required=False),

        # 动量与通道
        APIField("macd_dif_qfq", "float", "MACD DIF", required=False),
        APIField("macd_dea_qfq", "float", "MACD DEA", required=False),
        APIField("macd_qfq", "float", "MACD", required=False),
        APIField("kdj_k_qfq", "float", "KDJ K", required=False),
        APIField("kdj_d_qfq", "float", "KDJ D", required=False),
        APIField("rsi_qfq_6", "float", "RSI6", required=False),
        APIField("rsi_qfq_12", "float", "RSI12", required=False),
        APIField("rsi_qfq_24", "float", "RSI24", required=False),
        APIField("mtm_qfq", "float", "MTM", required=False),
        APIField("mtmma_qfq", "float", "MTMMA", required=False),
        APIField("bias1_qfq", "float", "BIAS1", required=False),
        APIField("bias2_qfq", "float", "BIAS2", required=False),
        APIField("bias3_qfq", "float", "BIAS3", required=False),
        APIField("boll_upper_qfq", "float", "BOLL 上轨", required=False),
        APIField("boll_mid_qfq", "float", "BOLL 中轨", required=False),
        APIField("boll_lower_qfq", "float", "BOLL 下轨", required=False),
        APIField("taq_up_qfq", "float", "唐安奇上轨", required=False),
        APIField("taq_mid_qfq", "float", "唐安奇中轨", required=False),
        APIField("taq_down_qfq", "float", "唐安奇下轨", required=False),

        # 波动与强弱
        APIField("atr_qfq", "float", "ATR", required=False),
        APIField("adx_qfq", "float", "ADX", required=False),
        APIField("adxr_qfq", "float", "ADXR", required=False),
        APIField("wr_qfq", "float", "WR", required=False),
        APIField("cci_qfq", "float", "CCI", required=False),
        APIField("vr_qfq", "float", "VR", required=False),

        # 量能倾向
        APIField("mfi_qfq", "float", "MFI", required=False),
        APIField("obv_qfq", "float", "OBV", required=False),
    ],
    primary_keys=["ts_code", "trade_date"],
    sort_keys=["trade_date", "ts_code"],
    partition_by=["ts_code"],
)


# =============================================================================
# 神奇九转（TD 序列）
# =============================================================================

STK_NINETURN = APISchema(
    name="stk_nineturn",
    module="stk_nineturn",
    description="神奇九转（TD 序列，日级，21:00 更新）",
    min_points=6000,
    max_rows_per_call=10000,
    rate_limit=RateLimitConfig(
        calls_per_minute=400,
        min_interval=0.0,
        cooldown=5.0,
        retry_attempts=5,
    ),
    query_mode=QueryMode.BY_DATE,
    requires_date=True,
    output_fields=[
        APIField("ts_code", "str", "股票代码"),
        APIField("trade_date", "datetime", "交易日期时间"),
        APIField("freq", "str", "频率"),
        APIField("open", "float", "开盘价"),
        APIField("high", "float", "最高价"),
        APIField("low", "float", "最低价"),
        APIField("close", "float", "收盘价"),
        APIField("vol", "float", "成交量"),
        APIField("amount", "float", "成交额"),
        APIField("up_count", "float", "上九转计数"),
        APIField("down_count", "float", "下九转计数"),
        APIField("nine_up_turn", "str", "上九转信号"),
        APIField("nine_down_turn", "str", "下九转信号"),
    ],
    primary_keys=["ts_code", "trade_date", "freq"],
    sort_keys=["trade_date", "ts_code", "freq"],
    partition_by=["ts_code"],
)


# =============================================================================
# 板块数据接口
# =============================================================================

CYQ_PERF = APISchema(
    name="cyq_perf",
    module="cyq_perf",
    description="每日筹码平均成本与胜率",
    min_points=5000,
    max_rows_per_call=5000,
    rate_limit=RateLimitConfig(
        calls_per_minute=400,
        min_interval=0.0,
        cooldown=8.0,
        retry_attempts=5,
    ),
    query_mode=QueryMode.BY_STOCK,
    requires_date=True,
    output_fields=[
        APIField("ts_code", "str", "股票代码"),
        APIField("trade_date", "str", "交易日期"),
        APIField("his_low", "float", "历史最低价", required=False),
        APIField("his_high", "float", "历史最高价", required=False),
        APIField("cost_5pct", "float", "5分位成本", required=False),
        APIField("cost_15pct", "float", "15分位成本", required=False),
        APIField("cost_50pct", "float", "50分位成本", required=False),
        APIField("cost_85pct", "float", "85分位成本", required=False),
        APIField("cost_95pct", "float", "95分位成本", required=False),
        APIField("weight_avg", "float", "加权平均成本", required=False),
        APIField("winner_rate", "float", "胜率", required=False),
    ],
    primary_keys=["ts_code", "trade_date"],
    sort_keys=["trade_date", "ts_code"],
    partition_by=["ts_code"],
)

CYQ_CHIPS = APISchema(
    name="cyq_chips",
    module="cyq_chips",
    description="每日筹码分布",
    min_points=5000,
    max_rows_per_call=2000,
    rate_limit=RateLimitConfig(
        calls_per_minute=400,
        min_interval=0.0,
        cooldown=8.0,
        retry_attempts=5,
    ),
    query_mode=QueryMode.BY_STOCK,
    requires_date=True,
    output_fields=[
        APIField("ts_code", "str", "股票代码"),
        APIField("trade_date", "str", "交易日期"),
        APIField("price", "float", "成本价格"),
        APIField("percent", "float", "价格占比(%)", required=False),
    ],
    primary_keys=["ts_code", "trade_date", "price"],
    sort_keys=["trade_date", "ts_code", "price"],
    partition_by=["ts_code"],
)
INDEX_CLASSIFY = APISchema(
    name="index_classify",
    module="boards",
    description="申万行业分类",
    min_points=120,
    query_mode=QueryMode.CUSTOM,  # 需要按 L1/L2/L3 分别查询
    requires_date=False,
    output_fields=[
        APIField("index_code", "str", "指数代码"),
        APIField("industry_name", "str", "行业名称"),
        APIField("parent_code", "str", "父级代码"),
        APIField("level", "str", "行业级别"),
        APIField("industry_code", "str", "行业代码"),
        APIField("is_pub", "str", "是否发布"),
        APIField("src", "str", "来源"),
    ],
    primary_keys=["index_code"],
    sort_keys=["index_code"],
)


INDEX_MEMBER_ALL = APISchema(
    name="index_member_all",
    module="boards",
    description="板块成分股",
    min_points=120,
    query_mode=QueryMode.CUSTOM,
    requires_date=False,
    output_fields=[
        APIField("board_code", "str", "板块代码"),
        APIField("level", "str", "板块级别"),
        APIField("l1_code", "str", "一级行业代码"),
        APIField("l1_name", "str", "一级行业名称"),
        APIField("l2_code", "str", "二级行业代码"),
        APIField("l2_name", "str", "二级行业名称"),
        APIField("l3_code", "str", "三级行业代码"),
        APIField("l3_name", "str", "三级行业名称"),
        APIField("ts_code", "str", "股票代码"),
        APIField("name", "str", "股票名称"),
        APIField("in_date", "str", "纳入日期"),
        APIField("out_date", "str", "剔除日期"),
        APIField("is_new", "str", "是否最新"),
    ],
    primary_keys=["board_code", "ts_code", "in_date"],
    sort_keys=["board_code", "ts_code", "in_date"],
)


SW_DAILY = DailyAPISchema(
    name="sw_daily",
    module="boards_daily",
    description="申万行业指数日线",
    min_points=120,
    max_rows_per_call=1000,
    rate_limit=STRICT_RATE_LIMIT,  # 限流很严
    query_mode=QueryMode.CUSTOM,   # 需要先获取板块列表再遍历
    requires_date=True,
    output_fields=[
        APIField("ts_code", "str", "指数代码"),
        APIField("trade_date", "str", "交易日期"),
        APIField("name", "str", "指数名称"),
        APIField("open", "float", "开盘点位"),
        APIField("low", "float", "最低点位"),
        APIField("high", "float", "最高点位"),
        APIField("close", "float", "收盘点位"),
        APIField("change", "float", "涨跌点位"),
        APIField("pct_change", "float", "涨跌幅"),
        APIField("vol", "float", "成交量"),
        APIField("amount", "float", "成交额"),
        APIField("pe", "float", "市盈率"),
        APIField("pb", "float", "市净率"),
        APIField("float_mv", "float", "流通市值"),
        APIField("total_mv", "float", "总市值"),
        APIField("level", "str", "行业级别"),
    ],
    primary_keys=["ts_code", "trade_date"],
    sort_keys=["trade_date"],
    partition_by=["ts_code"],
)


# =============================================================================
# 集合竞价数据接口
# =============================================================================

STK_AUCTION_O = DailyAPISchema(
    name="stk_auction_o",
    module="stk_auction_o",
    description="股票开盘集合竞价数据",
    min_points=0,  # 权限依赖分钟级开盘集合竞价权限
    max_rows_per_call=10000,
    rate_limit=RateLimitConfig(
        calls_per_minute=400,
        min_interval=0.0,
        cooldown=5.0,
        retry_attempts=5,
    ),
    query_mode=QueryMode.BY_DATE,
    requires_date=True,
    output_fields=[
        APIField("ts_code", "str", "股票代码"),
        APIField("trade_date", "str", "交易日期"),
        APIField("close", "float", "集合竞价收盘价"),
        APIField("open", "float", "集合竞价开盘价"),
        APIField("high", "float", "集合竞价最高价"),
        APIField("low", "float", "集合竞价最低价"),
        APIField("vol", "float", "集合竞价成交量", required=False),
        APIField("amount", "float", "集合竞价成交额", required=False),
        APIField("vwap", "float", "集合竞价均价", required=False),
    ],
    primary_keys=["ts_code", "trade_date"],
    sort_keys=["trade_date", "ts_code"],
    partition_by=["ts_code"],
)


STK_AUCTION_C = DailyAPISchema(
    name="stk_auction_c",
    module="stk_auction_c",
    description="股票收盘集合竞价数据",
    min_points=0,  # 权限依赖分钟级集合竞价权限
    max_rows_per_call=10000,
    rate_limit=RateLimitConfig(
        calls_per_minute=400,
        min_interval=0.0,
        cooldown=5.0,
        retry_attempts=5,
    ),
    query_mode=QueryMode.BY_DATE,
    requires_date=True,
    output_fields=[
        APIField("ts_code", "str", "股票代码"),
        APIField("trade_date", "str", "交易日期"),
        APIField("close", "float", "收盘集合竞价收盘价"),
        APIField("open", "float", "收盘集合竞价开盘价"),
        APIField("high", "float", "收盘集合竞价最高价"),
        APIField("low", "float", "收盘集合竞价最低价"),
        APIField("vol", "float", "收盘集合竞价成交量", required=False),
        APIField("amount", "float", "收盘集合竞价成交额", required=False),
        APIField("vwap", "float", "收盘集合竞价均价", required=False),
    ],
    primary_keys=["ts_code", "trade_date"],
    sort_keys=["trade_date", "ts_code"],
    partition_by=["ts_code"],
)


MARGIN_DETAIL = DailyAPISchema(
    name="margin_detail",
    module="margin_detail",
    description="融资融券交易明细",
    min_points=2000,
    max_rows_per_call=6000,
    rate_limit=RateLimitConfig(
        calls_per_minute=400,
        min_interval=0.0,
        cooldown=5.0,
        retry_attempts=5,
    ),
    query_mode=QueryMode.BY_DATE,
    requires_date=True,
    output_fields=[
        APIField("trade_date", "str", "交易日期"),
        APIField("ts_code", "str", "TS股票代码"),
        APIField("name", "str", "股票名称", required=False),
        APIField("rzye", "float", "融资余额(元)", required=False),
        APIField("rqye", "float", "融券余额(元)", required=False),
        APIField("rzmre", "float", "融资买入额(元)", required=False),
        APIField("rqyl", "float", "融券余量(股)", required=False),
        APIField("rzche", "float", "融资偿还额(元)", required=False),
        APIField("rqchl", "float", "融券偿还量(股)", required=False),
        APIField("rqmcl", "float", "融券卖出量(股,份,手)", required=False),
        APIField("rzrqye", "float", "融资融券余额(元)", required=False),
    ],
    primary_keys=["ts_code", "trade_date"],
    sort_keys=["trade_date", "ts_code"],
    partition_by=["ts_code"],
)


MONEYFLOW = DailyAPISchema(
    name="moneyflow",
    module="moneyflow",
    description="个股资金流向",
    min_points=2000,
    max_rows_per_call=6000,
    rate_limit=RateLimitConfig(
        calls_per_minute=400,
        min_interval=0.0,
        cooldown=5.0,
        retry_attempts=5,
    ),
    query_mode=QueryMode.BY_DATE,
    requires_date=True,
    output_fields=[
        APIField("ts_code", "str", "TS代码"),
        APIField("trade_date", "str", "交易日期"),
        APIField("buy_sm_vol", "int", "小单买入量(手)", required=False),
        APIField("buy_sm_amount", "float", "小单买入金额(万元)", required=False),
        APIField("sell_sm_vol", "int", "小单卖出量(手)", required=False),
        APIField("sell_sm_amount", "float", "小单卖出金额(万元)", required=False),
        APIField("buy_md_vol", "int", "中单买入量(手)", required=False),
        APIField("buy_md_amount", "float", "中单买入金额(万元)", required=False),
        APIField("sell_md_vol", "int", "中单卖出量(手)", required=False),
        APIField("sell_md_amount", "float", "中单卖出金额(万元)", required=False),
        APIField("buy_lg_vol", "int", "大单买入量(手)", required=False),
        APIField("buy_lg_amount", "float", "大单买入金额(万元)", required=False),
        APIField("sell_lg_vol", "int", "大单卖出量(手)", required=False),
        APIField("sell_lg_amount", "float", "大单卖出金额(万元)", required=False),
        APIField("buy_elg_vol", "int", "特大单买入量(手)", required=False),
        APIField("buy_elg_amount", "float", "特大单买入金额(万元)", required=False),
        APIField("sell_elg_vol", "int", "特大单卖出量(手)", required=False),
        APIField("sell_elg_amount", "float", "特大单卖出金额(万元)", required=False),
        APIField("net_mf_vol", "int", "净流入量(手)", required=False),
        APIField("net_mf_amount", "float", "净流入额(万元)", required=False),
    ],
    primary_keys=["ts_code", "trade_date"],
    sort_keys=["trade_date", "ts_code"],
    partition_by=["ts_code"],
)


THS_INDEX = APISchema(
    name="ths_index",
    module="boards_meta",
    description="同花顺板块指数列表",
    min_points=6000,
    max_rows_per_call=5000,
    rate_limit=RateLimitConfig(
        calls_per_minute=200,
        min_interval=0.0,
        cooldown=5.0,
        retry_attempts=3,
    ),
    query_mode=QueryMode.SINGLE,
    requires_date=False,
    output_fields=[
        APIField("ts_code", "str", "指数代码"),
        APIField("name", "str", "名称"),
        APIField("count", "int", "成分个数", required=False),
        APIField("exchange", "str", "交易所"),
        APIField("list_date", "str", "上市日期", required=False),
        APIField("type", "str", "指数类型"),
    ],
    primary_keys=["ts_code"],
    sort_keys=["ts_code"],
)


THS_MEMBER = APISchema(
    name="ths_member",
    module="boards_meta",
    description="同花顺板块成分股",
    min_points=6000,
    max_rows_per_call=5000,
    rate_limit=RateLimitConfig(
        calls_per_minute=200,
        min_interval=0.0,
        cooldown=5.0,
        retry_attempts=3,
    ),
    query_mode=QueryMode.CUSTOM,
    requires_date=False,
    output_fields=[
        APIField("ts_code", "str", "指数代码"),
        APIField("con_code", "str", "股票代码"),
        APIField("con_name", "str", "股票名称", required=False),
        APIField("weight", "float", "权重", required=False),
        APIField("in_date", "str", "纳入日期", required=False),
        APIField("out_date", "str", "剔除日期", required=False),
        APIField("is_new", "str", "是否最新", required=False),
    ],
    primary_keys=["ts_code", "con_code"],
    sort_keys=["ts_code", "con_code"],
    partition_by=["ts_code"],
)


STK_AUCTION_LIVE = DailyAPISchema(
    name="stk_auction",
    module="stk_auction",
    description="当日集合竞价成交明细",
    min_points=0,  # 需分钟权限
    max_rows_per_call=8000,
    rate_limit=RateLimitConfig(
        calls_per_minute=400,
        min_interval=0.0,
        cooldown=5.0,
        retry_attempts=5,
    ),
    query_mode=QueryMode.BY_DATE,
    requires_date=True,
    output_fields=[
        APIField("ts_code", "str", "股票代码"),
        APIField("trade_date", "str", "交易日期"),
        APIField("vol", "int", "成交量(股)", required=False),
        APIField("price", "float", "成交均价(元)", required=False),
        APIField("amount", "float", "成交金额(元)", required=False),
        APIField("pre_close", "float", "昨收价(元)", required=False),
        APIField("turnover_rate", "float", "换手率(%)", required=False),
        APIField("volume_ratio", "float", "量比", required=False),
        APIField("float_share", "float", "流通股本(万股)", required=False),
    ],
    primary_keys=["ts_code", "trade_date"],
    sort_keys=["trade_date", "ts_code"],
    partition_by=["ts_code"],
)


# =============================================================================
# 新闻数据接口
# =============================================================================

# 新闻来源定义（包括 major_news 宏观新闻）
NEWS_SOURCES: Tuple[Tuple[str, str], ...] = (
    ("sina", "新浪财经"),
    ("wallstreetcn", "华尔街见闻"),
    ("10jqka", "同花顺"),
    ("eastmoney", "东方财富"),
    ("yuncaijing", "云财经"),
    ("fenghuang", "凤凰新闻"),
    ("jinrongjie", "金融界"),
    ("cls", "财联社"),
    ("yicai", "第一财经"),
    ("major_news", "宏观新闻"),  # 原 macro_news，现在作为来源之一
)

NEWS_SOURCE_CODES: Tuple[str, ...] = tuple(code for code, _ in NEWS_SOURCES)

# 个股新闻来源（不含 major_news）
STOCK_NEWS_SOURCES: Tuple[str, ...] = tuple(
    code for code, _ in NEWS_SOURCES if code != "major_news"
)


NEWS = APISchema(
    name="news",
    module="news",
    description="新闻与快讯",
    min_points=0,  # 需单独开权限，非积分
    max_rows_per_call=1500,
    rate_limit=RateLimitConfig(
        calls_per_minute=400,
        min_interval=0.15,
        cooldown=10.0,
        retry_attempts=5,
    ),
    query_mode=QueryMode.CUSTOM,  # 按来源 + 月份遍历
    requires_date=True,
    output_fields=[
        # API 实际返回字段
        APIField("datetime", "str", "新闻时间"),
        APIField("title", "str", "标题", required=False),
        APIField("content", "str", "内容"),
        # 采集器额外添加的字段
        APIField("src", "str", "来源（采集器添加）"),
    ],
    primary_keys=["datetime", "title"],
    sort_keys=["datetime"],
)


# =============================================================================
# 支撑数据接口
# =============================================================================

TRADE_CAL = APISchema(
    name="trade_cal",
    module="support",
    description="交易日历",
    min_points=0,
    query_mode=QueryMode.SINGLE,
    requires_date=True,
    output_fields=[
        APIField("exchange", "str", "交易所"),
        APIField("cal_date", "str", "日期"),
        APIField("is_open", "int", "是否交易"),
        APIField("pretrade_date", "str", "上一交易日"),
    ],
    primary_keys=["exchange", "cal_date"],
    sort_keys=["cal_date"],
)


INDEX_DAILY = APISchema(
    name="index_daily",
    module="support",
    description="指数日线行情",
    min_points=0,
    query_mode=QueryMode.SINGLE,
    requires_date=True,
    output_fields=[
        APIField("ts_code", "str", "指数代码"),
        APIField("trade_date", "str", "交易日期"),
        APIField("close", "float", "收盘点位"),
        APIField("open", "float", "开盘点位"),
        APIField("high", "float", "最高点位"),
        APIField("low", "float", "最低点位"),
        APIField("pre_close", "float", "昨收点位"),
        APIField("change", "float", "涨跌点位"),
        APIField("pct_chg", "float", "涨跌幅"),
        APIField("vol", "float", "成交量"),
        APIField("amount", "float", "成交额"),
    ],
    primary_keys=["ts_code", "trade_date"],
    sort_keys=["trade_date"],
)
