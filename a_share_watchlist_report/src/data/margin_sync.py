"""Sync official A-share margin financing (两融) market & stock-level tables into DuckDB.

Data sources (free, official exchange/CSFC feeds via AKShare):
- Market-wide daily history + official avg maintenance collateral ratio:
  `ak.stock_margin_account_info()` (3,400+ trading days).
- Stock-level daily margin detail (T+1 exchange release):
  `ak.stock_margin_detail_sse(date)` + `ak.stock_margin_detail_szse(date)`.

Idempotent primary keys ensure repeated runs never create duplicate rows.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import akshare as ak
import duckdb
import numpy as np
import pandas as pd


MARKET_DDL = """
CREATE TABLE IF NOT EXISTS margin_market_daily (
    trade_date INTEGER PRIMARY KEY,
    margin_balance_yi DOUBLE,
    short_balance_yi DOUBLE,
    total_margin_yi DOUBLE,
    margin_buy_yi DOUBLE,
    short_sell_yi DOUBLE,
    collateral_value_yi DOUBLE,
    avg_maintenance_ratio DOUBLE,
    debt_investor_count DOUBLE,
    margin_balance_chg_1d_yi DOUBLE,
    margin_balance_chg_5d_yi DOUBLE,
    margin_zscore_60d DOUBLE,
    margin_pct_rank_250d DOUBLE,
    source VARCHAR
)
"""

STOCK_DDL = """
CREATE TABLE IF NOT EXISTS margin_stock_daily (
    trade_date INTEGER NOT NULL,
    ts_code VARCHAR NOT NULL,
    symbol VARCHAR NOT NULL,
    name VARCHAR,
    margin_balance DOUBLE,
    margin_buy DOUBLE,
    margin_repay DOUBLE,
    margin_net_buy DOUBLE,
    short_balance DOUBLE,
    source VARCHAR,
    PRIMARY KEY (trade_date, ts_code)
)
"""


def _to_float(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce")


def _parse_trade_date(val: Any) -> int | None:
    if val is None or (isinstance(val, float) and np.isnan(val)):
        return None
    s = str(val).strip().replace("-", "").replace("/", "")[:8]
    if len(s) == 8 and s.isdigit():
        return int(s)
    return None


def sync_margin_market(con: duckdb.DuckDBPyConnection) -> dict[str, Any]:
    con.execute(MARKET_DDL)
    df = ak.stock_margin_account_info()
    if df is None or df.empty:
        return {"rows_upserted": 0, "latest_date": None, "warning": "empty stock_margin_account_info"}

    out = pd.DataFrame()
    out["trade_date"] = df["日期"].map(_parse_trade_date)
    out = out.dropna(subset=["trade_date"]).copy()
    out["trade_date"] = out["trade_date"].astype(int)

    # Align indices after dropna
    src = df.loc[out.index]
    out["margin_balance_yi"] = _to_float(src.get("融资余额", pd.Series(dtype=float)))
    out["short_balance_yi"] = _to_float(src.get("融券余额", pd.Series(dtype=float)))
    out["total_margin_yi"] = out["margin_balance_yi"].fillna(0.0) + out["short_balance_yi"].fillna(0.0)
    out["margin_buy_yi"] = _to_float(src.get("融资买入额", pd.Series(dtype=float)))
    out["short_sell_yi"] = _to_float(src.get("融券卖出额", pd.Series(dtype=float)))
    out["collateral_value_yi"] = _to_float(src.get("担保物总价值", pd.Series(dtype=float)))
    out["avg_maintenance_ratio"] = _to_float(src.get("平均维持担保比例", pd.Series(dtype=float)))
    out["debt_investor_count"] = _to_float(src.get("有融资融券负债的投资者数量", pd.Series(dtype=float)))

    out = out.drop_duplicates(subset=["trade_date"], keep="last").sort_values("trade_date").reset_index(drop=True)

    # Derived rolling statistics (strictly causal trailing windows)
    mb = out["margin_balance_yi"]
    out["margin_balance_chg_1d_yi"] = mb.diff(1)
    out["margin_balance_chg_5d_yi"] = mb.diff(5)
    roll_mean = mb.rolling(60, min_periods=20).mean()
    roll_std = mb.rolling(60, min_periods=20).std()
    out["margin_zscore_60d"] = np.where(roll_std > 1e-6, (mb - roll_mean) / roll_std, np.nan)

    def _pct_rank(arr: np.ndarray) -> float:
        valid = arr[~np.isnan(arr)]
        if len(valid) < 20:
            return np.nan
        last = valid[-1]
        return float((valid <= last).mean() * 100.0)

    out["margin_pct_rank_250d"] = mb.rolling(250, min_periods=30).apply(_pct_rank, raw=True)
    out["source"] = "csfc_akshare"

    con.register("_tmp_margin_market", out)
    con.execute("DELETE FROM margin_market_daily WHERE trade_date IN (SELECT trade_date FROM _tmp_margin_market)")
    con.execute("INSERT INTO margin_market_daily SELECT * FROM _tmp_margin_market")
    con.unregister("_tmp_margin_market")

    latest = int(out["trade_date"].max()) if len(out) else None
    return {"rows_upserted": len(out), "latest_date": latest}


def _fetch_sse_detail(date_str: str) -> pd.DataFrame:
    df = ak.stock_margin_detail_sse(date=date_str)
    if df is None or df.empty:
        return pd.DataFrame()
    out = pd.DataFrame()
    out["symbol"] = df["标的证券代码"].astype(str).str.strip().str.zfill(6)
    out["ts_code"] = out["symbol"] + ".SH"
    out["name"] = df.get("标的证券简称", "").astype(str).str.strip()
    out["margin_balance"] = _to_float(df.get("融资余额", pd.Series(dtype=float)))
    out["margin_buy"] = _to_float(df.get("融资买入额", pd.Series(dtype=float)))
    out["margin_repay"] = _to_float(df.get("融资偿还额", pd.Series(dtype=float)))
    out["short_balance"] = _to_float(df.get("融券余量金额", pd.Series(dtype=float)))
    out["trade_date"] = int(date_str)
    out["source"] = "sse_akshare"
    # Keep A-share stocks only (60xxxx / 68xxxx) and drop ETFs if desired; we keep all valid 6-digit codes matching stock_basic
    return out


def _fetch_szse_detail(date_str: str) -> pd.DataFrame:
    df = ak.stock_margin_detail_szse(date=date_str)
    if df is None or df.empty:
        return pd.DataFrame()
    out = pd.DataFrame()
    out["symbol"] = df["证券代码"].astype(str).str.strip().str.zfill(6)
    out["ts_code"] = out["symbol"] + ".SZ"
    out["name"] = df.get("证券简称", "").astype(str).str.strip()
    out["margin_balance"] = _to_float(df.get("融资余额", pd.Series(dtype=float)))
    out["margin_buy"] = _to_float(df.get("融资买入额", pd.Series(dtype=float)))
    out["margin_repay"] = np.nan
    out["short_balance"] = _to_float(df.get("融券余额", pd.Series(dtype=float)))
    out["trade_date"] = int(date_str)
    out["source"] = "szse_akshare"
    return out


def sync_margin_stocks(con: duckdb.DuckDBPyConnection, stock_days: int = 6) -> dict[str, Any]:
    con.execute(STOCK_DDL)
    # Candidate recent trade dates from local trade_calendar up to latest daily_bar date
    rows = con.execute(
        """
        SELECT trade_date FROM trade_calendar
        WHERE trade_date <= COALESCE((SELECT MAX(trade_date) FROM daily_bar), 99991231)
        ORDER BY trade_date DESC
        LIMIT ?
        """,
        [max(stock_days + 3, 10)],
    ).fetchall()
    cand_dates = [int(r[0]) for r in rows]
    valid_stocks = set(
        r[0] for r in con.execute("SELECT ts_code FROM stock_basic WHERE market IN ('SH', 'SZ')").fetchall()
    )

    fetched_frames: list[pd.DataFrame] = []
    dates_synced: list[int] = []
    errors: list[str] = []

    for dt in cand_dates:
        if len(dates_synced) >= stock_days:
            break
        ds = str(dt)
        day_parts: list[pd.DataFrame] = []
        for ex_name, fn in (("sse", _fetch_sse_detail), ("szse", _fetch_szse_detail)):
            try:
                part = fn(ds)
                if not part.empty:
                    part = part[part["ts_code"].isin(valid_stocks)]
                    if not part.empty:
                        day_parts.append(part)
            except Exception as exc:
                errors.append(f"{ex_name}@{ds}: {type(exc).__name__}")
        if day_parts:
            combined = pd.concat(day_parts, ignore_index=True)
            # Only count dates that have meaningful coverage (>= 500 stocks)
            if len(combined) >= 500:
                fetched_frames.append(combined)
                dates_synced.append(dt)

    if not fetched_frames:
        return {"rows_upserted": 0, "dates_synced": [], "errors": errors}

    all_df = pd.concat(fetched_frames, ignore_index=True)
    all_df = all_df.drop_duplicates(subset=["trade_date", "ts_code"], keep="last")
    all_df["margin_net_buy"] = np.nan

    # Upsert raw rows first
    all_df = all_df[
        [
            "trade_date",
            "ts_code",
            "symbol",
            "name",
            "margin_balance",
            "margin_buy",
            "margin_repay",
            "margin_net_buy",
            "short_balance",
            "source",
        ]
    ]
    con.register("_tmp_margin_stock", all_df)
    con.execute(
        """
        DELETE FROM margin_stock_daily
        USING _tmp_margin_stock t
        WHERE margin_stock_daily.trade_date = t.trade_date
          AND margin_stock_daily.ts_code = t.ts_code
        """
    )
    con.execute("INSERT INTO margin_stock_daily SELECT * FROM _tmp_margin_stock")
    con.unregister("_tmp_margin_stock")

    # Recompute cross-exchange consistent margin_net_buy = margin_balance - lag(margin_balance)
    # Fallback to (margin_buy - margin_repay) on the oldest stored day where lag is NULL
    con.execute(
        """
        WITH calc AS (
            SELECT trade_date, ts_code,
                   COALESCE(
                       margin_balance - LAG(margin_balance) OVER (PARTITION BY ts_code ORDER BY trade_date),
                       margin_buy - margin_repay
                   ) AS net_buy
            FROM margin_stock_daily
        )
        UPDATE margin_stock_daily m
        SET margin_net_buy = c.net_buy
        FROM calc c
        WHERE m.trade_date = c.trade_date AND m.ts_code = c.ts_code
        """
    )

    return {
        "rows_upserted": len(all_df),
        "dates_synced": sorted(dates_synced),
        "latest_date": max(dates_synced) if dates_synced else None,
        "errors": errors[:10],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync official A-share margin tables into DuckDB")
    parser.add_argument("--db", required=True, help="Path to market.duckdb")
    parser.add_argument("--stock-days", type=int, default=6, help="Recent trading days of stock margin detail to sync")
    parser.add_argument("--json", action="store_true", help="Output JSON summary")
    args = parser.parse_args()

    t0 = time.time()
    db_path = Path(args.db)
    if not db_path.exists():
        print(f"DuckDB not found: {db_path}", file=sys.stderr)
        return 1

    con = duckdb.connect(str(db_path))
    try:
        market_res = sync_margin_market(con)
        stock_res = sync_margin_stocks(con, stock_days=max(1, args.stock_days))
        total_mkt = con.execute("SELECT COUNT(*), MIN(trade_date), MAX(trade_date) FROM margin_market_daily").fetchone()
        total_stk = con.execute("SELECT COUNT(*), COUNT(DISTINCT trade_date), MAX(trade_date) FROM margin_stock_daily").fetchone()
    finally:
        con.close()

    summary = {
        "ok": True,
        "synced_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "elapsed_sec": round(time.time() - t0, 2),
        "margin_market": {
            **market_res,
            "table_rows": total_mkt[0],
            "min_date": total_mkt[1],
            "max_date": total_mkt[2],
        },
        "margin_stock": {
            **stock_res,
            "table_rows": total_stk[0],
            "distinct_dates": total_stk[1],
            "max_date": total_stk[2],
        },
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False))
    else:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
