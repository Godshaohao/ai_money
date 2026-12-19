from pathlib import Path
from datetime import datetime
import ast
import inspect
import json
import os
import re
import sqlite3

import pandas as pd

from backend.db.schema import initialize_database
from src.config_loader import load_config
from src.input_validation import load_holdings, load_universe
from src.data.coverage_report import build_data_coverage_report, write_data_coverage_report
from src.data.data_cache import read_daily_bar_cache, write_daily_bar_cache
from src.data.data_normalizer import empty_daily_bar_frame
from src.data.dragon_tiger import empty_dragon_tiger_frame, fetch_today_dragon_tiger, merge_dragon_tiger_universe
from src.data.limit_up_pool import empty_limit_up_pool_frame, fetch_recent_limit_up_pool, merge_limit_up_universe
from src.data_loader_akshare import (
    backfill_price_cache,
    build_index_price_cache,
    build_price_cache,
    normalize_price_cache_frame,
    price_cache_frame_from_daily_bars,
)
from src.data_quality import DataQualityResult, run_data_quality_checks, write_data_quality_status
from src.market_regime import calculate_market_regime
from src.stock_filters import build_eligible_stocks
from src.stock_ranking import WATCHLIST_COLUMNS, build_watchlist
from src.holding_risk import build_holding_risk
from src.limit_up_strategy import build_limit_up_strategy_review, empty_limit_up_strategy_review_frame
from src.operations import build_artifact_catalog, build_operations_check, build_run_metrics, write_operations_artifacts
from src.portfolio_review import build_portfolio_review, empty_portfolio_review_frame
from src.report_html import render_report
from src.storage.report_table_store import write_report_tables_to_sqlite


ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "output"
PRIMARY_OUTPUT_FILES = [
    "report.html",
    "watchlist.csv",
    "excluded_stocks.csv",
    "holding_risk.csv",
    "portfolio_review.csv",
    "market_regime.csv",
    "dragon_tiger.csv",
    "limit_up_pool.csv",
    "limit_up_strategy_review.csv",
    "data_quality_status.json",
]
REPORT_TABLE_FILES = {
    "watchlist": "watchlist.csv",
    "excluded_stocks": "excluded_stocks.csv",
    "holding_risk": "holding_risk.csv",
    "portfolio_review": "portfolio_review.csv",
    "market_regime": "market_regime.csv",
    "dragon_tiger": "dragon_tiger.csv",
    "limit_up_pool": "limit_up_pool.csv",
    "limit_up_strategy_review": "limit_up_strategy_review.csv",
    "operations_check": "operations_check.csv",
    "artifact_catalog": "artifact_catalog.csv",
}


def _empty_frame(columns: list[str]) -> pd.DataFrame:
    return pd.DataFrame(columns=columns)


def _status_dict(result: DataQualityResult) -> dict:
    return {
        "ok": result.ok,
        "errors": result.errors,
        "warnings": result.warnings,
        "excluded_count": int(len(result.excluded)),
    }


def _daily_bar_cache_path() -> Path:
    return DATA_DIR / "cache" / "daily_bars.parquet"


def _data_coverage_report_path() -> Path:
    return DATA_DIR / "reports" / "data_coverage_report.json"


def _workbench_db_path() -> Path:
    return DATA_DIR / "workbench.sqlite"


def _sync_report_tables_to_sqlite() -> list[str]:
    db_path = _workbench_db_path()
    initialize_database(db_path)
    return write_report_tables_to_sqlite(
        OUTPUT_DIR,
        db_path,
        REPORT_TABLE_FILES,
        datetime.now().isoformat(),
    )


def _write_v1_data_artifacts(
    universe: pd.DataFrame,
    daily_bars: pd.DataFrame,
    failed_symbols: list[str] | None = None,
    coverage_frame: pd.DataFrame | None = None,
    refresh_attempts: list[dict] | None = None,
    event_dates: dict[str, str] | None = None,
    min_history_days: int = 0,
) -> dict:
    write_daily_bar_cache(daily_bars, _daily_bar_cache_path())
    coverage_source = coverage_frame if coverage_frame is not None else daily_bars
    coverage = build_data_coverage_report(
        universe,
        coverage_source,
        failed_symbols,
        refresh_attempts=refresh_attempts,
        event_dates=event_dates,
        min_history_days=min_history_days,
    )
    write_data_coverage_report(coverage, _data_coverage_report_path())
    return coverage


