# CLAUDE.md - AI Assistant Guide for TU_stocks

## Project Overview

**TU_stocks** is a Schema-driven Tushare data collection framework written in Python. It provides automated data collection from the Tushare API with features including:

- Automatic rate limiting and retry logic
- Concurrent data collection (by date and by stock)
- Automatic deduplication and data merging
- Dual-format storage (Parquet + CSV)
- Schema-driven architecture for easy API addition

**Primary Language**: Python 3.x
**Main Entry Point**: `collect_data.py`
**Framework Type**: CLI-based data collection pipeline

---

## Repository Structure

```
TU_stocks/                           # Project root
├── collect_data.py                  # ⭐ CLI entry point (main executable)
├── README.md                        # User documentation (in Chinese)
├── .gitignore                       # Git ignore patterns
└── src/                             # Source code directory
    ├── __init__.py
    ├── api/                         # ⭐ API definition layer
    │   ├── __init__.py
    │   ├── schemas.py               # All API Schema definitions
    │   ├── registry.py              # API registration & menu config
    │   └── fields.py                # Field type definitions
    ├── collectors/                  # Collector implementations
    │   ├── __init__.py              # Collector factory & registry
    │   ├── base.py                  # Base classes: BaseCollector, SchemaCollector
    │   ├── boards.py                # Specialized: Shenwan sector collector
    │   ├── boards_ths.py            # Specialized: THS sector collector
    │   ├── news.py                  # Specialized: News collector
    │   └── support.py               # Specialized: Support data collector
    ├── clients.py                   # Tushare API client (rate limiting)
    ├── config.py                    # Project configuration (Token, paths)
    ├── pipeline.py                  # Orchestration & scheduling
    ├── storage.py                   # Data storage (dedup & merge)
    ├── logging_config.py            # Logging configuration
    └── utils.py                     # Utility functions
```

### Key Directories

- **`src/api/`**: Schema-driven API definitions. This is where all Tushare API interfaces are configured.
- **`src/collectors/`**: Collector implementations. Most collectors are auto-generated from schemas.
- **Root level**: CLI entry point and documentation.

### Data Storage (External)

Data is stored in a sibling directory structure:
```
MARKETS/                             # Project parent directory
├── data/                            # ⭐ Data storage (shared across projects)
│   ├── raw/                         # Parquet format
│   │   ├── stock_basic/
│   │   ├── daily_basic/
│   │   └── ... (other modules)
│   └── csv/                         # CSV format (same structure)
└── TU_stocks/                       # This repository
```

**Important**: Data directories are NOT in the git repository. They are stored in `MARKETS/data/` (parent directory).

---

## Architecture & Design Patterns

### Core Design: Schema-Driven Architecture

The framework uses a **Schema-driven approach** where each Tushare API is defined as an `APISchema` object containing:

1. **Basic info**: API name, description, required points
2. **Rate limiting**: Calls per minute, retry strategy
3. **Query strategy**: How to query the API (SINGLE, BY_DATE, BY_STOCK, etc.)
4. **Output fields**: Field definitions with types
5. **Storage config**: Primary keys, sort keys, partitioning

### Data Flow

```
collect_data.py (CLI)
       │
       ▼
   pipeline.py (Module-level parallelization)
       │
       ▼
src/collectors/ → get_collector(module)
       │
       ├─→ SchemaCollector (generic)
       │      ├─ SINGLE: Single API call
       │      ├─ BY_BATCH: Loop over batch values
       │      ├─ BY_STOCK: Loop over stock codes (supports --stock-workers)
       │      └─ BY_DATE: Loop over dates (supports --date-workers)
       │
       └─→ Custom Collectors (CUSTOM mode)
              └─ Custom collect() logic
       │
       ▼
   src/clients.py (Rate limiting + Retry)
       │
       ▼
   src/storage.py → Merge & Deduplicate → MARKETS/data/raw/*.parquet + csv/*.csv
```

### Query Modes

Defined in `src/api/schemas.py`:

| QueryMode | Description | Use Case | Concurrency Support |
|-----------|-------------|----------|---------------------|
| `SINGLE` | Single full query | stock_basic, trade_cal | - |
| `BY_BATCH` | Query by field batches | stock_company (by exchange) | - |
| `BY_STOCK` | Loop over stock codes | cyq_perf, cyq_chips | ✅ `--stock-workers` |
| `BY_DATE` | Loop over trade dates | daily_basic, moneyflow, etc. | ✅ `--date-workers` |
| `CUSTOM` | Custom logic | boards, news, support | Depends on implementation |

