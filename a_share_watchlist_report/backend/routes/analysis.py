from fastapi import APIRouter, Request

from backend.services.charts import build_stock_chart
from backend.services.analysis import build_sector_workbench, build_stock_review


router = APIRouter(prefix="/api/analysis")


@router.get("/sectors")
async def sector_workbench(request: Request) -> dict:
    return build_sector_workbench(request.app.state.output_dir, cache=request.app.state.analysis_cache)


@router.get("/stocks/{symbol}")
async def stock_review(symbol: str, request: Request) -> dict:
    request.app.state.ensure_database()
    return build_stock_review(
        request.app.state.output_dir,
        request.app.state.db_path,
        symbol,
        cache=request.app.state.analysis_cache,
    )


@router.get("/stocks/{symbol}/chart")
async def stock_chart(symbol: str, request: Request) -> dict:
    normalized_symbol = str(symbol).zfill(6)
    cache = request.app.state.analysis_cache
    cache_key = (
        "stock_chart",
        normalized_symbol,
        _file_stamp(request.app.state.root / "data" / "prices.parquet"),
        _file_stamp(request.app.state.root / "data" / "reports" / "data_coverage_report.json"),
        _file_stamp(request.app.state.output_dir / "limit_up_pool.csv"),
    )
    if cache_key not in cache.chart_values:
        cache.chart_values[cache_key] = build_stock_chart(
            request.app.state.root,
            request.app.state.output_dir,
            normalized_symbol,
        )
    return cache.chart_values[cache_key]


def _file_stamp(path) -> tuple[bool, int, int]:
    try:
        stat = path.stat()
    except OSError:
        return (False, 0, 0)
    return (True, int(stat.st_mtime_ns), int(stat.st_size))