def _write_empty_v1_data_artifacts_best_effort(universe: pd.DataFrame, status: DataQualityResult) -> dict | None:
    try:
        return _write_v1_data_artifacts(universe, empty_daily_bar_frame(), universe["symbol"].astype(str).tolist())
    except Exception as exc:
        status.warnings.append(f"V1 data artifact write failed: {exc}")
        return None


def _load_existing_local_cache() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    prices_path = DATA_DIR / "prices.parquet"
    index_prices_path = DATA_DIR / "index_prices.parquet"
    if not prices_path.exists() or not index_prices_path.exists():
        raise FileNotFoundError("local price cache is incomplete")

    prices = pd.read_parquet(prices_path)
    index_prices = pd.read_parquet(index_prices_path)
    prices = normalize_price_cache_frame(prices)
    daily_bars_path = _daily_bar_cache_path()
    daily_bars = read_daily_bar_cache(daily_bars_path) if daily_bars_path.exists() else empty_daily_bar_frame()
    if not daily_bars.empty:
        prices = pd.concat([prices, price_cache_frame_from_daily_bars(daily_bars)], ignore_index=True)
        prices["symbol"] = prices["symbol"].astype(str).str.zfill(6)
        prices = prices.drop_duplicates(subset=["symbol", "date"], keep="last").sort_values(["symbol", "date"])
        prices.to_parquet(prices_path, index=False)
        write_daily_bar_cache(daily_bars, daily_bars_path)
    return prices, index_prices, daily_bars


def _read_cached_output_frame(filename: str, empty_frame: pd.DataFrame) -> pd.DataFrame:
    for path in [DATA_DIR / "cache" / filename, OUTPUT_DIR / filename]:
        if not path.exists():
            continue
        try:
            frame = pd.read_csv(path, dtype={"symbol": "string"})
        except Exception:
            continue
        if not frame.empty:
            return frame
    if filename == "limit_up_pool.csv":
        restored = _restore_limit_up_pool_from_strategy_candidates()
        if not restored.empty:
            return restored
    return empty_frame


def _write_cached_event_frame(filename: str, frame: pd.DataFrame) -> None:
    if frame.empty:
        return
    cache_path = DATA_DIR / "cache" / filename
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(cache_path, index=False)


def _restore_limit_up_pool_from_strategy_candidates() -> pd.DataFrame:
    candidates = _read_strategy_candidate_snapshot()
    if candidates.empty:
        return empty_limit_up_pool_frame()

    rows: list[dict] = []
    for candidate in candidates.to_dict("records"):
        source_row = _parse_snapshot_row(candidate.get("source_row_json") or candidate.get("source_row"))
        reason = str(candidate.get("reason", "") or source_row.get("reason", ""))
        parsed = _parse_limit_up_reason(reason)
        rows.append(
            {
                "symbol": str(candidate.get("symbol", source_row.get("symbol", ""))).zfill(6),
                "name": candidate.get("name", source_row.get("name", "")),
                "trade_date": source_row.get("trade_date", ""),
                "close": pd.NA,
                "change_pct": parsed.get("change_pct", pd.NA),
                "amount": parsed.get("amount", pd.NA),
                "turnover_rate": pd.NA,
                "seal_amount": pd.NA,
                "first_limit_time": "",
                "last_limit_time": "",
                "break_count": parsed.get("break_count", pd.NA),
                "limit_up_stats": "",
                "streak_count": parsed.get("streak_count", pd.NA),
                "industry": "策略候选快照",
                "source": "strategy_candidate_snapshot",
            }
        )
    restored = pd.DataFrame(rows, columns=empty_limit_up_pool_frame().columns)
    restored = restored.dropna(subset=["trade_date"]).drop_duplicates(subset=["symbol", "trade_date"])
    return restored.reset_index(drop=True)


def _read_strategy_candidate_snapshot() -> pd.DataFrame:
    csv_path = OUTPUT_DIR / "strategy_candidates.csv"
    if csv_path.exists():
        try:
            frame = pd.read_csv(csv_path, dtype={"symbol": "string"})
            if "module" not in frame.columns:
                return pd.DataFrame()
            limit_up = frame[frame["module"].astype(str).eq("limit_up")]
            if not limit_up.empty:
                return limit_up.head(300)
        except Exception:
            pass

    db_path = _workbench_db_path()
    if not db_path.exists():
        return pd.DataFrame()
    try:
        with sqlite3.connect(db_path) as connection:
            return pd.read_sql_query(
                """
                select symbol, name, score, label, risk_flags, reason, source_row_json
                from strategy_candidates
                where module = 'limit_up'
                order by score desc, id desc
                limit 300
                """,
                connection,
                dtype={"symbol": "string"},
            )
    except Exception:
        return pd.DataFrame()


