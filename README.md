# TU Stocks - Tushare 数据采集框架

基于 Schema 驱动的 Tushare 数据采集框架，支持自动限流、重试、存储、**按日并发**。

## 目录结构

```
MARKETS/                         # 项目根目录
├── data/                        # ⭐ 数据存储（所有子项目共用）
│   ├── raw/                     # Parquet 格式
│   │   ├── stock_basic/
│   │   ├── stock_company/
│   │   ├── daily_basic/
│   │   ├── daily_quote/
│   │   ├── moneyflow/
│   │   ├── margin_detail/
│   │   ├── stk_auction_o/
│   │   ├── stk_auction_c/
│   │   ├── stk_auction/
│   │   ├── report_rc/
│   │   ├── stk_factor_pro/
│   │   ├── stk_nineturn/
│   │   ├── cyq_perf/
│   │   ├── cyq_chips/
│   │   ├── boards/
│   │   ├── boards_daily/
│   │   ├── boards_meta/         # 同花顺板块元数据
│   │   ├── news/                # 新闻（按月份存储）
│   │   └── support/
│   └── csv/                     # CSV 格式（同样结构）
│
└── TU_stocks/                   # 采集代码
    ├── collect_data.py          # CLI 入口（运行这个）
    ├── README.md
    └── src/
        ├── api/                 # ⭐ 接口定义层
        │   ├── schemas.py       # 所有接口的 Schema 定义
        │   ├── registry.py      # 接口注册、菜单配置
        │   └── fields.py        # 字段类型定义
        ├── collectors/          # 采集器实现
        │   ├── base.py          # 基类：BaseCollector, SchemaCollector
        │   ├── __init__.py      # 采集器工厂、注册表
        │   ├── boards.py        # 专用：申万板块采集器
        │   ├── boards_ths.py    # 专用：同花顺板块采集器
        │   ├── news.py          # 专用：新闻采集器
        │   └── support.py       # 专用：支撑数据采集器
        ├── clients.py           # Tushare 客户端（限流从 Schema 自动读取）
        ├── config.py            # 项目配置（Token、存储路径）
        ├── pipeline.py          # 调度与编排（模块级并行）
        └── storage.py           # 数据存储（去重、合并）
```

---

## 🚀 快速使用

### 默认日包（一键执行）

直接回车即可运行"日包"（4 个日频模块，默认并发）：

```bash
python collect_data.py
# 交互输入日期范围，回车选择默认模块
```

或命令行直接指定日期：

```bash
python collect_data.py --start-date 20241101 --end-date 20241130
```

### 默认日包包含

| 模块 | 描述 | 查询模式 |
|------|------|----------|
| `daily_basic` | 每日指标（估值、市值） | BY_DATE |
| `moneyflow` | 个股资金流向 | BY_DATE |
| `margin_detail` | 融资融券明细 | BY_DATE |
| `stk_factor_pro` | 技术面因子（精简字段，QFQ） | BY_DATE |

默认日包自动开启**按日并发**（线程数 = 模块数 = 4）。

### 指定模块

```bash
# 单个模块
python collect_data.py --modules report_rc --start-date 20240101 --end-date 20240131

# 多个模块
python collect_data.py --modules daily_basic,moneyflow --trade-date 20241122
```

### 并发控制

```bash
# 手动指定按日并发线程数（仅 BY_DATE 模块生效）
python collect_data.py --modules moneyflow --start-date 20241101 --end-date 20241110 --date-workers 8
```

---

## 📋 现有接口一览

### 日包模块（默认，BY_DATE）

| 模块 | Tushare API | 积分要求 | 单次限量 |
|------|-------------|----------|----------|
| `daily_basic` | daily_basic | 120 | 5000 |
| `moneyflow` | moneyflow | 2000 | 6000 |
| `margin_detail` | margin_detail | 2000 | 6000 |
| `stk_factor_pro` | stk_factor_pro | 8000 | 10000 |

### 其他日频模块

| 模块 | Tushare API | 查询模式 | 积分要求 | 描述 |
|------|-------------|----------|----------|------|
| `stk_factor_pro` | stk_factor_pro | BY_DATE | 8000 | 技术面因子（精简字段，QFQ） |
| `stk_nineturn` | stk_nineturn | BY_DATE | 6000 | 神奇九转（TD 序列，21:00 更新） |
| `cyq_perf` | cyq_perf | BY_STOCK | 5000 | 每日筹码胜率 |
| `cyq_chips` | cyq_chips | BY_STOCK | 5000 | 每日筹码分布 |
| `daily_quote` | daily | BY_DATE | 120 | 日线行情（未复权） |
| `stk_auction_o` | stk_auction_o | BY_DATE | 分钟权限 | 开盘集合竞价 |
| `stk_auction_c` | stk_auction_c | BY_DATE | 分钟权限 | 收盘集合竞价 |
| `stk_auction` | stk_auction | BY_DATE | 分钟权限 | 盘前集合竞价成交明细 |
| `report_rc` | report_rc | BY_DATE | 8000 | 卖方盈利预测 |
| `boards_daily` | sw_daily | CUSTOM | 120 | 申万行业指数日线 |

### 基础/元数据模块（无需日期）

| 模块 | Tushare API | 查询模式 | 积分要求 | 描述 |
|------|-------------|----------|----------|------|
| `stock_basic` | stock_basic | SINGLE | 0 | 股票基础信息 |
| `stock_company` | stock_company | BY_BATCH | 120 | 上市公司基本信息 |
| `boards` | index_classify + index_member_all | CUSTOM | 120 | 申万行业板块 |
| `boards_meta` | ths_index + ths_member | CUSTOM | 6000 | 同花顺板块元数据 |
| `news` | news + major_news | CUSTOM | 需单独开权限 | 新闻（按月份存储） |
| `support` | trade_cal + index_daily | CUSTOM | 0 | 交易日历与基准指数 |

