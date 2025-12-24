"""TU Stocks 数据采集管线的命令行入口。"""

from __future__ import annotations

import argparse
import logging
from datetime import datetime
from typing import Dict, List, Optional, Sequence

from src.api.registry import (
    get_menu_items,
    is_dateless,
    is_switchable,
    DEFAULT_MODULES,
    DATELESS_MODULES,
    SWITCHABLE_MODULES,
)
from src.api.schemas import NEWS_SOURCES, NEWS_SOURCE_CODES
from src.config import DEFAULT_CONFIG, Config, ensure_token
from src.logging_config import setup_logging
from src.pipeline import DataPipeline


# 菜单项从 registry 获取
MODULE_CHOICES = get_menu_items()

# 查询模式选项
QUERY_MODE_CHOICES: Sequence[tuple[str, str]] = (
    ("stock", "按公司轮询（逐个 ts_code 调用）"),
    ("date", "按交易日轮询（单日全市场提取）"),
)

DEFAULT_QUERY_LIMIT = 6000

# 新闻来源（包括 major_news）
NEWS_SOURCE_CODES_SET = set(NEWS_SOURCE_CODES)
NEWS_SOURCE_INDEX: Dict[int, str] = {
    index: code for index, (code, _) in enumerate(NEWS_SOURCES, start=1)
}
NEWS_SOURCE_MAP: Dict[str, str] = {code: name for code, name in NEWS_SOURCES}


def parse_modules(value: Optional[str]) -> Optional[List[str]]:
    """解析模块参数。"""
    if not value:
        return None
    return [item.strip() for item in value.split(",") if item.strip()]


def build_incremental(args: argparse.Namespace) -> Dict[str, str]:
    """从命令行参数构建增量参数。"""
    incremental: Dict[str, str] = {}
    if args.trade_date:
        incremental["trade_date"] = args.trade_date
    if args.start_date:
        incremental["start_date"] = args.start_date
    if args.end_date:
        incremental["end_date"] = args.end_date
    if args.start_time:
        incremental["start_time"] = args.start_time
    if args.end_time:
        incremental["end_time"] = args.end_time
    return incremental


def normalize_incremental_dates(incremental: Dict[str, str]) -> Dict[str, str]:
    """标准化日期参数。"""
    if "start_date" not in incremental and "trade_date" in incremental:
        incremental["start_date"] = incremental["trade_date"]
        incremental.setdefault("end_date", incremental["trade_date"])

    if "start_date" in incremental and "end_date" not in incremental:
        incremental["end_date"] = datetime.now().strftime("%Y%m%d")

    start = incremental.get("start_date")
    end = incremental.get("end_date")
    if start and end and start > end:
        incremental["start_date"], incremental["end_date"] = end, start

    if "start_date" in incremental:
        incremental.setdefault("start_time", f"{incremental['start_date']}000000")
    if "end_date" in incremental:
        incremental.setdefault("end_time", f"{incremental['end_date']}235959")

    return incremental


def prompt_modules(default: Sequence[str]) -> List[str]:
    """交互式选择模块。"""
    default_list = list(default)
    print("请选择需要采集的模块（输入编号，逗号分隔；直接回车使用默认序列）:")
    for idx, (name, desc) in enumerate(MODULE_CHOICES, start=1):
        marker = "*" if name in default_list else " "
        print(f"  {idx}. [{marker}] {name:<18} - {desc}")
    
    while True:
        raw = input("模块编号: ").strip()
        if not raw:
            return default_list
        
        selections = [item.strip() for item in raw.split(",") if item.strip()]
        try:
            indices = {int(item) for item in selections}
        except ValueError:
            print("输入格式有误，请输入有效的数字编号，例如 1,2,4")
            continue
        
        modules: List[str] = []
        for idx in sorted(indices):
            if 1 <= idx <= len(MODULE_CHOICES):
                modules.append(MODULE_CHOICES[idx - 1][0])
            else:
                print(f"编号 {idx} 超出范围，请重试")
                modules = []
                break
        
        if modules:
            return modules


def prompt_query_mode(default: str) -> str:
    """交互式选择查询模式。"""
    default_code = default or "date"
    print("请选择日线数据采集方式（输入编号或代码，直接回车使用默认）:")
    index_to_code = {}
    for idx, (code, desc) in enumerate(QUERY_MODE_CHOICES, start=1):
        marker = "*" if code == default_code else " "
        print(f"  {idx}. [{marker}] {code:<5} - {desc}")
        index_to_code[str(idx)] = code

    aliases = {
        "stock": "stock", "s": "stock", "company": "stock",
        "date": "date", "d": "date", "day": "date", "trade": "date",
    }

    while True:
        raw = input("采集方式: ").strip().lower()
        if not raw:
            return default_code
        if raw in index_to_code:
            return index_to_code[raw]
        if raw in aliases:
            return aliases[raw]
        print("输入无效，请输入编号（1 或 2）或使用 stock/date。")