### Collector Pattern

There are two types of collectors:

1. **SchemaCollector** (Generic): Auto-generated from APISchema, handles SINGLE/BY_BATCH/BY_STOCK/BY_DATE modes
2. **Custom Collectors**: Hand-written for complex APIs (boards, news, support)

Most new APIs use SchemaCollector and require NO custom code.

---

## Key Files & Their Responsibilities

### Core Framework Files

#### `collect_data.py` (415 lines)
- CLI entry point
- Argument parsing
- Interactive prompts for module/date selection
- Orchestrates pipeline execution
- **When to modify**: Adding new CLI arguments or changing user interaction flow

#### `src/config.py` (101 lines)
- Project-level configuration
- Tushare token storage
- Storage path configuration
- Worker concurrency defaults
- **When to modify**: Changing storage paths, token, or project-wide settings
- **Important**: Contains hardcoded Tushare token (line 67)

#### `src/pipeline.py` (160 lines)
- Orchestrates collector execution
- Handles module-level parallelization
- Manages storage integration
- **When to modify**: Changing execution order, adding module dependencies

#### `src/storage.py` (181 lines)
- Data persistence with deduplication
- Dual-format output (Parquet + CSV)
- Partition support
- Merge logic (concat + drop_duplicates)
- **When to modify**: Changing storage format, dedup logic, or partition strategy

#### `src/clients.py`
- Tushare API client wrapper
- Rate limiting implementation
- Retry logic with exponential backoff
- **When to modify**: Changing rate limiting strategy or API client behavior

### API Definition Layer

#### `src/api/schemas.py`
- All APISchema definitions
- Rate limit configurations
- Field definitions for each API
- **When to modify**: Adding new Tushare APIs or modifying existing field definitions
- **Pattern**: Each API is defined as a module-level constant (e.g., `DAILY_BASIC`, `MONEYFLOW`)

#### `src/api/registry.py` (185 lines)
- Central registry of all schemas
- Menu configuration
- Module categorization (dateless, switchable, default)
- **When to modify**: Registering new APIs, changing menu order, modifying default modules

#### `src/api/fields.py`
- Field type definitions
- **When to modify**: Rarely; only if adding new field types

### Collector Layer

#### `src/collectors/base.py` (408 lines)
- `BaseCollector`: Abstract base class
- `SchemaCollector`: Generic schema-based collector
- Implements all query modes (SINGLE, BY_BATCH, BY_STOCK, BY_DATE)
- Progress rendering
- Stock list loading
- Date range generation
- **When to modify**: Extending query mode logic or changing collector behavior

#### `src/collectors/__init__.py`
- Collector factory function
- Collector registry
- Auto-generates SchemaCollector instances
- **When to modify**: Registering new custom collectors

#### `src/collectors/boards.py`, `boards_ths.py`, `news.py`, `support.py`
- Custom collectors for complex APIs
- Implement custom `collect()` logic
- **When to modify**: When CUSTOM query mode needs specialized logic

---

## Development Workflows

### Adding a New Simple Tushare API

For most Tushare APIs, you only need to modify **3 files**:

#### Step 1: Define Schema in `src/api/schemas.py`

Add a new APISchema constant:

```python
NEW_API = APISchema(
    name="new_api",                    # Tushare API name
    module="new_api",                  # Module name for storage
    description="New API description",
    min_points=2000,                   # Required Tushare points
    max_rows_per_call=5000,           # Max rows per API call
    rate_limit=RateLimitConfig(
        calls_per_minute=400,
        min_interval=0.0,
        cooldown=5.0,
    ),
    query_mode=QueryMode.BY_DATE,     # Query strategy
    requires_date=True,
    output_fields=[
        APIField("ts_code", "str", "Stock code"),
        APIField("trade_date", "str", "Trade date"),
        # ... more fields
    ],
    primary_keys=["ts_code", "trade_date"],
    sort_keys=["trade_date", "ts_code"],
    partition_by=["ts_code"],         # Optional: partition by field
)
```

#### Step 2: Register in `src/api/registry.py`

```python
from .schemas import NEW_API

# Add to ALL_SCHEMAS
ALL_SCHEMAS["new_api"] = NEW_API

# Add to MENU_ORDER
MENU_ORDER.append(("new_api", "New API description"))
```