def _parse_snapshot_row(value: object) -> dict:
    if value is None or pd.isna(value):
        return {}
    text = str(value).strip()
    if not text:
        return {}
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        try:
            parsed = ast.literal_eval(text)
        except (SyntaxError, ValueError):
            return {}
    return parsed if isinstance(parsed, dict) else {}


def _parse_limit_up_reason(reason: str) -> dict[str, float]:
    parsed: dict[str, float] = {}
    patterns = {
        "change_pct": r"涨幅\s*([-+]?\d+(?:\.\d+)?)%",
        "streak_count": r"连板\s*(\d+)",
        "break_count": r"炸板\s*(\d+)",
        "amount_yi": r"成交额\s*([-+]?\d+(?:\.\d+)?)\s*亿",
    }
    for key, pattern in patterns.items():
        match = re.search(pattern, reason)
        if match:
            parsed[key] = float(match.group(1))
    if "amount_yi" in parsed:
        parsed["amount"] = parsed.pop("amount_yi") * 100_000_000
    return parsed


def _use_cache_only(cache_only: bool | None) -> bool:
    if cache_only is not None:
        return cache_only
    return os.getenv("A_SHARE_CACHE_ONLY", "").strip().lower() in {"1", "true", "yes", "cache"}


def _write_operations_outputs(started_at: datetime, data_quality_status: dict) -> tuple[pd.DataFrame, dict, pd.DataFrame]:
    finished_at = datetime.now()
    display_files = [filename for filename in PRIMARY_OUTPUT_FILES if filename != "report.html"]
    operations_check = build_operations_check(OUTPUT_DIR, display_files, data_quality_status)
    write_operations_artifacts(OUTPUT_DIR, started_at, finished_at, data_quality_status, PRIMARY_OUTPUT_FILES)
    artifact_files = PRIMARY_OUTPUT_FILES + [
        "operations_check.csv",
        "run_manifest.json",
        "artifact_catalog.csv",
        "run_metrics.json",
    ]
    run_metrics = build_run_metrics(OUTPUT_DIR, data_quality_status, artifact_files)
    artifact_catalog = build_artifact_catalog(OUTPUT_DIR, artifact_files)
    return operations_check, run_metrics, artifact_catalog


def _limit_up_price_targets(limit_up_pool: pd.DataFrame) -> pd.DataFrame:
    if limit_up_pool.empty:
        return pd.DataFrame(columns=["symbol", "name", "industry", "trade_date"])
    targets = limit_up_pool[["symbol", "name", "industry", "trade_date"]].copy()
    targets["symbol"] = targets["symbol"].astype(str).str.zfill(6)
    targets["name"] = targets["name"].fillna("").astype(str)
    targets["industry"] = targets["industry"].fillna("近期涨停").astype(str)
    targets["trade_date"] = pd.to_datetime(targets["trade_date"], errors="coerce")
    targets = targets.sort_values(["symbol", "trade_date"]).drop_duplicates(subset=["symbol"], keep="last")
    targets["trade_date"] = targets["trade_date"].dt.strftime("%Y-%m-%d")
    return targets.reset_index(drop=True)


def _price_event_staleness_warning(prices: pd.DataFrame, limit_up_pool: pd.DataFrame) -> str:
    if prices.empty or limit_up_pool.empty or "date" not in prices.columns or "trade_date" not in limit_up_pool.columns:
        return ""
    price_dates = pd.to_datetime(prices["date"], errors="coerce").dropna()
    event_dates = pd.to_datetime(limit_up_pool["trade_date"], errors="coerce").dropna()
    if price_dates.empty or event_dates.empty:
        return ""
    latest_price_date = price_dates.max()
    latest_event_date = event_dates.max()
    if latest_price_date >= latest_event_date:
        return ""
    return (
        "PRICE_CACHE_STALE: latest price date "
        f"{latest_price_date.strftime('%Y-%m-%d')} is older than latest limit-up date "
        f"{latest_event_date.strftime('%Y-%m-%d')}"
    )


