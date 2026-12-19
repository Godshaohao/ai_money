from pathlib import Path
from datetime import datetime
import os
import time

import pandas as pd

try:
    import akshare as ak
except ImportError:  # pragma: no cover - exercised in environments without runtime deps
    ak = None

from src.data.data_cache import read_daily_bar_cache, write_daily_bar_cache
from src.data.data_normalizer import empty_daily_bar_frame, normalize_stock_hist_frame
from src.data.eastmoney_client import fetch_stock_hist_eastmoney
from src.schemas import DAILY_BAR_COLUMNS, INDEX_PRICE_COLUMNS, PRICE_CACHE_COLUMNS, PRICE_COLUMNS


def _normalize_stock_frame(frame: pd.DataFrame, symbol: str) -> pd.DataFrame:
    daily_bars = normalize_stock_hist_frame(frame, symbol)
    return daily_bars[PRICE_COLUMNS].copy()


def _normalize_index_frame(frame: pd.DataFrame, index_code: str, index_name: str) -> pd.DataFrame:
    renamed = frame.rename(columns={"日期": "date", "收盘": "close"})
    missing = [column for column in ["date", "close"] if column not in renamed.columns]
    if missing:
        raise ValueError(f"AKShare index data for {index_name} missing columns: {', '.join(missing)}")

    normalized = renamed[["date", "close"]].copy()
    normalized["date"] = pd.to_datetime(normalized["date"])
    normalized["index_name"] = index_name
    normalized["index_code"] = str(index_code)
    normalized["close"] = pd.to_numeric(normalized["close"], errors="coerce")
    return normalized[INDEX_PRICE_COLUMNS].sort_values(["index_name", "date"]).reset_index(drop=True)


def _prefixed_index_symbol(index_code: str) -> str:
    code = str(index_code).strip()
    if code.startswith(("sh", "sz")):
        return code
    if code.startswith("399"):
        return f"sz{code}"
    return f"sh{code}"


def _prefixed_stock_symbol(stock_code: str) -> str:
    code = str(stock_code).strip().zfill(6)
    if code.startswith(("5", "6", "9")):
        return f"sh{code}"
    if code.startswith(("4", "8")):
        return f"bj{code}"
    return f"sz{code}"


def fetch_stock_daily(symbol: str, start_date: str, end_date: str) -> pd.DataFrame:
    """Fetch one A-share stock daily history through AKShare."""
    daily_bars = fetch_stock_daily_bar(symbol, "", "", start_date, end_date)
    return daily_bars[PRICE_COLUMNS].copy()


def fetch_stock_daily_bar(
    symbol: str,
    name: str,
    industry: str,
    start_date: str,
    end_date: str,
) -> pd.DataFrame:
    """Fetch one A-share stock daily history with V1 cache columns."""
    if ak is None:
        raise RuntimeError("AKShare is not installed. Install requirements.txt before running the report.")
    stock_symbol = str(symbol).strip().zfill(6)
    if os.getenv("A_SHARE_HISTORY_PROVIDER", "").strip().lower() in {"tx", "tencent"}:
        return _fetch_stock_daily_bar_tx(stock_symbol, name, industry, start_date, end_date)
    try:
        raw = ak.stock_zh_a_hist(
            symbol=stock_symbol,
            period="daily",
            start_date=start_date,
            end_date=end_date,
            adjust="qfq",
        )
    except Exception:
        try:
            raw = fetch_stock_hist_eastmoney(
                symbol=stock_symbol,
                period="daily",
                start_date=start_date,
                end_date=end_date,
                adjust="qfq",
            )
        except Exception:
            return _fetch_stock_daily_bar_tx(stock_symbol, name, industry, start_date, end_date)
    return normalize_stock_hist_frame(raw, symbol, name, industry, adjust="qfq")


def _fetch_stock_daily_bar_tx(
    stock_symbol: str,
    name: str,
    industry: str,
    start_date: str,
    end_date: str,
) -> pd.DataFrame:
    raw = ak.stock_zh_a_hist_tx(
        symbol=_prefixed_stock_symbol(stock_symbol),
        start_date=start_date,
        end_date=end_date,
        adjust="qfq",
        timeout=15,
    )
    return normalize_stock_hist_frame(raw, stock_symbol, name, industry, source="akshare_tencent", adjust="qfq")