#### Step 3: Register Collector in `src/collectors/__init__.py`

```python
from ..api.schemas import NEW_API

# Auto-create collector
NewApiCollector = create_schema_collector(NEW_API)

# Register
COLLECTOR_REGISTRY["new_api"] = NewApiCollector
```

**Done!** The framework handles rate limiting, retry, deduplication, and storage automatically.

### Adding a Complex Custom API

If the API requires custom logic (e.g., fetch list first, then iterate):

1. Define Schema in `src/api/schemas.py` with `query_mode=QueryMode.CUSTOM`
2. Register in `src/api/registry.py`
3. Create custom collector in `src/collectors/your_collector.py`:

```python
from .base import SchemaCollector
from ..api.schemas import YOUR_SCHEMA

class YourCustomCollector(SchemaCollector):
    schema = YOUR_SCHEMA

    def _collect_custom(self) -> pd.DataFrame:
        # Your custom logic here
        # Return DataFrame
        pass
```

4. Register in `src/collectors/__init__.py`:

```python
from .your_collector import YourCustomCollector
COLLECTOR_REGISTRY["your_module"] = YourCustomCollector
```

See `src/collectors/boards_ths.py` for a complete example.

### Modifying Existing API Fields

1. Find the schema in `src/api/schemas.py`
2. Modify the `output_fields` list
3. Update `primary_keys` and `sort_keys` if needed
4. No collector changes needed if using SchemaCollector

### Changing Rate Limits

1. Locate the schema in `src/api/schemas.py`
2. Modify the `rate_limit` parameter:

```python
rate_limit=RateLimitConfig(
    calls_per_minute=200,    # Adjust this
    min_interval=0.5,        # Or this
    cooldown=10.0,          # Or this
)
```

### Changing Default Modules

1. Edit `src/api/registry.py`
2. Modify `DEFAULT_MODULES` tuple:

```python
DEFAULT_MODULES: Tuple[str, ...] = (
    "daily_basic",
    "moneyflow",
    "margin_detail",
    "stk_factor_pro",
)
```

### Changing Concurrency Settings

Default concurrency is in `src/config.py`:

```python
@dataclass(slots=True)
class WorkerConfig:
    date_workers: int = 4      # BY_DATE module default
    stock_workers: int = 4     # BY_STOCK module default
```

Override via CLI:
```bash
python collect_data.py --date-workers 8 --stock-workers 2
```

---

## Common Configuration Locations

| Configuration | File Location |
|---------------|---------------|
| Tushare Token | `src/config.py` → `DEFAULT_CONFIG.tushare_token` (line 67) |
| Default Modules | `src/api/registry.py` → `DEFAULT_MODULES` (line 115) |
| API Field Definitions | `src/api/schemas.py` → Each schema's `output_fields` |
| API Rate Limiting | `src/api/schemas.py` → Each schema's `rate_limit` |
| Storage Paths | `src/config.py` → `RAW_DATA_DIR`, `CSV_DATA_DIR` (lines 16-17) |
| Menu Display Order | `src/api/registry.py` → `MENU_ORDER` (line 79) |
| Dateless Modules | `src/api/registry.py` → `DATELESS_MODULES` (line 102) |
| Worker Defaults | `src/config.py` → `WorkerConfig` (line 32) |

---

## Important Conventions

### Code Style

1. **Type hints**: Extensively used throughout the codebase
2. **Dataclasses**: Preferred for configuration objects (`slots=True` for performance)
3. **Logging**: Use module-level logger: `logger = logging.getLogger(__name__)`
4. **Docstrings**: Chinese docstrings for user-facing code, English for internal APIs
5. **Imports**: Use `from __future__ import annotations` for forward references

### Naming Conventions

1. **Modules**: Snake_case (e.g., `daily_basic`, `moneyflow`)
2. **Classes**: PascalCase (e.g., `SchemaCollector`, `DataPipeline`)
3. **Constants**: UPPER_SNAKE_CASE (e.g., `DEFAULT_MODULES`, `DAILY_BASIC`)
4. **Functions**: Snake_case (e.g., `get_collector`, `_collect_by_date`)
5. **Private methods**: Prefix with `_` (e.g., `_build_params`)

### Schema Naming Pattern