def _limit_up_event_dates(limit_up_pool: pd.DataFrame) -> dict[str, str]:
    if limit_up_pool.empty or not {"symbol", "trade_date"}.issubset(limit_up_pool.columns):
        return {}
    frame = limit_up_pool[["symbol", "trade_date"]].copy()
    frame["symbol"] = frame["symbol"].astype(str).str.zfill(6)
    frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="coerce")
    frame = frame.dropna(subset=["trade_date"])
    return {
        symbol: value.strftime("%Y-%m-%d")
        for symbol, value in frame.groupby("symbol")["trade_date"].max().items()
    }


def _build_price_cache(
    universe: pd.DataFrame,
    config: dict,
    output_path: Path,
    daily_bar_output_path: Path,
    failed_symbols: list[str],
    refresh_attempts: list[dict],
) -> pd.DataFrame:
    signature = inspect.signature(build_price_cache)
    kwargs: dict[str, object] = {}
    if "failed_symbols" in signature.parameters:
        kwargs["failed_symbols"] = failed_symbols
    if "refresh_attempts" in signature.parameters:
        kwargs["refresh_attempts"] = refresh_attempts
    return build_price_cache(universe, config, output_path, daily_bar_output_path, **kwargs)


def _backfill_price_cache(
    targets: pd.DataFrame,
    config: dict,
    output_path: Path,
    daily_bar_output_path: Path,
    refresh_attempts: list[dict],
) -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
    signature = inspect.signature(backfill_price_cache)
    kwargs: dict[str, object] = {}
    if "refresh_attempts" in signature.parameters:
        kwargs["refresh_attempts"] = refresh_attempts
    return backfill_price_cache(targets, config, output_path, daily_bar_output_path, **kwargs)


def _render_data_issue(
    status: DataQualityResult,
    excluded: pd.DataFrame | None = None,
    started_at: datetime | None = None,
    dragon_tiger: pd.DataFrame | None = None,
    limit_up_pool: pd.DataFrame | None = None,
    limit_up_strategy_review: pd.DataFrame | None = None,
    price_freshness: dict | None = None,
) -> None:
    excluded_frame = excluded if excluded is not None else status.excluded
    dragon_tiger_frame = dragon_tiger if dragon_tiger is not None else empty_dragon_tiger_frame()
    limit_up_pool_frame = limit_up_pool if limit_up_pool is not None else empty_limit_up_pool_frame()
    limit_up_review_frame = (
        limit_up_strategy_review if limit_up_strategy_review is not None else empty_limit_up_strategy_review_frame()
    )
    write_data_quality_status(status, OUTPUT_DIR / "data_quality_status.json", price_freshness=price_freshness)
    excluded_frame.to_csv(OUTPUT_DIR / "excluded_stocks.csv", index=False)
    dragon_tiger_frame.to_csv(OUTPUT_DIR / "dragon_tiger.csv", index=False)
    limit_up_pool_frame.to_csv(OUTPUT_DIR / "limit_up_pool.csv", index=False)
    limit_up_review_frame.to_csv(OUTPUT_DIR / "limit_up_strategy_review.csv", index=False)
    empty_portfolio_review_frame().to_csv(OUTPUT_DIR / "portfolio_review.csv", index=False)
    _empty_frame(["index_name", "close", "ma200", "above_ma200", "return_20d", "status"]).to_csv(
        OUTPUT_DIR / "market_regime.csv", index=False
    )
    _empty_frame(WATCHLIST_COLUMNS).to_csv(OUTPUT_DIR / "watchlist.csv", index=False)
    _empty_frame(
        [
            "symbol",
            "name",
            "shares",
            "cost_basis",
            "latest_close",
            "drawdown_from_cost",
            "above_ma200",
            "max_drawdown_60d",
            "avg_amount_20d",
            "risk_action",
            "reason",
        ]
    ).to_csv(OUTPUT_DIR / "holding_risk.csv", index=False)
    operations_check, run_metrics, artifact_catalog = _write_operations_outputs(
        started_at or datetime.now(), _status_dict(status)
    )
    render_report(
        OUTPUT_DIR / "report.html",
        "DATA_ISSUE",
        _empty_frame(["index_name", "close", "ma200", "above_ma200", "return_20d", "status"]),
        None,
        excluded_frame,
        _empty_frame(["risk_action", "reason"]),
        _status_dict(status),
        dragon_tiger_frame,
        limit_up_review_frame,
        empty_portfolio_review_frame(),
        operations_check,
        run_metrics,
        artifact_catalog,
    )
    _sync_report_tables_to_sqlite()


