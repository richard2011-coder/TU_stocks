# TU Stocks Data Pipeline

Automated, modular pipeline for collecting A-share market data, news, and board information via TuShare.

## Features
- Stock list (`stock_basic_all`) and daily valuation metrics (per-code files)
- Multi-source news aggregation with unified schema and hashes
- Board classification and membership maintenance
- Support data (trade calendar, benchmark index)
- Unified storage with de-duplication by primary keys
- Built-in rate limiting tuned for TuShare high-tier quotas
- 交互式命令行向导，便捷选择模块与采集区间

## Quick Start
1. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

2. Edit `tu_stocks/config.py` and replace `请填写你的TuShareToken` with your real TuShare token（可选：同时保留 `config.sample.json` 作为备份）。

3. Run the collector (defaults to `stocks_list,stocks_daily_basic,stock_news,macro_news,boards`):

   ```bash
   python collect_data.py --start-date 20240101 --end-date 20240131
   ```

4. Outputs:
   - `stocks_list` → `data/raw/stocks_list/stock_basic_all.parquet` & `data/csv/stocks_list/stock_basic_all.csv`
   - `stocks_daily_basic` → `data/raw/stocks_daily_basic/daily_basic/<ts_code>.parquet` & `data/csv/stocks_daily_basic/daily_basic/<ts_code>.csv`

> 不带参数直接运行 `python collect_data.py` 时，将出现中文交互提示，引导选择模块与日期区间。留空结束日期会自动取当日。 

## Command-Line Options
- `--modules` select modules, e.g. `--modules stocks_list,stocks_daily_basic`
- `--trade-date`, `--start-date`, `--end-date` limit time range
- `--start-time`, `--end-time` refine news queries
- `--log-level` adjust verbosity

## Rate Limits & Retries
- Default limiter keeps standard endpoints under ~180 calls/min with 0.35 s spacing
- News endpoints use a dedicated limiter (~360 calls/min) leveraging separate quotas
- Automatic 10 s cooldown on TuShare "频次" / 429 responses
- Exponential retry window: 0.5 s → 1 s → 2 s → 4 s → 8 s (max 5 attempts)
- 调整速率配置：编辑 `tu_stocks/config.py` 中的 `RateLimit` 常量

## Extending
- Add new collectors under `tu_stocks/collectors`
- Register in `COLLECTOR_REGISTRY` and define primary keys in `tu_stocks/pipeline.py`
- 通过修改 `tu_stocks/config.py` 中的 `modules` 字段启用/停用模块或追加参数
- 在同一文件中调整不同接口的速率与重试策略

Refer to the source modules for implementation patterns.

