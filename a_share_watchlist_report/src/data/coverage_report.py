from pathlib import Path
import json
from typing import Any

import pandas as pd

from src.schemas import DATA_COVERAGE_KEYS


def _symbol_series(frame: pd.DataFrame) -> pd.Series:
    return frame["symbol"].astype(str).str.strip().str.zfill(6)


def build_data_coverage_report(
    universe: pd.DataFrame,
    daily_bars: pd.DataFrame,
    failed_symbols: list[str] | None = None,
    refresh_attempts: list[dict[str, Any]] | None = None,
    event_dates: dict[str, str] | None = None,
    min_history_days: int = 0,
) -> dict:
    expected_symbols = list(dict.fromkeys(_symbol_series(universe).tolist()))
    expected_set = set(expected_symbols)
    attempts = _latest_refresh_attempts(refresh_attempts)
    failed = sorted(
        {
            *{str(symbol).strip().zfill(6) for symbol in (failed_symbols or []) if str(symbol).strip()},
            *{
                symbol
                for symbol, attempt in attempts.items()
                if str(attempt.get("state", "")).upper() == "REFRESH_FAILED"
            },
        }
    )
    normalized_events = _event_dates(event_dates)

    if daily_bars.empty or "symbol" not in daily_bars.columns or "date" not in daily_bars.columns:
        return _report_from_records(
            expected_symbols,
            latest_date="",
            cached_symbols=[],
            stale_symbols=[],
            failed_symbols=failed,
            records={
                symbol: _freshness_record(symbol, pd.DataFrame(), attempts.get(symbol), normalized_events.get(symbol), min_history_days)
                for symbol in expected_symbols
            },
        )

    normalized = daily_bars.copy()
    normalized["symbol"] = _symbol_series(normalized)
    normalized = normalized.loc[normalized["symbol"].isin(expected_set)].copy()
    normalized["date"] = pd.to_datetime(
        normalized["date"].astype(str).str.slice(0, 10),
        errors="coerce",
        format="%Y-%m-%d",
    )
    normalized = normalized.dropna(subset=["date"])

    if normalized.empty:
        latest_date = ""
        cached_symbols: list[str] = []
        stale_symbols: list[str] = []
    else:
        latest_ts = normalized["date"].max()
        latest_date = latest_ts.strftime("%Y-%m-%d")
        latest_by_symbol = normalized.groupby("symbol")["date"].max()
        cached_symbols = sorted(latest_by_symbol.index.tolist())
        stale_symbols = sorted(latest_by_symbol.loc[latest_by_symbol < latest_ts].index.tolist())

    records = {
        symbol: _freshness_record(
            symbol,
            normalized.loc[normalized["symbol"] == symbol],
            attempts.get(symbol),
            normalized_events.get(symbol),
            min_history_days,
        )
        for symbol in expected_symbols
    }
    return _report_from_records(
        expected_symbols,
        latest_date=latest_date,
        cached_symbols=cached_symbols,
        stale_symbols=stale_symbols,
        failed_symbols=failed,
        records=records,
    )


def _report_from_records(
    expected_symbols: list[str],
    *,
    latest_date: str,
    cached_symbols: list[str],
    stale_symbols: list[str],
    failed_symbols: list[str],
    records: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    missing_symbols = [symbol for symbol in expected_symbols if symbol not in set(cached_symbols)]
    states = [record["state"] for record in records.values()]
    summary = {
        "total_symbols": len(expected_symbols),
        "fresh_count": states.count("FRESH"),
        "stale_count": states.count("STALE"),
        "partial_count": states.count("PARTIAL"),
        "missing_count": states.count("MISSING"),
        "refresh_failed_count": states.count("REFRESH_FAILED"),
        "latest_date": latest_date,
        "refreshed_at": max(
            (record["refresh_attempted_at"] for record in records.values() if record["refresh_attempted_at"]),
            default="",
        ),
    }
    report = {
        "total_symbols": len(expected_symbols),
        "cached_symbols": len(cached_symbols),
        "latest_date": latest_date,
        "missing_symbols": missing_symbols,
        "stale_symbols": stale_symbols,
        "failed_symbols": failed_symbols,
        "summary": summary,
        "symbols": records,
    }
    return {key: report[key] for key in DATA_COVERAGE_KEYS}


def _freshness_record(
    symbol: str,
    stock: pd.DataFrame,
    attempt: dict[str, Any] | None,
    event_date: pd.Timestamp | None,
    min_history_days: int,
) -> dict[str, Any]:
    latest_date: pd.Timestamp | None = None
    source = ""
    if not stock.empty:
        ordered = stock.sort_values("date")
        latest = ordered.iloc[-1]
        latest_date = pd.Timestamp(latest["date"])
        source = str(latest.get("source", "") or "")
        coverage_days = int(ordered["date"].nunique())
    else:
        coverage_days = 0

    state, reason = _freshness_state(latest_date, coverage_days, event_date, min_history_days, attempt)
    attempted_at = str((attempt or {}).get("attempted_at", "") or "")
    if not attempted_at and not stock.empty:
        attempted_at = str(stock.sort_values("date").iloc[-1].get("updated_at", "") or "")
    return {
        "symbol": symbol,
        "latest_date": latest_date.strftime("%Y-%m-%d") if latest_date is not None else "",
        "coverage_days": coverage_days,
        "source": source or ("cache" if latest_date is not None else ""),
        "state": state,
        "reason": reason,
        "refresh_attempted_at": attempted_at,
    }


def _freshness_state(
    latest_date: pd.Timestamp | None,
    coverage_days: int,
    event_date: pd.Timestamp | None,
    min_history_days: int,
    failed_attempt: dict[str, Any] | None,
) -> tuple[str, str]:
    if failed_attempt is not None and str(failed_attempt.get("state", "")).upper() == "REFRESH_FAILED":
        return "REFRESH_FAILED", str(failed_attempt.get("reason", "refresh failed"))
    if latest_date is None:
        return "MISSING", "no usable daily bars"
    if event_date is not None and latest_date < event_date:
        return "STALE", (
            f"latest price date {latest_date:%Y-%m-%d} is older than event date {event_date:%Y-%m-%d}"
        )
    if coverage_days < int(min_history_days):
        return "PARTIAL", f"{coverage_days} daily bars; requires {min_history_days}"
    return "FRESH", "local price history is current for available evidence"


def _latest_refresh_attempts(refresh_attempts: list[dict[str, Any]] | None) -> dict[str, dict[str, Any]]:
    attempts: dict[str, dict[str, Any]] = {}
    for attempt in refresh_attempts or []:
        raw_symbol = str(attempt.get("symbol", "")).strip()
        if not raw_symbol:
            continue
        symbol = raw_symbol.zfill(6)
        previous = attempts.get(symbol)
        if previous is None or str(attempt.get("attempted_at", "")) >= str(previous.get("attempted_at", "")):
            attempts[symbol] = dict(attempt, symbol=symbol)
    return attempts


def _event_dates(event_dates: dict[str, str] | None) -> dict[str, pd.Timestamp]:
    normalized: dict[str, pd.Timestamp] = {}
    for symbol, value in (event_dates or {}).items():
        date = pd.to_datetime(value, errors="coerce")
        if pd.notna(date):
            normalized[str(symbol).strip().zfill(6)] = pd.Timestamp(date)
    return normalized


def write_data_coverage_report(report: dict, output_path: str | Path) -> None:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = {key: report[key] for key in DATA_COVERAGE_KEYS}
    path.write_text(json.dumps(ordered, ensure_ascii=False, indent=2), encoding="utf-8")
