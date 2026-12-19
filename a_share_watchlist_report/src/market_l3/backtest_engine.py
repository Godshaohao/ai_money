"""A-Share Constrained Historical Strategy Backtester & Regime/OOS Evaluator.

Strictly enforces realistic China A-share execution constraints:
1. Zero future leakage: signal generated strictly from L2/L3 facts <= T close.
2. Entry at T+1 open (hfq_open), BLOCKED if:
   - Stock is suspended on T+1 (no bar on T+1)
   - T+1 is one-word limit-up (open == high == low == close and is_limit_up)
   - T+1 opens at/above statutory limit-up price (open >= xr_prev_close * (1 + limit_pct/100) - 0.005)
3. T+1 holding rule: earliest exit is T+1 + hold_days (hold_days >= 1, selling at close).
4. Liquidity trap exit constraint: if the scheduled exit bar is suspended or
   one-word limit-down (open == high == low == close and is_limit_down), exit
   is forced to delay to the next tradeable bar (up to max_exit_delay_days).
5. Explicit friction costs: bilateral commission + sell-side stamp duty + bilateral slippage.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import time

import duckdb
import numpy as np
import pandas as pd


@dataclass(frozen=True)
class BacktestCosts:
    commission_rate: float = 0.00025  # 0.025% each side
    stamp_duty_rate: float = 0.0005   # 0.05% sell side (statutory A-share post-2023)
    slippage_rate: float = 0.0010     # 0.10% each side

    @property
    def total_round_trip_cost(self) -> float:
        return 2.0 * self.commission_rate + self.stamp_duty_rate + 2.0 * self.slippage_rate


STRATEGIES: dict[str, dict[str, str]] = {
    "first_to_second": {
        "name": "首板接力 (一进二)",
        "description": "T日非ST、非一字首板涨停(成交额>=2亿)，T+1开盘可买时介入",
        "where_sql": """
            sf.streak_limit_up = 1
            AND sf.body_ratio IS NOT NULL
            AND sf.amount >= 2e8
            AND COALESCE(ss.is_st, sb.is_st, FALSE) = FALSE
        """,
    },
    "second_to_third": {
        "name": "二板接力 (二进三)",
        "description": "T日非ST二连板涨停(成交额>=3亿)，T+1开盘可买时介入",
        "where_sql": """
            sf.streak_limit_up = 2
            AND sf.amount >= 3e8
            AND COALESCE(ss.is_st, sb.is_st, FALSE) = FALSE
        """,
    },
    "pullback_low_absorb": {
        "name": "强势趋势低吸回踩",
        "description": "20日强趋势(百分位>=80%) + 站上MA60 + MA20上行 + 缩量回踩距20日高点[-12%, -4%] + 5日均额>=3亿",
        "where_sql": """
            sf.ret_20d_pct_rank >= 0.80
            AND sf.above_ma60 = TRUE
            AND sf.ma20_slope_5d > 0.005
            AND sf.drawdown_from_20d_high BETWEEN -0.12 AND -0.04
            AND sf.vol_ratio_5d <= 0.85
            AND sf.amount_ma5 >= 3e8
            AND sf.is_limit_up = FALSE
            AND sf.is_limit_down = FALSE
            AND COALESCE(ss.is_st, sb.is_st, FALSE) = FALSE
        """,
    },
    "breakout_momentum": {
        "name": "放量20日新高突破",
        "description": "突破前20日最高价 + MA5/20/60多头 + 放量(vol_ratio_5d>=1.5) + 成交额>=5亿 + 非涨停收盘",
        "where_sql": """
            sf.breakout_20d = TRUE
            AND sf.above_ma5 = TRUE
            AND sf.above_ma20 = TRUE
            AND sf.above_ma60 = TRUE
            AND sf.vol_ratio_5d >= 1.5
            AND sf.amount >= 5e8
            AND sf.is_limit_up = FALSE
            AND COALESCE(ss.is_st, sb.is_st, FALSE) = FALSE
        """,
    },
}


def _summarize_returns(df: pd.DataFrame) -> dict:
    if df.empty:
        return {
            "trades": 0,
            "win_rate_pct": None,
            "mean_net_ret_pct": None,
            "median_net_ret_pct": None,
            "profit_factor": None,
            "max_loss_pct": None,
            "max_gain_pct": None,
            "std_ret_pct": None,
            "sharpe_per_trade": None,
        }
    rets = df["net_ret"].to_numpy(dtype=float)
    wins = rets[rets > 0]
    losses = rets[rets < 0]
    gross_win = float(wins.sum()) if len(wins) else 0.0
    gross_loss = float(abs(losses.sum())) if len(losses) else 0.0
    pf = round(gross_win / gross_loss, 3) if gross_loss > 1e-12 else (999.0 if gross_win > 0 else None)
    mean_r = float(np.mean(rets))
    std_r = float(np.std(rets, ddof=1)) if len(rets) > 1 else 0.0
    sharpe = round(mean_r / std_r, 3) if std_r > 1e-12 else None
    return {
        "trades": int(len(rets)),
        "win_rate_pct": round(float(np.mean(rets > 0) * 100.0), 2),
        "mean_net_ret_pct": round(mean_r * 100.0, 3),
        "median_net_ret_pct": round(float(np.median(rets)) * 100.0, 3),
        "profit_factor": pf,
        "max_loss_pct": round(float(np.min(rets)) * 100.0, 2),
        "max_gain_pct": round(float(np.max(rets)) * 100.0, 2),
        "std_ret_pct": round(std_r * 100.0, 3),
        "sharpe_per_trade": sharpe,
    }


def run_constrained_backtest(
    db_path: Path,
    strategy: str,
    start_date: int = 20200101,
    end_date: int | None = None,
    hold_days: int = 3,
    oos_split_date: int = 20240101,
    costs: BacktestCosts = BacktestCosts(),
    max_exit_delay_days: int = 10,
) -> dict:
    """Run an A-share constrained event-study backtest for a registered L3 strategy."""
    if strategy not in STRATEGIES:
        raise ValueError(f"Unknown strategy '{strategy}'. Allowed: {', '.join(STRATEGIES.keys())}")
    if hold_days < 1:
        raise ValueError("hold_days must be >= 1 (A-share T+1 rule forbids same-day sell)")

    t0 = time.perf_counter()
    db_path = Path(db_path).resolve()
    spec = STRATEGIES[strategy]

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        eff_end = int(end_date) if end_date is not None else int(
            con.execute("SELECT MAX(trade_date) FROM stock_factors_daily").fetchone()[0]
        )

        # Build calendar index to check exact T+1 suspension vs trading day!
        cal_dates = [
            int(r[0])
            for r in con.execute(
                "SELECT DISTINCT trade_date FROM daily_bar WHERE trade_date >= ? ORDER BY trade_date",
                [start_date],
            ).fetchall()
        ]
        if not cal_dates:
            raise RuntimeError("No trading dates found in daily_bar for requested range.")
        next_cal_map = {cal_dates[i]: cal_dates[i + 1] for i in range(len(cal_dates) - 1)}

        has_cycle = (
            con.execute(
                "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='main' AND table_name='market_cycle_daily'"
            ).fetchall()[0][0]
            > 0
        )
        cycle_join = (
            "LEFT JOIN market_cycle_daily mc ON mc.trade_date = sf.trade_date"
            if has_cycle
            else "LEFT JOIN (SELECT CAST(NULL AS INTEGER) AS trade_date, CAST('UNKNOWN' AS VARCHAR) AS cycle_state WHERE FALSE) mc ON FALSE"
        )

        # 1. Fetch all signals strictly at T close (zero future data!)
        sig_df = con.execute(
            f"""
            SELECT
                sf.trade_date AS signal_date,
                sf.ts_code,
                sf.board,
                sf.close AS signal_close,
                sf.hfq_close AS signal_hfq_close,
                COALESCE(mc.cycle_state, 'UNKNOWN') AS cycle_state
            FROM stock_factors_daily sf
            LEFT JOIN stock_basic sb ON sb.ts_code = sf.ts_code
            LEFT JOIN stock_status_snapshot ss ON ss.ts_code = sf.ts_code AND ss.snapshot_date = sf.trade_date
            {cycle_join}
            WHERE sf.trade_date BETWEEN ? AND ?
              AND ({spec['where_sql']})
            ORDER BY sf.trade_date, sf.ts_code
            """,
            [start_date, eff_end],
        ).fetchdf()

        total_signals = len(sig_df)
        if total_signals == 0:
            return {
                "ok": True,
                "strategy": strategy,
                "strategy_name": spec["name"],
                "start_date": start_date,
                "end_date": eff_end,
                "hold_days": hold_days,
                "total_signals": 0,
                "filled_trades": 0,
                "elapsed_ms": int((time.perf_counter() - t0) * 1000),
            }

        # Filter out signals on the very last day of the DB (no T+1 yet)
        sig_df["expected_entry_date"] = sig_df["signal_date"].map(next_cal_map)
        sig_df = sig_df.dropna(subset=["expected_entry_date"]).copy()
        sig_df["expected_entry_date"] = sig_df["expected_entry_date"].astype(int)

        # 2. Fetch execution bars for candidate symbols only (fast vectorized DuckDB pull!)
        sig_symbols = sorted(sig_df["ts_code"].unique().tolist())
        bars_df = con.execute(
            """
            WITH raw_bars AS (
                SELECT
                    d.ts_code,
                    d.board,
                    d.trade_date,
                    d.open,
                    d.high,
                    d.low,
                    d.close,
                    COALESCE(a.hfq_factor, 1.0) AS hfq_factor,
                    d.open * COALESCE(a.hfq_factor, 1.0) AS hfq_open,
                    d.close * COALESCE(a.hfq_factor, 1.0) AS hfq_close,
                    LAG(d.close, 1) OVER (PARTITION BY d.ts_code ORDER BY d.trade_date) AS prev_close,
                    LAG(COALESCE(a.hfq_factor, 1.0), 1) OVER (PARTITION BY d.ts_code ORDER BY d.trade_date) AS prev_hfq_factor
                FROM daily_bar d
                LEFT JOIN adj_factor a ON a.ts_code = d.ts_code AND a.trade_date = d.trade_date
                WHERE d.ts_code IN (SELECT UNNEST(?))
                  AND d.trade_date >= ?
            )
            SELECT
                ts_code,
                trade_date,
                open, high, low, close, hfq_open, hfq_close,
                CASE
                    WHEN prev_close > 0 AND hfq_factor > 0 AND prev_hfq_factor > 0
                    THEN prev_close * (prev_hfq_factor / hfq_factor)
                    ELSE prev_close
                END AS xr_prev_close,
                CASE WHEN board = 'CHINEXT' AND trade_date >= 20200824 THEN 20.0 ELSE 10.0 END AS limit_pct
            FROM raw_bars
            ORDER BY ts_code, trade_date
            """,
            [sig_symbols, start_date],
        ).fetchdf()
    finally:
        con.close()

    # Build fast per-symbol lookup arrays for exact A-share T+1 / limit-lock simulation
    sym_index: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}
    for sym, grp in bars_df.groupby("ts_code", sort=False):
        dates_arr = grp["trade_date"].to_numpy(dtype=np.int64)
        open_arr = grp["open"].to_numpy(dtype=np.float64)
        high_arr = grp["high"].to_numpy(dtype=np.float64)
        low_arr = grp["low"].to_numpy(dtype=np.float64)
        close_arr = grp["close"].to_numpy(dtype=np.float64)
        hfq_open_arr = grp["hfq_open"].to_numpy(dtype=np.float64)
        hfq_close_arr = grp["hfq_close"].to_numpy(dtype=np.float64)
        xr_prev_arr = grp["xr_prev_close"].to_numpy(dtype=np.float64)
        lim_arr = grp["limit_pct"].to_numpy(dtype=np.float64)
        # Precompute exact rounded limit-up / limit-down prices
        lu_price = np.round(xr_prev_arr * (1.0 + lim_arr / 100.0), 2)
        ld_price = np.round(xr_prev_arr * (1.0 - lim_arr / 100.0), 2)
        one_word_lu = (open_arr == high_arr) & (high_arr == low_arr) & (close_arr >= lu_price - 0.005)
        open_at_lu = open_arr >= lu_price - 0.005
        unbuyable_open = one_word_lu | open_at_lu
        one_word_ld = (open_arr == high_arr) & (high_arr == low_arr) & (close_arr <= ld_price + 0.005)
        sym_index[sym] = (dates_arr, hfq_open_arr, hfq_close_arr, unbuyable_open, one_word_ld, open_arr, close_arr, lu_price)

    blocked_suspended = 0
    blocked_limit_up = 0
    blocked_no_exit_horizon = 0
    delayed_limit_down_exits = 0
    trades: list[dict] = []

    buy_cost_mult = 1.0 + costs.commission_rate + costs.slippage_rate
    sell_cost_mult = 1.0 - costs.commission_rate - costs.stamp_duty_rate - costs.slippage_rate

    for row in sig_df.itertuples(index=False):
        sym = row.ts_code
        entry_dt = int(row.expected_entry_date)
        packed = sym_index.get(sym)
        if packed is None:
            blocked_suspended += 1
            continue
        dates_arr, hfq_open_arr, hfq_close_arr, unbuyable_open, one_word_ld, _, _, _ = packed

        pos = int(np.searchsorted(dates_arr, entry_dt))
        if pos >= len(dates_arr) or dates_arr[pos] != entry_dt:
            # Suspended on T+1!
            blocked_suspended += 1
            continue
        if bool(unbuyable_open[pos]):
            # Unfillable: one-word limit-up or opened at limit-up price!
            blocked_limit_up += 1
            continue

        entry_price = float(hfq_open_arr[pos])
        if entry_price <= 0:
            blocked_suspended += 1
            continue

        # Enforce T+1: earliest sell index is pos + hold_days (hold_days >= 1)
        exit_idx = pos + hold_days
        if exit_idx >= len(dates_arr):
            blocked_no_exit_horizon += 1
            continue

        # Delay exit if locked in one-word limit-down on scheduled exit bar
        delay_used = 0
        while exit_idx < len(dates_arr) and bool(one_word_ld[exit_idx]) and delay_used < max_exit_delay_days:
            exit_idx += 1
            delay_used += 1
        if exit_idx >= len(dates_arr):
            blocked_no_exit_horizon += 1
            continue
        if delay_used > 0:
            delayed_limit_down_exits += 1

        exit_price = float(hfq_close_arr[exit_idx])
        gross_ret = exit_price / entry_price - 1.0
        net_ret = (exit_price * sell_cost_mult) / (entry_price * buy_cost_mult) - 1.0

        trades.append(
            {
                "signal_date": int(row.signal_date),
                "entry_date": int(dates_arr[pos]),
                "exit_date": int(dates_arr[exit_idx]),
                "ts_code": sym,
                "board": row.board,
                "cycle_state": row.cycle_state,
                "delay_days": delay_used,
                "gross_ret": gross_ret,
                "net_ret": net_ret,
            }
        )

    trades_df = pd.DataFrame(trades)
    overall = _summarize_returns(trades_df)

    # Regime-stratified breakdown
    by_cycle: dict[str, dict] = {}
    if not trades_df.empty:
        for state, grp in trades_df.groupby("cycle_state"):
            by_cycle[str(state)] = _summarize_returns(grp)

    # In-sample vs Out-of-sample split
    is_summary = _summarize_returns(trades_df[trades_df["signal_date"] < oos_split_date]) if not trades_df.empty else _summarize_returns(trades_df)
    oos_summary = _summarize_returns(trades_df[trades_df["signal_date"] >= oos_split_date]) if not trades_df.empty else _summarize_returns(trades_df)

    evaluable = len(sig_df) - blocked_no_exit_horizon
    fill_rate = round(len(trades) / evaluable * 100.0, 2) if evaluable > 0 else 0.0

    return {
        "ok": True,
        "strategy": strategy,
        "strategy_name": spec["name"],
        "description": spec["description"],
        "start_date": start_date,
        "end_date": eff_end,
        "hold_days": hold_days,
        "oos_split_date": oos_split_date,
        "costs": {
            "commission_rate": costs.commission_rate,
            "stamp_duty_rate": costs.stamp_duty_rate,
            "slippage_rate": costs.slippage_rate,
            "round_trip_cost_pct": round(costs.total_round_trip_cost * 100.0, 3),
        },
        "execution_audit": {
            "total_signals": int(total_signals),
            "filled_trades": int(len(trades)),
            "blocked_limit_up_open": int(blocked_limit_up),
            "blocked_suspended": int(blocked_suspended),
            "blocked_no_exit_horizon": int(blocked_no_exit_horizon),
            "delayed_limit_down_exits": int(delayed_limit_down_exits),
            "fill_rate_pct": fill_rate,
        },
        "overall": overall,
        "in_sample": is_summary,
        "out_of_sample": oos_summary,
        "by_market_cycle": by_cycle,
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
    }