def main(cache_only: bool | None = None) -> int:
    started_at = datetime.now()
    use_cache_only = _use_cache_only(cache_only)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    config = load_config(ROOT / "config.yaml")
    universe = load_universe(ROOT / "universe.csv", int(config["max_universe_size"]))
    holdings = load_holdings(ROOT / "holdings.csv")
    dragon_tiger_warnings: list[str] = []
    if use_cache_only:
        dragon_tiger = _read_cached_output_frame("dragon_tiger.csv", empty_dragon_tiger_frame())
    else:
        try:
            dragon_tiger = fetch_today_dragon_tiger()
        except Exception as exc:
            dragon_tiger = empty_dragon_tiger_frame()
            dragon_tiger_warnings.append(f"dragon tiger fetch failed: {exc}")
    _write_cached_event_frame("dragon_tiger.csv", dragon_tiger)
    dragon_tiger.to_csv(OUTPUT_DIR / "dragon_tiger.csv", index=False)
    universe = merge_dragon_tiger_universe(universe, dragon_tiger, int(config["max_universe_size"]))

    limit_up_warnings: list[str] = []
    if use_cache_only:
        limit_up_pool = _read_cached_output_frame("limit_up_pool.csv", empty_limit_up_pool_frame())
    else:
        try:
            limit_up_pool = fetch_recent_limit_up_pool()
        except Exception as exc:
            limit_up_pool = empty_limit_up_pool_frame()
            limit_up_warnings.append(f"limit-up pool fetch failed: {exc}")
    _write_cached_event_frame("limit_up_pool.csv", limit_up_pool)
    limit_up_pool.to_csv(OUTPUT_DIR / "limit_up_pool.csv", index=False)
    universe = merge_limit_up_universe(universe, limit_up_pool, int(config["max_universe_size"]))

    cache_warning = ""
    coverage: dict | None = None
    refresh_attempts: list[dict] = []
    event_dates = _limit_up_event_dates(limit_up_pool)
    try:
        if use_cache_only:
            prices, index_prices, daily_bars = _load_existing_local_cache()
            coverage_frame = prices if daily_bars.empty else daily_bars
            coverage = _write_v1_data_artifacts(
                universe,
                daily_bars,
                coverage_frame=coverage_frame,
                event_dates=event_dates,
                min_history_days=int(config["min_listing_days"]),
            )
            cache_warning = "cache-only refresh: using existing local cache"
        else:
            price_failed_symbols: list[str] = []
            prices = _build_price_cache(
                universe,
                config,
                DATA_DIR / "prices.parquet",
                _daily_bar_cache_path(),
                price_failed_symbols,
                refresh_attempts,
            )
            daily_bars = read_daily_bar_cache(_daily_bar_cache_path())
            all_failed_symbols = list(dict.fromkeys(price_failed_symbols))
            if not limit_up_pool.empty:
                prices, daily_bars, failed_symbols = _backfill_price_cache(
                    _limit_up_price_targets(limit_up_pool),
                    config,
                    DATA_DIR / "prices.parquet",
                    _daily_bar_cache_path(),
                    refresh_attempts,
                )
                all_failed_symbols.extend(symbol for symbol in failed_symbols if symbol not in all_failed_symbols)
                if failed_symbols:
                    preview = ",".join(failed_symbols[:10])
                    limit_up_warnings.append(
                        f"limit-up price backfill failed for {len(failed_symbols)} symbols: {preview}"
                    )
            if price_failed_symbols:
                preview = ",".join(price_failed_symbols[:10])
                limit_up_warnings.append(
                    f"price refresh failed for {len(price_failed_symbols)} symbols: {preview}"
                )
            coverage = _write_v1_data_artifacts(
                universe,
                daily_bars,
                failed_symbols=all_failed_symbols,
                refresh_attempts=refresh_attempts,
                event_dates=event_dates,
                min_history_days=int(config["min_listing_days"]),
            )
            index_prices = build_index_price_cache(config, DATA_DIR / "index_prices.parquet")
    except Exception as exc:
        try:
            prices, index_prices, daily_bars = _load_existing_local_cache()
            coverage_frame = prices if daily_bars.empty else daily_bars
            coverage = _write_v1_data_artifacts(
                universe,
                daily_bars,
                coverage_frame=coverage_frame,
                event_dates=event_dates,
                min_history_days=int(config["min_listing_days"]),
            )
            cache_warning = (
                f"cache-only refresh failed: {exc}; using existing local cache"
                if use_cache_only
                else f"live data fetch failed: {exc}; using existing local cache"
            )
        except Exception:
            status = DataQualityResult(False, [f"data fetch failed: {exc}"], [], _empty_frame(
                ["symbol", "name", "industry", "exclude_reason", "last_price_date", "avg_amount_20d", "history_days"]
            ))
            coverage = _write_empty_v1_data_artifacts_best_effort(universe, status)
            _render_data_issue(
                status,
                started_at=started_at,
                price_freshness=(coverage or {}).get("summary"),
            )
            print("Generated output/report.html")
            print("Generated output/watchlist.csv")
            print("Generated output/excluded_stocks.csv")
            print("Generated output/holding_risk.csv")
            print("Generated output/portfolio_review.csv")
            print("Generated output/market_regime.csv")
            print("Generated output/operations_check.csv")
            print("Generated output/run_manifest.json")
            print("Generated output/artifact_catalog.csv")
            print("Generated output/run_metrics.json")
            print("Generated output/data_quality_status.json")
            return 0

    data_quality = run_data_quality_checks(prices, universe, config)
    data_quality.warnings.extend(dragon_tiger_warnings)
    data_quality.warnings.extend(limit_up_warnings)
    if cache_warning:
        data_quality.warnings.append(cache_warning)
    stale_warning = _price_event_staleness_warning(prices, limit_up_pool)
    if stale_warning:
        data_quality.warnings.append(stale_warning)
    write_data_quality_status(
        data_quality,
        OUTPUT_DIR / "data_quality_status.json",
        price_freshness=(coverage or {}).get("summary"),
    )
    data_quality.excluded.to_csv(OUTPUT_DIR / "excluded_stocks.csv", index=False)

    if not data_quality.ok:
        issue_limit_up_review = build_limit_up_strategy_review(limit_up_pool, prices, pd.DataFrame())
        _render_data_issue(
            data_quality,
            data_quality.excluded,
            started_at=started_at,
            dragon_tiger=dragon_tiger,
            limit_up_pool=limit_up_pool,
            limit_up_strategy_review=issue_limit_up_review,
            price_freshness=(coverage or {}).get("summary"),
        )
        print("Generated output/report.html")
        print("Generated output/watchlist.csv")
        print("Generated output/excluded_stocks.csv")
        print("Generated output/holding_risk.csv")
        print("Generated output/portfolio_review.csv")
        print("Generated output/market_regime.csv")
        print("Generated output/operations_check.csv")
        print("Generated output/run_manifest.json")
        print("Generated output/artifact_catalog.csv")
        print("Generated output/run_metrics.json")
        print("Generated output/data_quality_status.json")
        return 0

    market_regime, market_evidence = calculate_market_regime(index_prices, config)
    market_evidence.to_csv(OUTPUT_DIR / "market_regime.csv", index=False)

    limit_up_strategy_review = build_limit_up_strategy_review(limit_up_pool, prices, market_evidence)
    limit_up_strategy_review.to_csv(OUTPUT_DIR / "limit_up_strategy_review.csv", index=False)

    eligible = build_eligible_stocks(prices, universe, data_quality.excluded, config)
    watchlist = build_watchlist(prices, eligible, config)
    watchlist.to_csv(OUTPUT_DIR / "watchlist.csv", index=False)

    holding_risk = build_holding_risk(holdings, prices, universe, data_quality.excluded, config)
    holding_risk.to_csv(OUTPUT_DIR / "holding_risk.csv", index=False)

    portfolio_review = build_portfolio_review(holding_risk, universe)
    portfolio_review.to_csv(OUTPUT_DIR / "portfolio_review.csv", index=False)

    operations_check, run_metrics, artifact_catalog = _write_operations_outputs(started_at, _status_dict(data_quality))
    render_report(
        OUTPUT_DIR / "report.html",
        market_regime,
        market_evidence,
        watchlist,
        data_quality.excluded,
        holding_risk,
        _status_dict(data_quality),
        dragon_tiger,
        limit_up_strategy_review,
        portfolio_review,
        operations_check,
        run_metrics,
        artifact_catalog,
    )
    _sync_report_tables_to_sqlite()

    print("Generated output/report.html")
    print("Generated output/watchlist.csv")
    print("Generated output/excluded_stocks.csv")
    print("Generated output/holding_risk.csv")
    print("Generated output/portfolio_review.csv")
    print("Generated output/market_regime.csv")
    print("Generated output/operations_check.csv")
    print("Generated output/run_manifest.json")
    print("Generated output/artifact_catalog.csv")
    print("Generated output/run_metrics.json")
    print("Generated output/data_quality_status.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