In `src/api/schemas.py`, schemas are module-level constants:
```python
DAILY_BASIC = APISchema(...)
MONEYFLOW = APISchema(...)
STK_FACTOR_PRO = APISchema(...)
```

### File Organization

- **Public APIs**: No underscore prefix
- **Internal helpers**: Prefix with `_`
- **Class variables**: Use `ClassVar` type hint
- **Instance variables**: Defined in `__init__` or as dataclass fields

### Error Handling

1. **API errors**: Logged with `logger.warning()`, continue execution
2. **Critical errors**: Raise exceptions (e.g., missing token)
3. **Empty data**: Return empty DataFrame, don't raise exception
4. **Missing files**: Log warning, attempt fallback or continue

### Storage Conventions

1. **Deduplication**: Use `primary_keys` from schema, keep="last"
2. **Sorting**: Use `sort_keys` from schema (defaults to `primary_keys`)
3. **Partitioning**: Optional, defined in schema's `partition_by`
4. **Formats**: Always write both Parquet (efficient) and CSV (readable)
5. **File naming**: `{table_name}_all.parquet` for non-partitioned, `{partition_keys}.parquet` for partitioned

---

## Testing & Debugging

### Running the CLI

```bash
# Interactive mode (prompts for dates and modules)
python collect_data.py

# Command-line mode
python collect_data.py --modules daily_basic,moneyflow --start-date 20241101 --end-date 20241130

# Single date
python collect_data.py --trade-date 20241122

# With concurrency
python collect_data.py --modules moneyflow --start-date 20241101 --end-date 20241110 --date-workers 8

# Debug logging
python collect_data.py --log-level DEBUG
```

### Common Issues

1. **"请在 config.py 中填写有效的 TuShare Token"**
   - Edit `src/config.py` line 67, replace token

2. **Rate limiting errors**
   - Reduce `calls_per_minute` in schema's `rate_limit`
   - Increase `cooldown` time
   - Reduce `--date-workers` or `--stock-workers`

3. **Empty data returned**
   - Check date range (use valid trade dates)
   - Verify API permissions (some require high points)
   - Check API parameters in schema

4. **Duplicate data**
   - Verify `primary_keys` are set correctly in schema
   - Check if data source has duplicates

### Logging Levels

- **DEBUG**: Detailed progress, API calls
- **INFO**: Module execution, data writes (default)
- **WARNING**: API errors, missing data
- **ERROR**: Critical failures

---

## Key Constraints & Assumptions

### External Dependencies

1. **Tushare API**: Requires valid token and sufficient points
2. **Data Directory**: Assumes `MARKETS/data/` exists in parent directory
3. **Stock List**: Some collectors require `stock_basic` data to exist
4. **Trade Calendar**: Date-based queries assume Chinese stock market calendar

### API Rate Limiting

- Tushare enforces rate limits (varies by API and point level)
- Framework implements automatic retry with exponential backoff
- Concurrent workers must respect global rate limits
- Default: 200-400 calls/minute depending on API

### Data Constraints

1. **Date Format**: Always YYYYMMDD (e.g., "20241122")
2. **Time Format**: YYYYMMDDHHmmss (e.g., "20241122093000")
3. **Stock Codes**: Tushare format (e.g., "000001.SZ", "600000.SH")
4. **Encoding**: UTF-8 for all files
5. **Missing Values**: Represented as pandas NA

### Performance Considerations

1. **Memory**: Large date ranges load all data into memory before dedup
2. **Disk I/O**: Dual-format output doubles write operations
3. **Concurrency**: Module-level parallelization (multiple modules run concurrently)
4. **Date-level parallelization**: Only for BY_DATE queries with `--date-workers`

---

## Extension Points

### Adding New Query Modes

1. Add new enum to `QueryMode` in `src/api/schemas.py`
2. Implement handler in `SchemaCollector.collect()` in `src/collectors/base.py`
3. Add corresponding `_collect_*` method

### Adding New Storage Formats

1. Add write method to `DataStorage` in `src/storage.py`
2. Call from `_store_dataframe()`
3. Update path configuration in `src/config.py`

### Custom Data Transformations

1. Add transformation in `DataStorage._store_dataframe()` before deduplication
2. Or implement custom collector with post-processing

### Integrating New Data Sources

1. Create new client class (similar to `TuShareClient`)
2. Create corresponding schemas
3. Implement collectors using `BaseCollector`
4. Register in pipeline