---

## 查询模式说明

| QueryMode | 说明 | 适用场景 | 并发支持 |
|-----------|------|----------|----------|
| `SINGLE` | 单次全量查询 | stock_basic, trade_cal | - |
| `BY_BATCH` | 按指定字段分批 | stock_company (按交易所) | - |
| `BY_STOCK` | 按股票代码遍历 | cyq_perf, cyq_chips | ❌ |
| `BY_DATE` | 按交易日期遍历 | 日包模块、report_rc | ✅ `--date-workers` |
| `CUSTOM` | 自定义逻辑 | boards, news, boards_meta | 视实现 |

---

## 🔧 如何新增 Tushare 接口

### 情况 1：简单接口（推荐）

只需修改 **3 个文件**：

1. **`src/api/schemas.py`** - 添加 Schema 定义

```python
NEW_API = APISchema(
    name="new_api",                    # Tushare 接口名
    module="new_api",                  # 模块名
    description="新接口描述",
    min_points=2000,
    max_rows_per_call=5000,
    rate_limit=RateLimitConfig(
        calls_per_minute=400,
        min_interval=0.0,
        cooldown=5.0,
    ),
    query_mode=QueryMode.BY_DATE,      # 或 SINGLE/BY_STOCK/BY_BATCH
    requires_date=True,
    output_fields=[
        APIField("ts_code", "str", "股票代码"),
        APIField("trade_date", "str", "交易日期"),
        # ... 更多字段
    ],
    primary_keys=["ts_code", "trade_date"],
    sort_keys=["trade_date", "ts_code"],
    partition_by=["ts_code"],          # 可选：按字段分区存储
)
```

2. **`src/api/registry.py`** - 注册模块

```python
from .schemas import NEW_API

ALL_SCHEMAS["new_api"] = NEW_API

MENU_ORDER.append(("new_api", "新接口描述"))
```

3. **`src/collectors/__init__.py`** - 注册采集器

```python
from ..api.schemas import NEW_API

NewApiCollector = create_schema_collector(NEW_API)

COLLECTOR_REGISTRY["new_api"] = NewApiCollector
```

**完成！** 框架自动处理限流、重试、去重、存储。

### 情况 2：复杂接口（自定义逻辑）

如需先获取列表再遍历，参考 `src/collectors/boards_ths.py`。

---

## 配置位置速查

| 配置项 | 文件位置 |
|--------|----------|
| Tushare Token | `src/config.py` → `DEFAULT_CONFIG.tushare_token` |
| 默认日包模块 | `src/api/registry.py` → `DEFAULT_MODULES` |
| 接口字段定义 | `src/api/schemas.py` → 各 Schema 的 `output_fields` |
| 接口限流配置 | `src/api/schemas.py` → 各 Schema 的 `rate_limit` |
| 存储路径 | `src/config.py` → `MARKETS/data/raw/`, `MARKETS/data/csv/` |
| 菜单顺序 | `src/api/registry.py` → `MENU_ORDER` |
| 无需日期的模块 | `src/api/registry.py` → `DATELESS_MODULES` |

---

## 数据流

```
collect_data.py (CLI)
       │
       ▼
   pipeline.py (模块级并行)
       │
       ▼
src/collectors/ → get_collector(module)
       │
       ├─→ SchemaCollector (通用)
       │      ├─ SINGLE: 单次调用
       │      ├─ BY_BATCH: 循环 batch_values
       │      ├─ BY_STOCK: 循环股票列表
       │      └─ BY_DATE: 循环日期 (支持 --date-workers 并发)
       │
       └─→ 专用 Collector (CUSTOM)
              └─ 自定义 collect() 逻辑
       │
       ▼
   src/clients.py (限流 + 重试)
       │
       ▼
   src/storage.py → 合并去重 → data/raw/*.parquet + data/csv/*.csv
```

---

## 存储说明

- **格式**：同时输出 Parquet（高效）和 CSV（可读）
- **去重**：按 `primary_keys` 去重，新数据覆盖旧数据（`keep="last"`）
- **分区**：`partition_by` 字段会按值分目录存储（如按 `ts_code` 分文件）
- **排序**：按 `sort_keys` 排序后存储

---

## 命令行参数

| 参数 | 说明 |
|------|------|
| `--modules` | 逗号分隔的模块列表 |
| `--trade-date` | 单日交易日期 (YYYYMMDD) |
| `--start-date` | 起始日期 |
| `--end-date` | 结束日期 |
| `--date-workers` | 按日并发线程数（仅 BY_DATE 模块） |
| `--query-mode` | 查询模式：stock / date |
| `--query-limit` | 单次查询限制行数 |
| `--news-sources` | 新闻来源（编号或代码，0=全部） |
| `--log-level` | 日志级别：DEBUG/INFO/WARNING/ERROR |

---

## 注意事项

1. **积分要求**：当前配置基于 8000 积分，部分接口需更高积分
2. **限流**：TuShare 有限流，框架自动处理；并发过高可能触发限流
3. **BY_STOCK 接口**：`cyq_perf`/`cyq_chips` 只能按股票遍历，不支持按日全市场
4. **分钟权限**：竞价类接口需要开通分钟级权限
5. **去重机制**：务必正确设置 `primary_keys`，否则会出现重复数据