def determine_query_mode(
    args: argparse.Namespace,
    modules: Sequence[str],
    modules_from_cli: bool,
) -> Optional[str]:
    """确定查询模式。"""
    if SWITCHABLE_MODULES.isdisjoint(modules):
        return None

    cli_mode = getattr(args, "query_mode", None)
    if cli_mode:
        return cli_mode

    if modules_from_cli:
        return "date"

    return prompt_query_mode("date")


def determine_query_limit(
    args: argparse.Namespace,
    mode: Optional[str],
    incremental: Dict[str, object],
) -> Optional[int]:
    """确定查询限制。"""
    if mode != "date":
        return None

    existing = incremental.get("query_limit")
    if existing is not None:
        try:
            return int(existing)
        except (TypeError, ValueError):
            incremental.pop("query_limit", None)

    cli_limit = getattr(args, "query_limit", None)
    if cli_limit is not None:
        return cli_limit

    return DEFAULT_QUERY_LIMIT


def prompt_date(label: str, *, allow_empty: bool = False, default: Optional[str] = None) -> Optional[str]:
    """交互式输入日期。"""
    while True:
        raw = input(f"请输入{label} (YYYYMMDD){'，可留空' if allow_empty else ''}: ").strip()
        if not raw:
            if allow_empty:
                return default
            print("该字段不能为空，请重新输入。")
            continue
        try:
            datetime.strptime(raw, "%Y%m%d")
        except ValueError:
            print("日期格式不正确，请使用 YYYYMMDD。")
            continue
        return raw


def prompt_date_range() -> Dict[str, str]:
    """交互式输入日期范围。"""
    today = datetime.now().strftime("%Y%m%d")
    start = prompt_date("开始日期", allow_empty=False)
    end = prompt_date("结束日期", allow_empty=True, default=today)
    if start and end and start > end:
        print("开始日期晚于结束日期，已自动互换。")
        start, end = end, start
    result: Dict[str, str] = {}
    if start:
        result["start_date"] = start
    if end:
        result["end_date"] = end
    return result


def _parse_news_sources(raw: str) -> List[str]:
    """解析新闻来源输入。"""
    tokens = [item.strip() for item in raw.split(",") if item.strip()]
    if not tokens:
        return []

    selections: List[str] = []
    seen = set()

    for token in tokens:
        lowered = token.lower()
        if lowered in {"0", "all", "*"}:
            return list(NEWS_SOURCE_CODES)

        code: Optional[str]
        if token.isdigit():
            index = int(token)
            code = NEWS_SOURCE_INDEX.get(index)
        else:
            code = lowered if lowered in NEWS_SOURCE_CODES_SET else None

        if code and code not in seen:
            selections.append(code)
            seen.add(code)

    return selections


def parse_news_sources_argument(raw: Optional[str]) -> Optional[List[str]]:
    """解析命令行新闻来源参数。"""
    if raw is None:
        return None
    selections = _parse_news_sources(raw)
    if not selections:
        raise ValueError("未找到有效的新闻来源")
    return selections


def prompt_news_sources(default: Sequence[str]) -> List[str]:
    """交互式选择新闻来源。"""
    default_set = set(default)
    print("请选择需要采集的新闻来源（输入编号或代码，逗号分隔；0 表示全部；直接回车使用默认）:")
    for index, (code, desc) in enumerate(NEWS_SOURCES, start=1):
        marker = "*" if code in default_set else " "
        print(f"  {index:>2}. [{marker}] {code:<12} - {desc}")

    while True:
        raw = input("来源编号/代码: ").strip()
        if not raw:
            return list(default)
        selections = _parse_news_sources(raw)
        if selections:
            return selections
        print("输入无效，请重新选择。示例：1,3 或 sina,eastmoney，0 表示全部。")


def _default_news_sources(config: Config) -> List[str]:
    """获取默认新闻来源。"""
    module_cfg = config.modules.get("news")
    if module_cfg and module_cfg.params:
        raw_sources = module_cfg.params.get("sources")
        if isinstance(raw_sources, (list, tuple)):
            selections = _parse_news_sources(",".join(str(item) for item in raw_sources))
            if selections:
                return selections
    return list(NEWS_SOURCE_CODES)