---

## Git Workflow & Branching

### Current Branch

Working on: `claude/claude-md-mjrvs4mjdwwq95nf-05b5o`

### Commit Guidelines

1. **Clear messages**: Describe what changed and why
2. **Atomic commits**: One logical change per commit
3. **No secrets**: Never commit tokens or credentials (use config)

### Branch Pattern

- Development branches follow pattern: `claude/claude-md-*`
- Must match session ID for push to succeed

---

## AI Assistant Guidelines

### When Making Changes

1. **Read before write**: Always read existing files before modifying
2. **Understand schema-driven design**: Most changes happen in schemas, not collectors
3. **Test incrementally**: Add one API at a time, test before adding more
4. **Respect rate limits**: Don't set aggressive rate limits that might get blocked
5. **Check dependencies**: Some modules depend on others (e.g., BY_STOCK needs stock_basic)

### When Adding Features

1. **Start with schema**: Define APISchema first
2. **Use SchemaCollector when possible**: Avoid custom collectors unless necessary
3. **Follow existing patterns**: Look at similar APIs for reference
4. **Update registry**: Don't forget to register in `registry.py` and `collectors/__init__.py`
5. **Document in README**: Update README.md if adding user-facing features

### When Debugging

1. **Check logs**: Use `--log-level DEBUG` for detailed output
2. **Verify token**: Ensure Tushare token is valid and has sufficient points
3. **Test with small date range**: Use single date first (`--trade-date`)
4. **Check schema definition**: Verify fields, primary keys, query mode
5. **Inspect stored data**: Check `MARKETS/data/` for actual output

### When Refactoring

1. **Maintain backward compatibility**: Existing data should still load
2. **Update all three layers**: Schema → Registry → Collector
3. **Test with existing data**: Ensure deduplication still works
4. **Preserve query modes**: Don't break existing collection logic

### Common Mistakes to Avoid

1. ❌ Forgetting to register schema in `registry.py`
2. ❌ Forgetting to register collector in `collectors/__init__.py`
3. ❌ Setting incorrect `primary_keys` (causes duplicates)
4. ❌ Using wrong `query_mode` for API type
5. ❌ Not handling empty DataFrames (always return empty DF, not None)
6. ❌ Hardcoding values that should be in schema
7. ❌ Committing sensitive tokens

---

## Quick Reference

### Project Paths (from `src/config.py`)

```python
PROJECT_ROOT = Path(__file__).resolve().parents[2]  # MARKETS/
DATA_ROOT = PROJECT_ROOT / "data"
RAW_DATA_DIR = DATA_ROOT / "raw"
CSV_DATA_DIR = DATA_ROOT / "csv"
```

### Module Categories

```python
# Default modules (auto-run when no --modules specified)
DEFAULT_MODULES = ("daily_basic", "moneyflow", "margin_detail", "stk_factor_pro")

# Dateless modules (no date prompt needed)
DATELESS_MODULES = {"stock_basic", "stock_company", "boards"}

# Switchable modules (support BY_STOCK/BY_DATE toggle)
SWITCHABLE_MODULES = {"daily_basic", "daily_quote"}
```

### CLI Examples

```bash
# Default daily package (interactive)
python collect_data.py

# Specific module with date range
python collect_data.py --modules daily_basic --start-date 20241101 --end-date 20241130

# Multiple modules
python collect_data.py --modules daily_basic,moneyflow,margin_detail --trade-date 20241122

# High concurrency
python collect_data.py --modules moneyflow --start-date 20241101 --end-date 20241110 --date-workers 8

# News collection
python collect_data.py --modules news --start-date 20241101 --end-date 20241130 --news-sources sina,eastmoney
```

---

## Version & Compatibility

- **Python Version**: 3.9+ (uses `from __future__ import annotations`)
- **Key Dependencies**: pandas, tushare, pyarrow (for Parquet)
- **Platform**: Cross-platform (Linux, macOS, Windows)
- **Encoding**: UTF-8

---

## Contact & Support

For issues or questions:
1. Check README.md for user documentation
2. Review schema definitions in `src/api/schemas.py`
3. Examine similar existing APIs for patterns
4. Check logs with `--log-level DEBUG`

---

**Last Updated**: 2025-12-30
**Document Version**: 1.0
**Target Audience**: AI Assistants (Claude, GPT, etc.)
