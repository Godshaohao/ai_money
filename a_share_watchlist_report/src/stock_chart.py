from pathlib import Path
import json
from typing import Any

import pandas as pd


def build_stock_chart(root: Path, output_dir: Path, symbol: str, window: int = 120) -> dict[str, Any]:
    normalized_symbol = str(symbol).zfill(6)
    freshness = _freshness_for_symbol(Path(root), normalized_symbol)
    prices = _read_prices(Path(root) / "data" / "prices.parquet")
    stock = prices.loc[prices["symbol"].astype(str).str.zfill(6) == normalized_symbol].copy()
    if stock.empty:
        return {
            "symbol": normalized_symbol,
            "points": [],
            "events": [],
            "summary": _summary([]),
            "quality": _quality(prices),
            "freshness": freshness,
            "errors": ["price history missing"],
        }

    stock["date"] = pd.to_datetime(stock["date"])
    stock["close"] = pd.to_numeric(stock["close"], errors="coerce")
    stock["amount"] = pd.to_numeric(stock["amount"], errors="coerce")
    for column in ["open", "high", "low"]:
        if column in stock.columns:
            stock[column] = pd.to_numeric(stock[column], errors="coerce")
    if "volume" in stock.columns:
        stock["volume"] = pd.to_numeric(stock["volume"], errors="coerce")
    stock = stock.dropna(subset=["date", "close"]).sort_values("date")
    stock["ma5"] = stock["close"].rolling(5, min_periods=1).mean()
    stock["ma20"] = stock["close"].rolling(20, min_periods=1).mean()
    has_ohlc = _has_ohlc(stock)
    points = [_point(row, has_ohlc) for row in stock.tail(max(int(window), 1)).to_dict("records")]
    return {
        "symbol": normalized_symbol,
        "points": points,
        "events": _limit_up_events(Path(output_dir), normalized_symbol),
        "summary": _summary(points),
        "quality": _quality(stock),
        "freshness": freshness,
        "errors": [],
    }


def _freshness_for_symbol(root: Path, symbol: str) -> dict[str, Any]:
    path = root / "data" / "reports" / "data_coverage_report.json"
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return _missing_freshness(symbol)
    records = report.get("symbols") if isinstance(report, dict) else None
    record = records.get(symbol) if isinstance(records, dict) else None
    if not isinstance(record, dict):
        return _missing_freshness(symbol)
    required = {
        "symbol",
        "latest_date",
        "coverage_days",
        "source",
        "state",
        "reason",
        "refresh_attempted_at",
    }
    if not required.issubset(record):
        return _missing_freshness(symbol)
    return {key: record[key] for key in required}


def _missing_freshness(symbol: str) -> dict[str, Any]:
    return {
        "symbol": str(symbol).zfill(6),
        "latest_date": "",
        "coverage_days": 0,
        "source": "",
        "state": "MISSING",
        "reason": "price freshness artifact unavailable",
        "refresh_attempted_at": "",
    }


def _point(row: dict[str, Any], has_ohlc: bool) -> dict[str, Any]:
    point = {
        "date": row["date"].strftime("%Y-%m-%d"),
        "close": _float(row["close"]),
        "ma5": _float(row["ma5"]),
        "ma20": _float(row["ma20"]),
        "amount": _float(row["amount"]),
    }
    if has_ohlc:
        point["open"] = _float(row.get("open"))
        point["high"] = _float(row.get("high"))
        point["low"] = _float(row.get("low"))
    if "volume" in row:
        point["volume"] = _float(row.get("volume"))
    return point


def _summary(points: list[dict[str, Any]]) -> dict[str, Any]:
    latest = points[-1] if points else {}
    return {
        "point_count": len(points),
        "latest_date": str(latest.get("date") or ""),
        "latest_close": latest.get("close"),
        "latest_amount": latest.get("amount"),
    }


def _read_prices(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=["date", "symbol", "close", "amount"])
    frame = pd.read_parquet(path)
    missing = [column for column in ["date", "symbol", "close", "amount"] if column not in frame.columns]
    if missing:
        return pd.DataFrame(columns=["date", "symbol", "close", "amount"])
    optional = [column for column in ["open", "high", "low", "volume"] if column in frame.columns]
    return frame[["date", "symbol", *optional, "close", "amount"]].copy()


def _has_ohlc(frame: pd.DataFrame) -> bool:
    return all(column in frame.columns for column in ["open", "high", "low", "close"])


def _quality(frame: pd.DataFrame) -> dict[str, Any]:
    has_ohlc = _has_ohlc(frame)
    if has_ohlc:
        return {
            "price_shape": "ohlc_amount",
            "can_render_candlestick": True,
            "notes": ["当前价格数据：OHLC + 成交额"],
        }
    return {
        "price_shape": "close_amount",
        "can_render_candlestick": False,
        "notes": ["当前价格数据：收盘价 + 成交额", "真实 K 线待 OHLC 数据补齐后启用"],
    }


def _limit_up_events(output_dir: Path, symbol: str) -> list[dict[str, Any]]:
    path = output_dir / "limit_up_pool.csv"
    if not path.exists():
        return []
    try:
        frame = pd.read_csv(path, dtype={"symbol": "string"})
    except (OSError, UnicodeDecodeError, pd.errors.EmptyDataError, pd.errors.ParserError):
        return []
    if frame.empty or "symbol" not in frame.columns:
        return []
    frame["symbol"] = frame["symbol"].astype(str).str.zfill(6)
    stock = frame.loc[frame["symbol"] == symbol].copy()
    if stock.empty:
        return []
    if "trade_date" in stock.columns:
        stock = stock.sort_values("trade_date", ascending=False)
    return [
        {
            "trade_date": str(row.get("trade_date") or ""),
            "streak_count": _int(row.get("streak_count")),
            "break_count": _int(row.get("break_count")),
            "close": _float(row.get("close")),
            "amount": _float(row.get("amount")),
        }
        for row in stock.to_dict("records")
    ]


def _float(value: Any) -> float | None:
    try:
        if pd.isna(value):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _int(value: Any) -> int:
    try:
        if pd.isna(value):
            return 0
        return int(float(value))
    except (TypeError, ValueError):
        return 0