def determine_news_sources(
    args: argparse.Namespace,
    modules: Sequence[str],
    modules_from_cli: bool,
    config: Config,
) -> Optional[List[str]]:
    """确定新闻来源。"""
    if "news" not in modules:
        return None

    try:
        cli_sources = parse_news_sources_argument(getattr(args, "news_sources", None))
    except ValueError as exc:
        print(f"--news-sources 输入无效：{exc}，将使用默认来源。")
        cli_sources = None

    if cli_sources is not None:
        return cli_sources

    default_sources = _default_news_sources(config)
    if modules_from_cli:
        return default_sources

    return prompt_news_sources(default_sources)


def main() -> None:
    """主入口函数。"""
    parser = argparse.ArgumentParser(description="执行 TU Stocks 数据采集任务")
    parser.add_argument("--modules", help="以逗号分隔的模块列表")
    parser.add_argument("--trade-date", dest="trade_date", help="指定交易日，格式 YYYYMMDD")
    parser.add_argument("--start-date", dest="start_date", help="起始日期，格式 YYYYMMDD")
    parser.add_argument("--end-date", dest="end_date", help="结束日期，格式 YYYYMMDD")
    parser.add_argument("--start-time", dest="start_time", help="开始时间，格式 YYYYMMDDHHMM")
    parser.add_argument("--end-time", dest="end_time", help="结束时间，格式 YYYYMMDDHHMM")
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        help="日志级别",
    )
    parser.add_argument(
        "--news-sources",
        help="指定新闻来源，逗号分隔，可用编号或代码，0 表示全部（包括 major_news）",
    )
    parser.add_argument(
        "--query-mode",
        choices=[choice for choice, _ in QUERY_MODE_CHOICES],
        help="日线类数据的采集模式：stock 按公司轮询，date 按交易日轮询",
    )
    parser.add_argument(
        "--query-limit",
        type=int,
        help=f"按交易日轮询时的 limit（默认 {DEFAULT_QUERY_LIMIT}）",
    )
    parser.add_argument(
        "--date-workers",
        type=int,
        help="按日查询的并发线程数（仅支持 BY_DATE 模块），默认 1",
    )
    parser.add_argument(
        "--stock-workers",
        type=int,
        help="按股票查询的并发线程数（仅支持 BY_STOCK 模块），默认 1",
    )

    args = parser.parse_args()

    setup_logging(getattr(logging, args.log_level))

    config: Config = DEFAULT_CONFIG
    ensure_token(config)
    pipeline = DataPipeline(config)

    modules_raw = parse_modules(args.modules)
    modules_from_cli = modules_raw is not None
    if modules_raw is None:
        modules = prompt_modules(DEFAULT_MODULES)
    else:
        modules = list(modules_raw)

    incremental = build_incremental(args)
    needs_dates = any(not is_dateless(mod) for mod in modules)
    
    if not incremental:
        if needs_dates:
            incremental = prompt_date_range()
            incremental = normalize_incremental_dates(incremental)
        else:
            incremental = {}
    else:
        incremental = normalize_incremental_dates(incremental)

    query_mode = determine_query_mode(args, modules, modules_from_cli)
    if query_mode:
        incremental["query_mode"] = query_mode
        limit = determine_query_limit(args, query_mode, incremental)
        if limit is not None and "query_limit" not in incremental:
            incremental["query_limit"] = limit

    # 并发配置：命令行参数 > 日包模块数（仅对默认日包）> 配置文件默认值
    if getattr(args, "date_workers", None):
        incremental["date_workers"] = max(1, int(args.date_workers))
    elif set(modules) == set(DEFAULT_MODULES):
        # 默认日包自动开启按日并发，线程数=默认模块数（覆盖配置文件）
        incremental["date_workers"] = max(1, len(DEFAULT_MODULES))
    else:
        # 使用配置文件默认值
        incremental["date_workers"] = config.workers.date_workers

    if getattr(args, "stock_workers", None):
        incremental["stock_workers"] = max(1, int(args.stock_workers))
    else:
        # 使用配置文件默认值
        incremental["stock_workers"] = config.workers.stock_workers

    news_sources = determine_news_sources(args, modules, modules_from_cli, config)
    if news_sources is not None:
        incremental["news_sources"] = news_sources

    pipeline.run(modules=modules, incremental=incremental)


if __name__ == "__main__":
    main()