def fetch_index_daily(index_code: str, index_name: str, start_date: str, end_date: str) -> pd.DataFrame:
    """Fetch one A-share index daily history through AKShare."""
    if ak is None:
        raise RuntimeError("AKShare is not installed. Install requirements.txt before running the report.")
    try:
        raw = ak.stock_zh_index_daily(symbol=_prefixed_index_symbol(index_code))
    except Exception as exc:
        raise RuntimeError(f"AKShare index fetch failed for {index_name}({index_code}): {exc}") from exc
    normalized = _normalize_index_frame(raw, index_code, index_name)
    start = pd.to_datetime(start_date)
    end = pd.to_datetime(end_date)
    return normalized.loc[(normalized["date"] >= start) & (normalized["date"] <= end)].reset_index(drop=True)


def price_cache_frame_from_daily_bars(daily_bars: pd.DataFrame) -> pd.DataFrame:
    """Build the online price cache shape from full daily bars."""
    if daily_bars.empty:
        return pd.DataFrame(columns=PRICE_CACHE_COLUMNS)
    frame = daily_bars.copy()
    for column in PRICE_CACHE_COLUMNS:
        if column not in frame.columns:
            frame[column] = pd.NA
    return frame[PRICE_CACHE_COLUMNS].copy()


def normalize_price_cache_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Read old or new prices.parquet files into the current online cache shape."""
    if frame.empty:
        return pd.DataFrame(columns=PRICE_CACHE_COLUMNS)
    missing = [column for column in PRICE_COLUMNS if column not in frame.columns]
    if missing:
        raise ValueError(f"price cache missing columns: {', '.join(missing)}")
    normalized = frame.copy()
    for column in PRICE_CACHE_COLUMNS:
        if column not in normalized.columns:
            normalized[column] = pd.NA
    return normalized[PRICE_CACHE_COLUMNS].copy()


def build_price_cache(
    universe: pd.DataFrame,
    config: dict,
    output_path: str | Path,
    daily_bar_output_path: str | Path | None = None,
    failed_symbols: list[str] | None = None,
    refresh_attempts: list[dict] | None = None,
) -> pd.DataFrame:
    """Fetch all universe stocks and write data/prices.parquet."""
    end_date = datetime.today().strftime("%Y%m%d")
    output = Path(output_path)
    existing_prices = _read_existing_prices(output)
    existing_daily_bars = (
        read_daily_bar_cache(Path(daily_bar_output_path))
        if daily_bar_output_path is not None and Path(daily_bar_output_path).exists()
        else empty_daily_bar_frame()
    )
    daily_bar_frames = []
    for row in _universe_rows_requiring_refresh(universe, existing_prices, str(config["start_date"])):
        symbol = str(row["symbol"]).zfill(6)
        start_date = str(row.pop("_refresh_start_date"))
        try:
            frame = fetch_stock_daily_bar(
                symbol,
                str(row.get("name", "")),
                str(row.get("industry", "")),
                start_date,
                end_date,
            )
        except Exception as exc:
            if failed_symbols is not None:
                failed_symbols.append(symbol)
            _append_refresh_attempt(refresh_attempts, symbol, "REFRESH_FAILED", _failure_reason(exc))
        else:
            if frame.empty:
                if failed_symbols is not None:
                    failed_symbols.append(symbol)
                _append_refresh_attempt(refresh_attempts, symbol, "REFRESH_FAILED", "empty daily-bar response")
            else:
                daily_bar_frames.append(frame)
                _append_refresh_attempt(refresh_attempts, symbol, "REFRESHED", "daily bars refreshed", _frame_source(frame))
        time.sleep(0.2)

    fetched_daily_bars = pd.concat(daily_bar_frames, ignore_index=True) if daily_bar_frames else empty_daily_bar_frame()
    fetched_daily_bars = fetched_daily_bars[DAILY_BAR_COLUMNS].copy()
    daily_bars = _merge_daily_bars(existing_daily_bars, fetched_daily_bars)
    prices = price_cache_frame_from_daily_bars(daily_bars)
    prices = _merge_price_frames(existing_prices, prices)
    output.parent.mkdir(parents=True, exist_ok=True)
    prices.to_parquet(output, index=False)
    if daily_bar_output_path is not None:
        write_daily_bar_cache(daily_bars, daily_bar_output_path)
    return prices


def backfill_price_cache(
    targets: pd.DataFrame,
    config: dict,
    output_path: str | Path,
    daily_bar_output_path: str | Path,
    sleep_seconds: float = 0.2,
    refresh_attempts: list[dict] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
    """Append missing stock histories to the local price and daily-bar cache."""
    output = Path(output_path)
    daily_output = Path(daily_bar_output_path)
    prices = _read_existing_prices(output)
    daily_bars = read_daily_bar_cache(daily_output) if daily_output.exists() else empty_daily_bar_frame()
    if not daily_bars.empty:
        prices = pd.concat([prices, price_cache_frame_from_daily_bars(daily_bars)], ignore_index=True)
        prices["symbol"] = prices["symbol"].astype(str).str.zfill(6)
        prices = prices.drop_duplicates(subset=["symbol", "date"], keep="last").sort_values(["symbol", "date"])
    failed_symbols: list[str] = []
    fetched_daily_bars: list[pd.DataFrame] = []
    for row in _target_rows_requiring_refresh(targets, prices, str(config["start_date"])):
        symbol = str(row["symbol"]).zfill(6)
        start_date = str(row.pop("_refresh_start_date", config["start_date"]))
        try:
            frame = fetch_stock_daily_bar(
                symbol,
                str(row.get("name", "")),
                str(row.get("industry", "")),
                start_date,
                datetime.today().strftime("%Y%m%d"),
            )
        except Exception as exc:
            failed_symbols.append(symbol)
            _append_refresh_attempt(refresh_attempts, symbol, "REFRESH_FAILED", _failure_reason(exc))
        else:
            if frame.empty:
                failed_symbols.append(symbol)
                _append_refresh_attempt(refresh_attempts, symbol, "REFRESH_FAILED", "empty daily-bar response")
            else:
                fetched_daily_bars.append(frame)
                _append_refresh_attempt(refresh_attempts, symbol, "REFRESHED", "daily bars refreshed", _frame_source(frame))
        time.sleep(sleep_seconds)

    if fetched_daily_bars:
        fetched = pd.concat(fetched_daily_bars, ignore_index=True)[DAILY_BAR_COLUMNS].copy()
        daily_bars = pd.concat([daily_bars, fetched], ignore_index=True)
        daily_bars["symbol"] = daily_bars["symbol"].astype(str).str.zfill(6)
        daily_bars = daily_bars.drop_duplicates(subset=["symbol", "date"], keep="last").sort_values(
            ["symbol", "date"]
        )
        prices = pd.concat([prices, price_cache_frame_from_daily_bars(fetched)], ignore_index=True)
        prices["symbol"] = prices["symbol"].astype(str).str.zfill(6)
        prices = prices.drop_duplicates(subset=["symbol", "date"], keep="last").sort_values(["symbol", "date"])

    output.parent.mkdir(parents=True, exist_ok=True)
    prices[PRICE_CACHE_COLUMNS].to_parquet(output, index=False)
    if not daily_bars.empty:
        write_daily_bar_cache(daily_bars[DAILY_BAR_COLUMNS], daily_output)
    return prices[PRICE_CACHE_COLUMNS].reset_index(drop=True), daily_bars[DAILY_BAR_COLUMNS].reset_index(drop=True), failed_symbols


def _read_existing_prices(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=PRICE_CACHE_COLUMNS)
    frame = pd.read_parquet(path)
    return normalize_price_cache_frame(frame)


def _merge_price_frames(existing: pd.DataFrame, fetched: pd.DataFrame) -> pd.DataFrame:
    frames = [frame for frame in [existing, fetched] if not frame.empty]
    if not frames:
        return pd.DataFrame(columns=PRICE_CACHE_COLUMNS)
    merged = pd.concat(frames, ignore_index=True)
    merged["symbol"] = merged["symbol"].astype(str).str.zfill(6)
    merged["date"] = pd.to_datetime(merged["date"], errors="coerce")
    merged = merged.dropna(subset=["date"])
    return (
        merged[PRICE_CACHE_COLUMNS]
        .drop_duplicates(subset=["symbol", "date"], keep="last")
        .sort_values(["symbol", "date"])
        .reset_index(drop=True)
    )


def _merge_daily_bars(existing: pd.DataFrame, fetched: pd.DataFrame) -> pd.DataFrame:
    frames = [frame for frame in [existing, fetched] if not frame.empty]
    if not frames:
        return empty_daily_bar_frame()
    merged = pd.concat(frames, ignore_index=True)
    merged["symbol"] = merged["symbol"].astype(str).str.zfill(6)
    merged["date"] = pd.to_datetime(merged["date"], errors="coerce")
    merged = merged.dropna(subset=["date"])
    return (
        merged[DAILY_BAR_COLUMNS]
        .drop_duplicates(subset=["symbol", "date"], keep="last")
        .sort_values(["symbol", "date"])
        .reset_index(drop=True)
    )


def _target_rows_requiring_refresh(targets: pd.DataFrame, prices: pd.DataFrame, config_start_date: str) -> list[dict]:
    if targets.empty:
        return []
    frame = targets.copy()
    frame["symbol"] = frame["symbol"].astype(str).str.zfill(6)
    frame["_target_trade_date"] = _target_trade_dates(frame)
    frame = frame.sort_values(["symbol", "_target_trade_date"], na_position="first")
    frame = frame.drop_duplicates(subset=["symbol"], keep="last")
    latest_by_symbol = _latest_price_dates(prices)

    rows: list[dict] = []
    for row in frame.to_dict("records"):
        symbol = str(row["symbol"]).zfill(6)
        latest_price_date = latest_by_symbol.get(symbol)
        target_trade_date = row.get("_target_trade_date")
        if latest_price_date is None or pd.isna(latest_price_date):
            rows.append(
                {
                    **{key: value for key, value in row.items() if key != "_target_trade_date"},
                    "_refresh_start_date": _missing_target_start_date(target_trade_date, config_start_date),
                }
            )
            continue
        if pd.notna(target_trade_date) and latest_price_date < target_trade_date:
            rows.append(
                {
                    **{key: value for key, value in row.items() if key != "_target_trade_date"},
                    "_refresh_start_date": latest_price_date.strftime("%Y%m%d"),
                }
            )
    return rows


def _universe_rows_requiring_refresh(
    universe: pd.DataFrame,
    prices: pd.DataFrame,
    config_start_date: str,
) -> list[dict]:
    if universe.empty:
        return []
    latest_by_symbol = _latest_price_dates(prices)
    rows: list[dict] = []
    for row in universe.to_dict("records"):
        symbol = str(row["symbol"]).zfill(6)
        latest_price_date = latest_by_symbol.get(symbol)
        rows.append(
            {
                **row,
                "symbol": symbol,
                "_refresh_start_date": (
                    latest_price_date.strftime("%Y%m%d")
                    if latest_price_date is not None and pd.notna(latest_price_date)
                    else str(config_start_date)
                ),
            }
        )
    return rows


def _append_refresh_attempt(
    attempts: list[dict] | None,
    symbol: str,
    state: str,
    reason: str,
    source: str = "",
) -> None:
    if attempts is None:
        return
    attempts.append(
        {
            "symbol": str(symbol).zfill(6),
            "state": state,
            "reason": reason,
            "attempted_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "source": source,
        }
    )


def _failure_reason(exc: Exception) -> str:
    return f"{type(exc).__name__}: {exc}"


def _frame_source(frame: pd.DataFrame) -> str:
    if "source" not in frame.columns or frame.empty:
        return ""
    return str(frame.iloc[-1].get("source", "") or "")


def _target_trade_dates(frame: pd.DataFrame) -> pd.Series:
    for column in ["trade_date", "date"]:
        if column in frame.columns:
            return pd.to_datetime(frame[column], errors="coerce")
    return pd.Series(pd.NaT, index=frame.index)


def _latest_price_dates(prices: pd.DataFrame) -> dict[str, pd.Timestamp]:
    if prices.empty or "symbol" not in prices.columns or "date" not in prices.columns:
        return {}
    frame = prices[["symbol", "date"]].copy()
    frame["symbol"] = frame["symbol"].astype(str).str.zfill(6)
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    frame = frame.dropna(subset=["date"])
    if frame.empty:
        return {}
    return frame.groupby("symbol")["date"].max().to_dict()


def _missing_target_start_date(target_trade_date: object, config_start_date: str) -> str:
    target_ts = pd.to_datetime(target_trade_date, errors="coerce")
    if pd.isna(target_ts):
        return str(config_start_date)
    bounded = target_ts - pd.Timedelta(days=365)
    config_ts = pd.to_datetime(str(config_start_date), errors="coerce", format="%Y%m%d")
    if pd.notna(config_ts) and config_ts > bounded:
        return config_ts.strftime("%Y%m%d")
    return bounded.strftime("%Y%m%d")


def build_index_price_cache(config: dict, output_path: str | Path) -> pd.DataFrame:
    """Fetch configured market indices and write data/index_prices.parquet."""
    end_date = datetime.today().strftime("%Y%m%d")
    frames = []
    for index_name, index_code in config["market_indices"].items():
        frames.append(fetch_index_daily(str(index_code), str(index_name), config["start_date"], end_date))
        time.sleep(0.2)

    index_prices = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=INDEX_PRICE_COLUMNS)
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    index_prices.to_parquet(output, index=False)
    return index_prices
