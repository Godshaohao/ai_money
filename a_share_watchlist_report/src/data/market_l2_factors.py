"""L2 Deterministic Quantitative Factor Engine (DuckDB SQL vectorized + Python orchestration).

Builds and incrementally updates the 6 core L2 tables in data/market.duckdb:
- stock_factors_daily    PK (trade_date, ts_code)
- board_factors_daily    PK (trade_date, board_id)
- board_breadth_daily    PK (trade_date, board_id)
- market_metrics_daily   PK (trade_date)
- limit_ladder_daily     PK (trade_date, ts_code)
- factor_metadata        PK (factor_id, version)

Design invariants:
1. Full build and incremental build produce identical numeric results (verified by tests).
2. Zero future data leakage: all returns/MAs/breakouts use hfq_close and causal prior windows.
3. board_breadth_daily ONLY computes for dates that have real point-in-time board_member_snapshot.
4. Missing history yields NULL (never defaulted to 0).
5. Idempotent atomic transactions guarantee zero duplicate keys on re-runs.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import time

import duckdb

from src.data.factor_dictionary import CALC_VERSION, FACTOR_DICTIONARY

DEFAULT_FULL_START_DATE = 20150101
LOOKBACK_TRADING_DAYS = 260


def _ensure_l2_tables(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS factor_metadata (
            factor_id VARCHAR NOT NULL,
            version INTEGER NOT NULL,
            name VARCHAR NOT NULL,
            entity VARCHAR NOT NULL,
            table_name VARCHAR NOT NULL,
            definition VARCHAR NOT NULL,
            formula VARCHAR NOT NULL,
            unit VARCHAR NOT NULL,
            lookback_days INTEGER NOT NULL,
            dependencies_json VARCHAR NOT NULL,
            null_policy VARCHAR NOT NULL,
            point_in_time_policy VARCHAR NOT NULL,
            updated_at VARCHAR NOT NULL,
            PRIMARY KEY (factor_id, version)
        )
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS stock_factors_daily (
            trade_date INTEGER NOT NULL,
            ts_code VARCHAR NOT NULL,
            symbol VARCHAR NOT NULL,
            board VARCHAR NOT NULL,
            close DOUBLE NOT NULL,
            hfq_close DOUBLE NOT NULL,
            amount DOUBLE NOT NULL,
            volume BIGINT NOT NULL,
            ret_1d DOUBLE,
            ret_3d DOUBLE,
            ret_5d DOUBLE,
            ret_10d DOUBLE,
            ret_20d DOUBLE,
            ret_60d DOUBLE,
            ret_120d DOUBLE,
            ma5 DOUBLE,
            ma10 DOUBLE,
            ma20 DOUBLE,
            ma60 DOUBLE,
            ma120 DOUBLE,
            above_ma5 BOOLEAN,
            above_ma20 BOOLEAN,
            above_ma60 BOOLEAN,
            ma20_slope_5d DOUBLE,
            rs_vs_hs300_5d DOUBLE,
            rs_vs_hs300_20d DOUBLE,
            ret_20d_pct_rank DOUBLE,
            vol_ma5 DOUBLE,
            vol_ma10 DOUBLE,
            vol_ma20 DOUBLE,
            vol_ratio_5d DOUBLE,
            amount_ma5 DOUBLE,
            amount_rank_daily INTEGER,
            turnover_rate DOUBLE,
            turnover_sum_5d DOUBLE,
            float_mv DOUBLE,
            total_mv DOUBLE,
            atr_14 DOUBLE,
            volatility_10d DOUBLE,
            volatility_20d DOUBLE,
            pos_20d DOUBLE,
            pos_60d DOUBLE,
            pos_120d DOUBLE,
            pos_250d DOUBLE,
            breakout_20d BOOLEAN,
            breakout_60d BOOLEAN,
            breakout_120d BOOLEAN,
            drawdown_from_20d_high DOUBLE,
            drawdown_from_60d_high DOUBLE,
            is_limit_up BOOLEAN NOT NULL,
            is_limit_down BOOLEAN NOT NULL,
            limit_up_cnt_5d INTEGER,
            limit_up_cnt_10d INTEGER,
            limit_up_cnt_20d INTEGER,
            streak_limit_up INTEGER NOT NULL,
            prev_streak_limit_up INTEGER,
            body_ratio DOUBLE,
            upper_shadow_ratio DOUBLE,
            lower_shadow_ratio DOUBLE,
            gap_pct DOUBLE,
            calc_version INTEGER NOT NULL
        )
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS board_factors_daily (
            trade_date INTEGER NOT NULL,
            board_id VARCHAR NOT NULL,
            board_name VARCHAR NOT NULL,
            board_type VARCHAR NOT NULL,
            close DOUBLE NOT NULL,
            amount DOUBLE NOT NULL,
            ret_1d DOUBLE,
            ret_3d DOUBLE,
            ret_5d DOUBLE,
            ret_10d DOUBLE,
            ret_20d DOUBLE,
            amount_ma5 DOUBLE,
            amount_ratio_5d DOUBLE,
            rs_vs_hs300_5d DOUBLE,
            rs_vs_hs300_20d DOUBLE,
            strength_rank_5d INTEGER,
            strength_rank_20d INTEGER,
            rank_change_5d INTEGER,
            pct_rank_5d DOUBLE,
            pct_rank_20d DOUBLE,
            calc_version INTEGER NOT NULL
        )
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS board_breadth_daily (
            trade_date INTEGER NOT NULL,
            board_id VARCHAR NOT NULL,
            board_name VARCHAR NOT NULL,
            board_type VARCHAR NOT NULL,
            member_count INTEGER NOT NULL,
            active_member_count INTEGER NOT NULL,
            up_count INTEGER NOT NULL,
            down_count INTEGER NOT NULL,
            up_ratio DOUBLE,
            limit_up_count INTEGER NOT NULL,
            limit_up_ratio DOUBLE,
            median_ret_1d DOUBLE,
            mean_ret_1d DOUBLE,
            breakout_20d_ratio DOUBLE,
            total_member_amount DOUBLE,
            top3_amount_concentration DOUBLE,
            max_streak_limit_up INTEGER NOT NULL,
            leader_ts_code VARCHAR,
            leader_ret_1d DOUBLE,
            calc_version INTEGER NOT NULL
        )
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS market_metrics_daily (
            trade_date INTEGER NOT NULL,
            active_stocks INTEGER NOT NULL,
            up_count INTEGER NOT NULL,
            down_count INTEGER NOT NULL,
            flat_count INTEGER NOT NULL,
            up_ratio DOUBLE,
            mean_ret_1d DOUBLE,
            median_ret_1d DOUBLE,
            p10_ret_1d DOUBLE,
            p90_ret_1d DOUBLE,
            total_amount DOUBLE NOT NULL,
            amount_ma5 DOUBLE,
            amount_ma10 DOUBLE,
            amount_ma20 DOUBLE,
            top10pct_amount_share DOUBLE,
            top50_amount_share DOUBLE,
            limit_up_count INTEGER NOT NULL,
            limit_down_count INTEGER NOT NULL,
            big_up_count INTEGER NOT NULL,
            big_down_count INTEGER NOT NULL,
            first_board_count INTEGER NOT NULL,
            second_board_count INTEGER NOT NULL,
            third_plus_board_count INTEGER NOT NULL,
            max_streak INTEGER NOT NULL,
            limit_pool_count INTEGER,
            first_to_second_rate DOUBLE,
            second_to_third_rate DOUBLE,
            high_board_promote_rate DOUBLE,
            prev_limit_up_next_ret DOUBLE,
            prev_strong_next_ret DOUBLE,
            above_ma5_ratio DOUBLE,
            above_ma20_ratio DOUBLE,
            above_ma60_ratio DOUBLE,
            sh_main_median_ret DOUBLE,
            sz_main_median_ret DOUBLE,
            chinext_median_ret DOUBLE,
            large_cap_median_ret DOUBLE,
            small_cap_median_ret DOUBLE,
            calc_version INTEGER NOT NULL
        )
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS limit_ladder_daily (
            trade_date INTEGER NOT NULL,
            ts_code VARCHAR NOT NULL,
            symbol VARCHAR NOT NULL,
            name VARCHAR,
            board VARCHAR,
            close DOUBLE,
            pct_chg DOUBLE,
            amount DOUBLE,
            turnover_rate DOUBLE,
            float_mv DOUBLE,
            is_st_observed BOOLEAN,
            is_limit_up_price BOOLEAN NOT NULL,
            streak_count INTEGER NOT NULL,
            prev_streak_count INTEGER,
            promoted BOOLEAN NOT NULL,
            in_limit_pool BOOLEAN NOT NULL,
            first_limit_time VARCHAR,
            last_limit_time VARCHAR,
            break_count INTEGER,
            seal_amount DOUBLE,
            limit_up_stats VARCHAR,
            is_historical_st_approx BOOLEAN NOT NULL,
            calc_version INTEGER NOT NULL
        )
        """
    )


def _sync_factor_metadata(con: duckdb.DuckDBPyConnection, updated_at: str) -> int:
    rows = [
        (
            f["factor_id"],
            int(f["version"]),
            f["name"],
            f["entity"],
            f["table_name"],
            f["definition"],
            f["formula"],
            f["unit"],
            int(f["lookback_days"]),
            json.dumps(f["dependencies"], ensure_ascii=False),
            f["null_policy"],
            f["point_in_time_policy"],
            updated_at,
        )
        for f in FACTOR_DICTIONARY
    ]
    con.execute("DELETE FROM factor_metadata WHERE version = ?", [CALC_VERSION])
    con.executemany(
        """
        INSERT INTO factor_metadata (
            factor_id, version, name, entity, table_name, definition, formula,
            unit, lookback_days, dependencies_json, null_policy, point_in_time_policy, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )
    return len(rows)


def _resolve_lookback_start_date(
    con: duckdb.DuckDBPyConnection,
    from_date: int,
    lookback_days: int = LOOKBACK_TRADING_DAYS,
) -> int:
    """Find the trading date `lookback_days` open trading days before `from_date`."""
    row = con.execute(
        """
        WITH prev_dates AS (
            SELECT DISTINCT trade_date
            FROM daily_bar
            WHERE trade_date < ?
            ORDER BY trade_date DESC
            LIMIT ?
        )
        SELECT MIN(trade_date) FROM prev_dates
        """,
        [from_date, int(lookback_days)],
    ).fetchone()
    if row and row[0] is not None:
        return int(row[0])
    min_d = con.execute("SELECT MIN(trade_date) FROM daily_bar").fetchone()[0]
    return int(min_d) if min_d is not None else from_date


def _compute_stock_factors(
    con: duckdb.DuckDBPyConnection,
    window_start: int,
    from_date: int,
    to_date: int,
) -> int:
    """Compute stock_factors_daily for [from_date, to_date] using causal history from window_start."""
    has_share_cap = (
        con.execute(
            "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='main' AND table_name='share_capital'"
        ).fetchone()[0]
        > 0
    )
    has_status_snap = (
        con.execute(
            "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='main' AND table_name='stock_status_snapshot'"
        ).fetchone()[0]
        > 0
    )

    sc_cte = (
        """
        sc_clean AS (
            SELECT ts_code, change_date, post_float_10k, post_total_10k
            FROM share_capital
            WHERE post_float_10k > 0 OR post_total_10k > 0
            QUALIFY ROW_NUMBER() OVER (
                PARTITION BY ts_code, change_date
                ORDER BY post_float_10k DESC NULLS LAST, post_total_10k DESC NULLS LAST
            ) = 1
        ),
        """
        if has_share_cap
        else """
        sc_clean AS (
            SELECT CAST(NULL AS VARCHAR) AS ts_code, CAST(NULL AS INTEGER) AS change_date,
                   CAST(NULL AS DOUBLE) AS post_float_10k, CAST(NULL AS DOUBLE) AS post_total_10k
            WHERE FALSE
        ),
        """
    )

    status_join = (
        "LEFT JOIN stock_status_snapshot ss ON ss.ts_code = d.ts_code AND ss.snapshot_date = d.trade_date"
        if has_status_snap
        else "LEFT JOIN (SELECT CAST(NULL AS VARCHAR) AS ts_code, CAST(NULL AS INTEGER) AS snapshot_date, CAST(NULL AS BOOLEAN) AS is_st WHERE FALSE) ss ON FALSE"
    )

    # Note: we compute per-stock first_trade_date from instrument_summary (or MIN(trade_date) over full daily_bar)
    # so listing_bar_seq / first-5-day IPO rule is identical in full and incremental runs!
    sql = f"""
    WITH
    {sc_cte}
    first_seen AS (
        SELECT ts_code, MIN(trade_date) AS first_date
        FROM daily_bar
        GROUP BY ts_code
    ),
    hs300 AS (
        SELECT
            trade_date,
            close / NULLIF(LAG(close, 5) OVER (ORDER BY trade_date), 0) - 1.0 AS hs300_ret_5d,
            close / NULLIF(LAG(close, 20) OVER (ORDER BY trade_date), 0) - 1.0 AS hs300_ret_20d
        FROM index_daily
        WHERE ts_code = '000300.SH'
          AND trade_date BETWEEN ? AND ?
    ),
    base AS (
        SELECT
            d.trade_date,
            d.ts_code,
            d.symbol,
            d.board,
            d.open,
            d.high,
            d.low,
            d.close,
            d.amount,
            d.volume,
            COALESCE(a.hfq_factor, 1.0) AS hfq_factor,
            d.open * COALESCE(a.hfq_factor, 1.0) AS hfq_open,
            d.high * COALESCE(a.hfq_factor, 1.0) AS hfq_high,
            d.low * COALESCE(a.hfq_factor, 1.0) AS hfq_low,
            d.close * COALESCE(a.hfq_factor, 1.0) AS hfq_close,
            CASE
                WHEN sc.post_float_10k > 0 THEN d.volume / (sc.post_float_10k * 10000.0) * 100.0
                ELSE NULL
            END AS turnover_rate,
            CASE
                WHEN sc.post_float_10k > 0 THEN d.close * sc.post_float_10k * 10000.0
                ELSE NULL
            END AS float_mv,
            CASE
                WHEN sc.post_total_10k > 0 THEN d.close * sc.post_total_10k * 10000.0
                ELSE NULL
            END AS total_mv,
            COALESCE(ss.is_st, FALSE) AS is_st_pit,
            fs.first_date
        FROM daily_bar d
        LEFT JOIN adj_factor a
            ON a.ts_code = d.ts_code AND a.trade_date = d.trade_date
        ASOF LEFT JOIN sc_clean sc
            ON d.ts_code = sc.ts_code AND d.trade_date >= sc.change_date
        {status_join}
        LEFT JOIN first_seen fs
            ON fs.ts_code = d.ts_code
        WHERE d.trade_date BETWEEN ? AND ?
    ),
    step1 AS (
        SELECT
            b.*,
            LAG(b.close, 1) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date) AS prev_close_raw,
            LAG(b.hfq_close, 1) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date) AS prev_hfq_close,
            LAG(b.hfq_factor, 1) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date) AS prev_hfq_factor,
            ROW_NUMBER() OVER (PARTITION BY b.ts_code ORDER BY b.trade_date) AS win_row_seq,
            b.hfq_close / NULLIF(LAG(b.hfq_close, 1) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date), 0) - 1.0 AS ret_1d,
            b.hfq_close / NULLIF(LAG(b.hfq_close, 3) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date), 0) - 1.0 AS ret_3d,
            b.hfq_close / NULLIF(LAG(b.hfq_close, 5) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date), 0) - 1.0 AS ret_5d,
            b.hfq_close / NULLIF(LAG(b.hfq_close, 10) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date), 0) - 1.0 AS ret_10d,
            b.hfq_close / NULLIF(LAG(b.hfq_close, 20) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date), 0) - 1.0 AS ret_20d,
            b.hfq_close / NULLIF(LAG(b.hfq_close, 60) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date), 0) - 1.0 AS ret_60d,
            b.hfq_close / NULLIF(LAG(b.hfq_close, 120) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date), 0) - 1.0 AS ret_120d,
            CASE WHEN COUNT(*) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 4 PRECEDING AND CURRENT ROW) = 5
                 THEN AVG(b.hfq_close) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 4 PRECEDING AND CURRENT ROW) END AS ma5,
            CASE WHEN COUNT(*) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 9 PRECEDING AND CURRENT ROW) = 10
                 THEN AVG(b.hfq_close) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 9 PRECEDING AND CURRENT ROW) END AS ma10,
            CASE WHEN COUNT(*) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW) = 20
                 THEN AVG(b.hfq_close) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW) END AS ma20,
            CASE WHEN COUNT(*) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 59 PRECEDING AND CURRENT ROW) = 60
                 THEN AVG(b.hfq_close) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 59 PRECEDING AND CURRENT ROW) END AS ma60,
            CASE WHEN COUNT(*) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 119 PRECEDING AND CURRENT ROW) = 120
                 THEN AVG(b.hfq_close) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 119 PRECEDING AND CURRENT ROW) END AS ma120,
            CASE WHEN COUNT(*) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 4 PRECEDING AND CURRENT ROW) = 5
                 THEN AVG(b.volume) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 4 PRECEDING AND CURRENT ROW) END AS vol_ma5,
            CASE WHEN COUNT(*) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 9 PRECEDING AND CURRENT ROW) = 10
                 THEN AVG(b.volume) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 9 PRECEDING AND CURRENT ROW) END AS vol_ma10,
            CASE WHEN COUNT(*) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW) = 20
                 THEN AVG(b.volume) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW) END AS vol_ma20,
            CASE WHEN COUNT(*) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 4 PRECEDING AND CURRENT ROW) = 5
                 THEN AVG(b.amount) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 4 PRECEDING AND CURRENT ROW) END AS amount_ma5,
            CASE WHEN COUNT(b.turnover_rate) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 4 PRECEDING AND CURRENT ROW) = 5
                 THEN SUM(b.turnover_rate) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 4 PRECEDING AND CURRENT ROW) END AS turnover_sum_5d,
            -- Rolling highs/lows INCLUDING current bar for pos_Nd and drawdown
            CASE WHEN COUNT(*) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW) = 20
                 THEN MAX(b.hfq_high) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW) END AS high_20d,
            CASE WHEN COUNT(*) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW) = 20
                 THEN MIN(b.hfq_low) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW) END AS low_20d,
            CASE WHEN COUNT(*) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 59 PRECEDING AND CURRENT ROW) = 60
                 THEN MAX(b.hfq_high) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 59 PRECEDING AND CURRENT ROW) END AS high_60d,
            CASE WHEN COUNT(*) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 59 PRECEDING AND CURRENT ROW) = 60
                 THEN MIN(b.hfq_low) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 59 PRECEDING AND CURRENT ROW) END AS low_60d,
            CASE WHEN COUNT(*) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 119 PRECEDING AND CURRENT ROW) = 120
                 THEN MAX(b.hfq_high) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 119 PRECEDING AND CURRENT ROW) END AS high_120d,
            CASE WHEN COUNT(*) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 119 PRECEDING AND CURRENT ROW) = 120
                 THEN MIN(b.hfq_low) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 119 PRECEDING AND CURRENT ROW) END AS low_120d,
            CASE WHEN COUNT(*) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 249 PRECEDING AND CURRENT ROW) = 250
                 THEN MAX(b.hfq_high) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 249 PRECEDING AND CURRENT ROW) END AS high_250d,
            CASE WHEN COUNT(*) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 249 PRECEDING AND CURRENT ROW) = 250
                 THEN MIN(b.hfq_low) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 249 PRECEDING AND CURRENT ROW) END AS low_250d,
            -- Strictly PRIOR highs (excluding current bar!) for breakout_Nd
            CASE WHEN COUNT(*) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING) = 20
                 THEN MAX(b.hfq_high) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING) END AS prev_high_20d,
            CASE WHEN COUNT(*) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 60 PRECEDING AND 1 PRECEDING) = 60
                 THEN MAX(b.hfq_high) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 60 PRECEDING AND 1 PRECEDING) END AS prev_high_60d,
            CASE WHEN COUNT(*) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 120 PRECEDING AND 1 PRECEDING) = 120
                 THEN MAX(b.hfq_high) OVER (PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 120 PRECEDING AND 1 PRECEDING) END AS prev_high_120d
        FROM base b
    ),
    step2 AS (
        SELECT
            s.*,
            -- Ex-rights adjusted reference previous close handles dividend/split days accurately!
            CASE
                WHEN s.prev_close_raw > 0 AND s.hfq_factor > 0 AND s.prev_hfq_factor > 0
                THEN s.prev_close_raw * (s.prev_hfq_factor / s.hfq_factor)
                ELSE s.prev_close_raw
            END AS xr_prev_close,
            CASE
                WHEN s.board = 'CHINEXT' AND s.trade_date >= 20200824 THEN 20.0
                WHEN s.is_st_pit THEN 5.0
                ELSE 10.0
            END AS eff_limit_pct,
            GREATEST(
                s.hfq_high - s.hfq_low,
                ABS(s.hfq_high - COALESCE(s.prev_hfq_close, s.hfq_open)),
                ABS(s.hfq_low - COALESCE(s.prev_hfq_close, s.hfq_open))
            ) AS true_range_hfq,
            CASE
                WHEN s.ma20 IS NOT NULL AND LAG(s.ma20, 5) OVER (PARTITION BY s.ts_code ORDER BY s.trade_date) > 0
                THEN s.ma20 / LAG(s.ma20, 5) OVER (PARTITION BY s.ts_code ORDER BY s.trade_date) - 1.0
                ELSE NULL
            END AS ma20_slope_5d
        FROM step1 s
    ),
    step3 AS (
        SELECT
            s.*,
            CASE
                WHEN s.xr_prev_close > 0
                 AND (s.trade_date > s.first_date + 7 OR s.win_row_seq > 5)
                 AND s.close >= ROUND(s.xr_prev_close * (1.0 + s.eff_limit_pct / 100.0), 2) - 0.005
                THEN TRUE ELSE FALSE
            END AS is_limit_up,
            CASE
                WHEN s.xr_prev_close > 0
                 AND (s.trade_date > s.first_date + 7 OR s.win_row_seq > 5)
                 AND s.close <= ROUND(s.xr_prev_close * (1.0 - s.eff_limit_pct / 100.0), 2) + 0.005
                THEN TRUE ELSE FALSE
            END AS is_limit_down,
            CASE WHEN COUNT(s.prev_hfq_close) OVER (PARTITION BY s.ts_code ORDER BY s.trade_date ROWS BETWEEN 13 PRECEDING AND CURRENT ROW) = 14
                 THEN AVG(s.true_range_hfq) OVER (PARTITION BY s.ts_code ORDER BY s.trade_date ROWS BETWEEN 13 PRECEDING AND CURRENT ROW) END AS atr_14,
            CASE WHEN COUNT(s.ret_1d) OVER (PARTITION BY s.ts_code ORDER BY s.trade_date ROWS BETWEEN 9 PRECEDING AND CURRENT ROW) = 10
                 THEN STDDEV_SAMP(s.ret_1d) OVER (PARTITION BY s.ts_code ORDER BY s.trade_date ROWS BETWEEN 9 PRECEDING AND CURRENT ROW) END AS volatility_10d,
            CASE WHEN COUNT(s.ret_1d) OVER (PARTITION BY s.ts_code ORDER BY s.trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW) = 20
                 THEN STDDEV_SAMP(s.ret_1d) OVER (PARTITION BY s.ts_code ORDER BY s.trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW) END AS volatility_20d
        FROM step2 s
    ),
    step4 AS (
        SELECT
            s.*,
            SUM(CASE WHEN NOT s.is_limit_up THEN 1 ELSE 0 END) OVER (
                PARTITION BY s.ts_code ORDER BY s.trade_date ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
            ) AS non_lu_grp,
            CASE WHEN COUNT(*) OVER (PARTITION BY s.ts_code ORDER BY s.trade_date ROWS BETWEEN 4 PRECEDING AND CURRENT ROW) = 5
                 THEN SUM(CASE WHEN s.is_limit_up THEN 1 ELSE 0 END) OVER (PARTITION BY s.ts_code ORDER BY s.trade_date ROWS BETWEEN 4 PRECEDING AND CURRENT ROW) END AS limit_up_cnt_5d,
            CASE WHEN COUNT(*) OVER (PARTITION BY s.ts_code ORDER BY s.trade_date ROWS BETWEEN 9 PRECEDING AND CURRENT ROW) = 10
                 THEN SUM(CASE WHEN s.is_limit_up THEN 1 ELSE 0 END) OVER (PARTITION BY s.ts_code ORDER BY s.trade_date ROWS BETWEEN 9 PRECEDING AND CURRENT ROW) END AS limit_up_cnt_10d,
            CASE WHEN COUNT(*) OVER (PARTITION BY s.ts_code ORDER BY s.trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW) = 20
                 THEN SUM(CASE WHEN s.is_limit_up THEN 1 ELSE 0 END) OVER (PARTITION BY s.ts_code ORDER BY s.trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW) END AS limit_up_cnt_20d
        FROM step3 s
    ),
    step5 AS (
        SELECT
            s.*,
            CASE
                WHEN s.is_limit_up THEN CAST(
                    SUM(CASE WHEN s.is_limit_up THEN 1 ELSE 0 END) OVER (
                        PARTITION BY s.ts_code, s.non_lu_grp ORDER BY s.trade_date ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
                    ) AS INTEGER
                )
                ELSE 0
            END AS streak_limit_up
        FROM step4 s
    ),
    step6 AS (
        SELECT
            s.*,
            LAG(s.streak_limit_up, 1) OVER (PARTITION BY s.ts_code ORDER BY s.trade_date) AS prev_streak_limit_up
        FROM step5 s
    ),
    target_rows AS (
        SELECT
            s.trade_date,
            s.ts_code,
            s.symbol,
            s.board,
            s.close,
            s.hfq_close,
            s.amount,
            s.volume,
            s.ret_1d,
            s.ret_3d,
            s.ret_5d,
            s.ret_10d,
            s.ret_20d,
            s.ret_60d,
            s.ret_120d,
            s.ma5,
            s.ma10,
            s.ma20,
            s.ma60,
            s.ma120,
            CASE WHEN s.ma5 IS NOT NULL THEN s.hfq_close > s.ma5 END AS above_ma5,
            CASE WHEN s.ma20 IS NOT NULL THEN s.hfq_close > s.ma20 END AS above_ma20,
            CASE WHEN s.ma60 IS NOT NULL THEN s.hfq_close > s.ma60 END AS above_ma60,
            s.ma20_slope_5d,
            CASE WHEN s.ret_5d IS NOT NULL AND h.hs300_ret_5d IS NOT NULL THEN s.ret_5d - h.hs300_ret_5d END AS rs_vs_hs300_5d,
            CASE WHEN s.ret_20d IS NOT NULL AND h.hs300_ret_20d IS NOT NULL THEN s.ret_20d - h.hs300_ret_20d END AS rs_vs_hs300_20d,
            CASE WHEN s.ret_20d IS NOT NULL THEN
                PERCENT_RANK() OVER (PARTITION BY s.trade_date, (s.ret_20d IS NOT NULL) ORDER BY s.ret_20d)
            END AS ret_20d_pct_rank,
            s.vol_ma5,
            s.vol_ma10,
            s.vol_ma20,
            CASE WHEN s.vol_ma5 > 0 THEN s.volume / s.vol_ma5 END AS vol_ratio_5d,
            s.amount_ma5,
            CAST(RANK() OVER (PARTITION BY s.trade_date ORDER BY s.amount DESC) AS INTEGER) AS amount_rank_daily,
            s.turnover_rate,
            s.turnover_sum_5d,
            s.float_mv,
            s.total_mv,
            s.atr_14,
            s.volatility_10d,
            s.volatility_20d,
            CASE WHEN s.high_20d IS NOT NULL AND s.high_20d > s.low_20d THEN (s.hfq_close - s.low_20d) / (s.high_20d - s.low_20d) END AS pos_20d,
            CASE WHEN s.high_60d IS NOT NULL AND s.high_60d > s.low_60d THEN (s.hfq_close - s.low_60d) / (s.high_60d - s.low_60d) END AS pos_60d,
            CASE WHEN s.high_120d IS NOT NULL AND s.high_120d > s.low_120d THEN (s.hfq_close - s.low_120d) / (s.high_120d - s.low_120d) END AS pos_120d,
            CASE WHEN s.high_250d IS NOT NULL AND s.high_250d > s.low_250d THEN (s.hfq_close - s.low_250d) / (s.high_250d - s.low_250d) END AS pos_250d,
            CASE WHEN s.prev_high_20d IS NOT NULL THEN s.hfq_close > s.prev_high_20d END AS breakout_20d,
            CASE WHEN s.prev_high_60d IS NOT NULL THEN s.hfq_close > s.prev_high_60d END AS breakout_60d,
            CASE WHEN s.prev_high_120d IS NOT NULL THEN s.hfq_close > s.prev_high_120d END AS breakout_120d,
            CASE WHEN s.high_20d > 0 THEN s.hfq_close / s.high_20d - 1.0 END AS drawdown_from_20d_high,
            CASE WHEN s.high_60d > 0 THEN s.hfq_close / s.high_60d - 1.0 END AS drawdown_from_60d_high,
            s.is_limit_up,
            s.is_limit_down,
            CAST(s.limit_up_cnt_5d AS INTEGER) AS limit_up_cnt_5d,
            CAST(s.limit_up_cnt_10d AS INTEGER) AS limit_up_cnt_10d,
            CAST(s.limit_up_cnt_20d AS INTEGER) AS limit_up_cnt_20d,
            s.streak_limit_up,
            s.prev_streak_limit_up,
            CASE WHEN s.high > s.low THEN (s.close - s.open) / (s.high - s.low) END AS body_ratio,
            CASE WHEN s.high > s.low THEN (s.high - GREATEST(s.open, s.close)) / (s.high - s.low) END AS upper_shadow_ratio,
            CASE WHEN s.high > s.low THEN (LEAST(s.open, s.close) - s.low) / (s.high - s.low) END AS lower_shadow_ratio,
            CASE WHEN s.prev_hfq_close > 0 THEN s.hfq_open / s.prev_hfq_close - 1.0 END AS gap_pct,
            {CALC_VERSION} AS calc_version
        FROM step6 s
        LEFT JOIN hs300 h ON h.trade_date = s.trade_date
        WHERE s.trade_date BETWEEN ? AND ?
    )
    INSERT INTO stock_factors_daily
    SELECT * FROM target_rows
    ORDER BY trade_date, ts_code
    """

    con.execute("DELETE FROM stock_factors_daily WHERE trade_date BETWEEN ? AND ?", [from_date, to_date])
    con.execute(sql, [window_start, to_date, window_start, to_date, from_date, to_date])
    return int(
        con.execute(
            "SELECT COUNT(*) FROM stock_factors_daily WHERE trade_date BETWEEN ? AND ?",
            [from_date, to_date],
        ).fetchone()[0]
    )


def _compute_board_factors(
    con: duckdb.DuckDBPyConnection,
    window_start: int,
    from_date: int,
    to_date: int,
) -> int:
    """Compute board_factors_daily for active non-stat/non-retired boards."""
    sql = f"""
    WITH hs300 AS (
        SELECT
            trade_date,
            close / NULLIF(LAG(close, 5) OVER (ORDER BY trade_date), 0) - 1.0 AS hs300_ret_5d,
            close / NULLIF(LAG(close, 20) OVER (ORDER BY trade_date), 0) - 1.0 AS hs300_ret_20d
        FROM index_daily
        WHERE ts_code = '000300.SH'
          AND trade_date BETWEEN ? AND ?
    ),
    base AS (
        SELECT
            d.trade_date,
            d.ts_code AS board_id,
            b.name AS board_name,
            b.board_type,
            d.close,
            d.amount,
            d.close / NULLIF(LAG(d.close, 1) OVER (PARTITION BY d.ts_code ORDER BY d.trade_date), 0) - 1.0 AS ret_1d,
            d.close / NULLIF(LAG(d.close, 3) OVER (PARTITION BY d.ts_code ORDER BY d.trade_date), 0) - 1.0 AS ret_3d,
            d.close / NULLIF(LAG(d.close, 5) OVER (PARTITION BY d.ts_code ORDER BY d.trade_date), 0) - 1.0 AS ret_5d,
            d.close / NULLIF(LAG(d.close, 10) OVER (PARTITION BY d.ts_code ORDER BY d.trade_date), 0) - 1.0 AS ret_10d,
            d.close / NULLIF(LAG(d.close, 20) OVER (PARTITION BY d.ts_code ORDER BY d.trade_date), 0) - 1.0 AS ret_20d,
            CASE WHEN COUNT(*) OVER (PARTITION BY d.ts_code ORDER BY d.trade_date ROWS BETWEEN 4 PRECEDING AND CURRENT ROW) = 5
                 THEN AVG(d.amount) OVER (PARTITION BY d.ts_code ORDER BY d.trade_date ROWS BETWEEN 4 PRECEDING AND CURRENT ROW) END AS amount_ma5
        FROM board_daily d
        JOIN board_basic b ON b.board_id = d.ts_code
        WHERE b.board_type IN ('industry', 'sub_industry', 'concept', 'style', 'region')
          AND d.trade_date BETWEEN ? AND ?
    ),
    ranked AS (
        SELECT
            b.*,
            CASE WHEN b.amount_ma5 > 0 THEN b.amount / b.amount_ma5 END AS amount_ratio_5d,
            CASE WHEN b.ret_5d IS NOT NULL AND h.hs300_ret_5d IS NOT NULL THEN b.ret_5d - h.hs300_ret_5d END AS rs_vs_hs300_5d,
            CASE WHEN b.ret_20d IS NOT NULL AND h.hs300_ret_20d IS NOT NULL THEN b.ret_20d - h.hs300_ret_20d END AS rs_vs_hs300_20d,
            CASE WHEN b.ret_5d IS NOT NULL THEN
                CAST(RANK() OVER (PARTITION BY b.trade_date, b.board_type, (b.ret_5d IS NOT NULL) ORDER BY b.ret_5d DESC) AS INTEGER)
            END AS strength_rank_5d,
            CASE WHEN b.ret_20d IS NOT NULL THEN
                CAST(RANK() OVER (PARTITION BY b.trade_date, b.board_type, (b.ret_20d IS NOT NULL) ORDER BY b.ret_20d DESC) AS INTEGER)
            END AS strength_rank_20d,
            CASE WHEN b.ret_5d IS NOT NULL THEN
                PERCENT_RANK() OVER (PARTITION BY b.trade_date, b.board_type, (b.ret_5d IS NOT NULL) ORDER BY b.ret_5d)
            END AS pct_rank_5d,
            CASE WHEN b.ret_20d IS NOT NULL THEN
                PERCENT_RANK() OVER (PARTITION BY b.trade_date, b.board_type, (b.ret_20d IS NOT NULL) ORDER BY b.ret_20d)
            END AS pct_rank_20d
        FROM base b
        LEFT JOIN hs300 h ON h.trade_date = b.trade_date
    ),
    with_delta AS (
        SELECT
            r.*,
            LAG(r.strength_rank_5d, 5) OVER (PARTITION BY r.board_id ORDER BY r.trade_date) - r.strength_rank_5d AS rank_change_5d
        FROM ranked r
    )
    INSERT INTO board_factors_daily
    SELECT
        trade_date, board_id, board_name, board_type, close, amount,
        ret_1d, ret_3d, ret_5d, ret_10d, ret_20d, amount_ma5, amount_ratio_5d,
        rs_vs_hs300_5d, rs_vs_hs300_20d, strength_rank_5d, strength_rank_20d,
        CAST(rank_change_5d AS INTEGER) AS rank_change_5d,
        pct_rank_5d, pct_rank_20d, {CALC_VERSION} AS calc_version
    FROM with_delta
    WHERE trade_date BETWEEN ? AND ?
    ORDER BY trade_date, board_type, board_id
    """
    con.execute("DELETE FROM board_factors_daily WHERE trade_date BETWEEN ? AND ?", [from_date, to_date])
    con.execute(sql, [window_start, to_date, window_start, to_date, from_date, to_date])
    return int(
        con.execute(
            "SELECT COUNT(*) FROM board_factors_daily WHERE trade_date BETWEEN ? AND ?",
            [from_date, to_date],
        ).fetchone()[0]
    )


def _compute_board_breadth(
    con: duckdb.DuckDBPyConnection,
    from_date: int,
    to_date: int,
) -> int:
    """Compute board_breadth_daily ONLY for dates with real point-in-time board_member_snapshot."""
    sql = f"""
    WITH members_dedup AS (
        SELECT DISTINCT snapshot_date AS trade_date, board_id, ts_code
        FROM board_member_snapshot
        WHERE snapshot_date BETWEEN ? AND ?
    ),
    joined AS (
        SELECT
            m.trade_date,
            m.board_id,
            b.name AS board_name,
            b.board_type,
            m.ts_code,
            sf.ret_1d,
            sf.amount,
            sf.is_limit_up,
            sf.breakout_20d,
            sf.streak_limit_up,
            ROW_NUMBER() OVER (PARTITION BY m.trade_date, m.board_id ORDER BY sf.amount DESC NULLS LAST) AS amt_rn,
            ROW_NUMBER() OVER (PARTITION BY m.trade_date, m.board_id ORDER BY sf.ret_1d DESC NULLS LAST, sf.amount DESC NULLS LAST) AS ret_rn
        FROM members_dedup m
        JOIN board_basic b ON b.board_id = m.board_id
        LEFT JOIN stock_factors_daily sf
            ON sf.trade_date = m.trade_date AND sf.ts_code = m.ts_code
        WHERE b.board_type IN ('industry', 'sub_industry', 'concept', 'style', 'region')
    )
    INSERT INTO board_breadth_daily
    SELECT
        trade_date,
        board_id,
        MAX(board_name) AS board_name,
        MAX(board_type) AS board_type,
        CAST(COUNT(*) AS INTEGER) AS member_count,
        CAST(COUNT(amount) AS INTEGER) AS active_member_count,
        CAST(SUM(CASE WHEN ret_1d > 0 THEN 1 ELSE 0 END) AS INTEGER) AS up_count,
        CAST(SUM(CASE WHEN ret_1d < 0 THEN 1 ELSE 0 END) AS INTEGER) AS down_count,
        CASE WHEN COUNT(ret_1d) > 0 THEN SUM(CASE WHEN ret_1d > 0 THEN 1.0 ELSE 0.0 END) / COUNT(ret_1d) END AS up_ratio,
        CAST(SUM(CASE WHEN is_limit_up THEN 1 ELSE 0 END) AS INTEGER) AS limit_up_count,
        CASE WHEN COUNT(amount) > 0 THEN SUM(CASE WHEN is_limit_up THEN 1.0 ELSE 0.0 END) / COUNT(amount) END AS limit_up_ratio,
        MEDIAN(ret_1d) AS median_ret_1d,
        AVG(ret_1d) AS mean_ret_1d,
        CASE WHEN COUNT(breakout_20d) > 0 THEN SUM(CASE WHEN breakout_20d THEN 1.0 ELSE 0.0 END) / COUNT(breakout_20d) END AS breakout_20d_ratio,
        SUM(COALESCE(amount, 0.0)) AS total_member_amount,
        CASE WHEN SUM(COALESCE(amount, 0.0)) > 0
             THEN SUM(CASE WHEN amt_rn <= 3 THEN COALESCE(amount, 0.0) ELSE 0.0 END) / SUM(COALESCE(amount, 0.0)) END AS top3_amount_concentration,
        CAST(COALESCE(MAX(streak_limit_up), 0) AS INTEGER) AS max_streak_limit_up,
        MAX(CASE WHEN ret_rn = 1 AND ret_1d IS NOT NULL THEN ts_code END) AS leader_ts_code,
        MAX(CASE WHEN ret_rn = 1 THEN ret_1d END) AS leader_ret_1d,
        {CALC_VERSION} AS calc_version
    FROM joined
    GROUP BY trade_date, board_id
    HAVING COUNT(amount) > 0
    ORDER BY trade_date, board_type, board_id
    """
    con.execute("DELETE FROM board_breadth_daily WHERE trade_date BETWEEN ? AND ?", [from_date, to_date])
    con.execute(sql, [from_date, to_date])
    return int(
        con.execute(
            "SELECT COUNT(*) FROM board_breadth_daily WHERE trade_date BETWEEN ? AND ?",
            [from_date, to_date],
        ).fetchone()[0]
    )


def _compute_limit_ladder(
    con: duckdb.DuckDBPyConnection,
    from_date: int,
    to_date: int,
) -> int:
    """Compute limit_ladder_daily combining deterministic limit-up rules with official limit_pool snapshots."""
    first_snap_row = con.execute("SELECT MIN(snapshot_date) FROM stock_status_snapshot").fetchone()
    first_status_snap = int(first_snap_row[0]) if first_snap_row and first_snap_row[0] is not None else 99991231

    sql = f"""
    WITH lu_factors AS (
        SELECT * FROM stock_factors_daily
        WHERE trade_date BETWEEN ? AND ? AND is_limit_up = TRUE
    ),
    lp_range AS (
        SELECT * FROM limit_pool
        WHERE trade_date BETWEEN ? AND ?
    ),
    combined AS (
        SELECT
            COALESCE(f.trade_date, l.trade_date) AS trade_date,
            COALESCE(f.ts_code, l.ts_code) AS ts_code,
            COALESCE(f.symbol, l.symbol) AS symbol,
            COALESCE(l.name, sb.name) AS name,
            COALESCE(f.board, sb.board) AS board,
            COALESCE(f.close, l.close) AS close,
            COALESCE(f.ret_1d * 100.0, l.change_pct) AS pct_chg,
            COALESCE(f.amount, l.amount) AS amount,
            COALESCE(f.turnover_rate, l.turnover_rate) AS turnover_rate,
            f.float_mv,
            COALESCE(ss.is_st, sb.is_st) AS is_st_observed,
            COALESCE(f.is_limit_up, FALSE) AS is_limit_up_price,
            CAST(COALESCE(l.streak_count, f.streak_limit_up, 1) AS INTEGER) AS streak_count,
            f.prev_streak_limit_up AS prev_streak_count,
            CASE WHEN COALESCE(l.streak_count, f.streak_limit_up, 1) >= 2 THEN TRUE ELSE FALSE END AS promoted,
            CASE WHEN l.ts_code IS NOT NULL THEN TRUE ELSE FALSE END AS in_limit_pool,
            l.first_limit_time,
            l.last_limit_time,
            l.break_count,
            l.seal_amount,
            l.limit_up_stats,
            CASE WHEN COALESCE(f.trade_date, l.trade_date) < ? THEN TRUE ELSE FALSE END AS is_historical_st_approx,
            {CALC_VERSION} AS calc_version
        FROM lu_factors f
        FULL OUTER JOIN lp_range l
            ON l.trade_date = f.trade_date AND l.ts_code = f.ts_code
        LEFT JOIN stock_basic sb
            ON sb.ts_code = COALESCE(f.ts_code, l.ts_code)
        LEFT JOIN stock_status_snapshot ss
            ON ss.ts_code = COALESCE(f.ts_code, l.ts_code)
           AND ss.snapshot_date = COALESCE(f.trade_date, l.trade_date)
    )
    INSERT INTO limit_ladder_daily
    SELECT * FROM combined
    ORDER BY trade_date, streak_count DESC, amount DESC NULLS LAST
    """
    con.execute("DELETE FROM limit_ladder_daily WHERE trade_date BETWEEN ? AND ?", [from_date, to_date])
    con.execute(sql, [from_date, to_date, from_date, to_date, first_status_snap])
    return int(
        con.execute(
            "SELECT COUNT(*) FROM limit_ladder_daily WHERE trade_date BETWEEN ? AND ?",
            [from_date, to_date],
        ).fetchone()[0]
    )


def _compute_market_metrics(
    con: duckdb.DuckDBPyConnection,
    from_date: int,
    to_date: int,
) -> int:
    """Compute market_metrics_daily from stock_factors_daily & limit_pool (causal 25-day window for amount MAs)."""
    window_start = _resolve_lookback_start_date(con, from_date, lookback_days=25)
    sql = f"""
    WITH sf_win AS (
        SELECT
            s.*,
            LAG(s.ret_1d, 1) OVER (PARTITION BY s.ts_code ORDER BY s.trade_date) AS prev_ret_1d,
            LAG(s.is_limit_up, 1) OVER (PARTITION BY s.ts_code ORDER BY s.trade_date) AS prev_is_limit_up,
            NTILE(5) OVER (PARTITION BY s.trade_date ORDER BY s.float_mv NULLS FIRST) AS mv_quintile,
            COUNT(*) OVER (PARTITION BY s.trade_date) AS day_total_n
        FROM stock_factors_daily s
        WHERE s.trade_date BETWEEN ? AND ?
    ),
    lp_cnt AS (
        SELECT trade_date, CAST(COUNT(*) AS INTEGER) AS limit_pool_count
        FROM limit_pool
        WHERE trade_date BETWEEN ? AND ?
        GROUP BY trade_date
    ),
    daily_agg AS (
        SELECT
            s.trade_date,
            CAST(COUNT(*) AS INTEGER) AS active_stocks,
            CAST(SUM(CASE WHEN s.ret_1d > 0 THEN 1 ELSE 0 END) AS INTEGER) AS up_count,
            CAST(SUM(CASE WHEN s.ret_1d < 0 THEN 1 ELSE 0 END) AS INTEGER) AS down_count,
            CAST(SUM(CASE WHEN s.ret_1d = 0 THEN 1 ELSE 0 END) AS INTEGER) AS flat_count,
            CASE WHEN COUNT(s.ret_1d) > 0 THEN SUM(CASE WHEN s.ret_1d > 0 THEN 1.0 ELSE 0.0 END) / COUNT(s.ret_1d) END AS up_ratio,
            AVG(s.ret_1d) AS mean_ret_1d,
            MEDIAN(s.ret_1d) AS median_ret_1d,
            QUANTILE_CONT(s.ret_1d, 0.10) AS p10_ret_1d,
            QUANTILE_CONT(s.ret_1d, 0.90) AS p90_ret_1d,
            SUM(s.amount) AS total_amount,
            CASE WHEN SUM(s.amount) > 0
                 THEN SUM(CASE WHEN s.amount_rank_daily <= GREATEST(1, CAST(CEIL(s.day_total_n * 0.10) AS INTEGER)) THEN s.amount ELSE 0.0 END) / SUM(s.amount) END AS top10pct_amount_share,
            CASE WHEN SUM(s.amount) > 0
                 THEN SUM(CASE WHEN s.amount_rank_daily <= 50 THEN s.amount ELSE 0.0 END) / SUM(s.amount) END AS top50_amount_share,
            CAST(SUM(CASE WHEN s.is_limit_up THEN 1 ELSE 0 END) AS INTEGER) AS limit_up_count,
            CAST(SUM(CASE WHEN s.is_limit_down THEN 1 ELSE 0 END) AS INTEGER) AS limit_down_count,
            CAST(SUM(CASE WHEN s.ret_1d >= 0.05 THEN 1 ELSE 0 END) AS INTEGER) AS big_up_count,
            CAST(SUM(CASE WHEN s.ret_1d <= -0.05 THEN 1 ELSE 0 END) AS INTEGER) AS big_down_count,
            CAST(SUM(CASE WHEN s.streak_limit_up = 1 THEN 1 ELSE 0 END) AS INTEGER) AS first_board_count,
            CAST(SUM(CASE WHEN s.streak_limit_up = 2 THEN 1 ELSE 0 END) AS INTEGER) AS second_board_count,
            CAST(SUM(CASE WHEN s.streak_limit_up >= 3 THEN 1 ELSE 0 END) AS INTEGER) AS third_plus_board_count,
            CAST(COALESCE(MAX(s.streak_limit_up), 0) AS INTEGER) AS max_streak,
            CASE WHEN SUM(CASE WHEN s.prev_streak_limit_up = 1 THEN 1 ELSE 0 END) > 0
                 THEN SUM(CASE WHEN s.prev_streak_limit_up = 1 AND s.is_limit_up THEN 1.0 ELSE 0.0 END)
                      / SUM(CASE WHEN s.prev_streak_limit_up = 1 THEN 1 ELSE 0 END) END AS first_to_second_rate,
            CASE WHEN SUM(CASE WHEN s.prev_streak_limit_up = 2 THEN 1 ELSE 0 END) > 0
                 THEN SUM(CASE WHEN s.prev_streak_limit_up = 2 AND s.is_limit_up THEN 1.0 ELSE 0.0 END)
                      / SUM(CASE WHEN s.prev_streak_limit_up = 2 THEN 1 ELSE 0 END) END AS second_to_third_rate,
            CASE WHEN SUM(CASE WHEN s.prev_streak_limit_up >= 3 THEN 1 ELSE 0 END) > 0
                 THEN SUM(CASE WHEN s.prev_streak_limit_up >= 3 AND s.is_limit_up THEN 1.0 ELSE 0.0 END)
                      / SUM(CASE WHEN s.prev_streak_limit_up >= 3 THEN 1 ELSE 0 END) END AS high_board_promote_rate,
            AVG(CASE WHEN s.prev_is_limit_up THEN s.ret_1d END) AS prev_limit_up_next_ret,
            AVG(CASE WHEN s.prev_ret_1d >= 0.05 THEN s.ret_1d END) AS prev_strong_next_ret,
            CASE WHEN COUNT(s.above_ma5) > 0 THEN SUM(CASE WHEN s.above_ma5 THEN 1.0 ELSE 0.0 END) / COUNT(s.above_ma5) END AS above_ma5_ratio,
            CASE WHEN COUNT(s.above_ma20) > 0 THEN SUM(CASE WHEN s.above_ma20 THEN 1.0 ELSE 0.0 END) / COUNT(s.above_ma20) END AS above_ma20_ratio,
            CASE WHEN COUNT(s.above_ma60) > 0 THEN SUM(CASE WHEN s.above_ma60 THEN 1.0 ELSE 0.0 END) / COUNT(s.above_ma60) END AS above_ma60_ratio,
            MEDIAN(CASE WHEN s.board = 'SH_MAIN' THEN s.ret_1d END) AS sh_main_median_ret,
            MEDIAN(CASE WHEN s.board = 'SZ_MAIN' THEN s.ret_1d END) AS sz_main_median_ret,
            MEDIAN(CASE WHEN s.board = 'CHINEXT' THEN s.ret_1d END) AS chinext_median_ret,
            MEDIAN(CASE WHEN s.mv_quintile = 5 AND s.float_mv IS NOT NULL THEN s.ret_1d END) AS large_cap_median_ret,
            MEDIAN(CASE WHEN s.mv_quintile = 1 AND s.float_mv IS NOT NULL THEN s.ret_1d END) AS small_cap_median_ret
        FROM sf_win s
        GROUP BY s.trade_date
    ),
    with_ma AS (
        SELECT
            d.*,
            CASE WHEN COUNT(*) OVER (ORDER BY d.trade_date ROWS BETWEEN 4 PRECEDING AND CURRENT ROW) = 5
                 THEN AVG(d.total_amount) OVER (ORDER BY d.trade_date ROWS BETWEEN 4 PRECEDING AND CURRENT ROW) END AS amount_ma5,
            CASE WHEN COUNT(*) OVER (ORDER BY d.trade_date ROWS BETWEEN 9 PRECEDING AND CURRENT ROW) = 10
                 THEN AVG(d.total_amount) OVER (ORDER BY d.trade_date ROWS BETWEEN 9 PRECEDING AND CURRENT ROW) END AS amount_ma10,
            CASE WHEN COUNT(*) OVER (ORDER BY d.trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW) = 20
                 THEN AVG(d.total_amount) OVER (ORDER BY d.trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW) END AS amount_ma20
        FROM daily_agg d
    )
    INSERT INTO market_metrics_daily
    SELECT
        m.trade_date, m.active_stocks, m.up_count, m.down_count, m.flat_count, m.up_ratio,
        m.mean_ret_1d, m.median_ret_1d, m.p10_ret_1d, m.p90_ret_1d,
        m.total_amount, m.amount_ma5, m.amount_ma10, m.amount_ma20,
        m.top10pct_amount_share, m.top50_amount_share,
        m.limit_up_count, m.limit_down_count, m.big_up_count, m.big_down_count,
        m.first_board_count, m.second_board_count, m.third_plus_board_count, m.max_streak,
        lp.limit_pool_count,
        m.first_to_second_rate, m.second_to_third_rate, m.high_board_promote_rate,
        m.prev_limit_up_next_ret, m.prev_strong_next_ret,
        m.above_ma5_ratio, m.above_ma20_ratio, m.above_ma60_ratio,
        m.sh_main_median_ret, m.sz_main_median_ret, m.chinext_median_ret,
        m.large_cap_median_ret, m.small_cap_median_ret,
        {CALC_VERSION} AS calc_version
    FROM with_ma m
    LEFT JOIN lp_cnt lp ON lp.trade_date = m.trade_date
    WHERE m.trade_date BETWEEN ? AND ?
    ORDER BY m.trade_date
    """
    con.execute("DELETE FROM market_metrics_daily WHERE trade_date BETWEEN ? AND ?", [from_date, to_date])
    con.execute(sql, [window_start, to_date, from_date, to_date, from_date, to_date])
    return int(
        con.execute(
            "SELECT COUNT(*) FROM market_metrics_daily WHERE trade_date BETWEEN ? AND ?",
            [from_date, to_date],
        ).fetchone()[0]
    )


def _refresh_l2_table_metadata(con: duckdb.DuckDBPyConnection, updated_at: str) -> None:
    has_tm = (
        con.execute(
            "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='main' AND table_name='table_metadata'"
        ).fetchone()[0]
        > 0
    )
    if not has_tm:
        return
    l2_specs = [
        (
            "stock_factors_daily",
            "L2",
            "(trade_date, ts_code)",
            "duckdb_l2_engine_v1",
            "returns/volatility=ratio, prices/ma/atr=hfq_CNY, turnover=%, mv=CNY; NULL on insufficient history",
            "full_history_from_start_date",
            "SELECT MIN(trade_date), MAX(trade_date), COUNT(*) FROM stock_factors_daily",
        ),
        (
            "board_factors_daily",
            "L2",
            "(trade_date, board_id)",
            "duckdb_l2_engine_v1",
            "returns=ratio, rank_change_5d>0 means accelerating; excludes stat & retired boards",
            "full_history_from_start_date",
            "SELECT MIN(trade_date), MAX(trade_date), COUNT(*) FROM board_factors_daily",
        ),
        (
            "board_breadth_daily",
            "L2",
            "(trade_date, board_id)",
            "duckdb_l2_engine_v1",
            "ratios=0..1, amount=CNY; strictly computed only on dates with real board_member_snapshot",
            "snapshot_from_start_date",
            "SELECT MIN(trade_date), MAX(trade_date), COUNT(*) FROM board_breadth_daily",
        ),
        (
            "market_metrics_daily",
            "L2",
            "(trade_date)",
            "duckdb_l2_engine_v1",
            "ratios=0..1, returns=ratio, total_amount=CNY; zero-denominator rates remain NULL",
            "full_history_from_start_date",
            "SELECT MIN(trade_date), MAX(trade_date), COUNT(*) FROM market_metrics_daily",
        ),
        (
            "limit_ladder_daily",
            "L2",
            "(trade_date, ts_code)",
            "duckdb_l2_engine_v1",
            "pct_chg/turnover=%, amount/seal_amount/float_mv=CNY; is_historical_st_approx flags pre-snapshot dates",
            "full_history_with_pit_limit_pool",
            "SELECT MIN(trade_date), MAX(trade_date), COUNT(*) FROM limit_ladder_daily",
        ),
        (
            "factor_metadata",
            "L2",
            "(factor_id, version)",
            "factor_dictionary_py",
            "Authoritative L2 factor definitions, formulas, lookback windows, and PIT contracts",
            "versioned_catalog",
            "SELECT NULL, NULL, COUNT(*) FROM factor_metadata",
        ),
    ]
    for tname, layer, pk, src, units, policy, sql in l2_specs:
        cmin, cmax, cnt = con.execute(sql).fetchone()
        con.execute("DELETE FROM table_metadata WHERE table_name = ?", [tname])
        con.execute(
            """
            INSERT INTO table_metadata (
                table_name, layer, primary_key, source, unit_notes, history_policy,
                coverage_start_date, coverage_end_date, row_count, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [tname, layer, pk, src, units, policy, cmin, cmax, int(cnt), updated_at],
        )


def _split_date_chunks(from_date: int, to_date: int) -> list[tuple[int, int]]:
    """Split multi-year ranges into annual chunks so DuckDB memory stays bounded and fast."""
    start_year = from_date // 10000
    end_year = to_date // 10000
    if end_year <= start_year:
        return [(from_date, to_date)]
    chunks: list[tuple[int, int]] = []
    for yr in range(start_year, end_year + 1):
        c_from = from_date if yr == start_year else yr * 10000 + 101
        c_to = to_date if yr == end_year else yr * 10000 + 1231
        if c_from <= c_to:
            chunks.append((c_from, c_to))
    return chunks


def compute_l2_factors(
    db_path: Path,
    mode: str = "incremental",
    from_date: int | None = None,
    to_date: int | None = None,
    full_start_date: int = DEFAULT_FULL_START_DATE,
) -> dict:
    """Build or incrementally update all 6 L2 tables atomically in market.duckdb."""
    total_t0 = time.perf_counter()
    db_path = Path(db_path).resolve()
    updated_at = datetime.now(timezone.utc).isoformat()

    con = duckdb.connect(str(db_path))
    try:
        _ensure_l2_tables(con)

        latest_db_date = con.execute("SELECT MAX(trade_date) FROM daily_bar").fetchone()[0]
        if latest_db_date is None:
            raise RuntimeError("daily_bar is empty; cannot compute L2 factors.")
        latest_db_date = int(latest_db_date)

        eff_to = int(to_date) if to_date is not None else latest_db_date
        if from_date is not None:
            eff_from = int(from_date)
            eff_mode = "range"
        elif mode == "full":
            eff_from = int(full_start_date)
            eff_mode = "full"
        else:
            existing_max = con.execute("SELECT MAX(trade_date) FROM stock_factors_daily").fetchone()[0]
            if existing_max is None:
                eff_from = int(full_start_date)
                eff_mode = "full_initial"
            else:
                # Recompute latest existing day + any new days (ensures same-day corrections/snapshots refresh cleanly)
                eff_from = int(existing_max)
                eff_mode = "incremental"

        if eff_from > eff_to:
            eff_from = eff_to

        chunks = _split_date_chunks(eff_from, eff_to)
        first_window_start = _resolve_lookback_start_date(con, eff_from, lookback_days=LOOKBACK_TRADING_DAYS)

        timings_ms: dict[str, int] = {
            "factor_metadata": 0,
            "stock_factors_daily": 0,
            "board_factors_daily": 0,
            "board_breadth_daily": 0,
            "limit_ladder_daily": 0,
            "market_metrics_daily": 0,
        }
        rows_written: dict[str, int] = {
            "stock_factors_daily": 0,
            "board_factors_daily": 0,
            "board_breadth_daily": 0,
            "market_metrics_daily": 0,
            "limit_ladder_daily": 0,
            "factor_metadata": 0,
        }

        t0 = time.perf_counter()
        con.execute("BEGIN TRANSACTION")
        try:
            rows_written["factor_metadata"] = _sync_factor_metadata(con, updated_at=updated_at)
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
        timings_ms["factor_metadata"] = int((time.perf_counter() - t0) * 1000)

        for c_from, c_to in chunks:
            window_start = _resolve_lookback_start_date(con, c_from, lookback_days=LOOKBACK_TRADING_DAYS)
            con.execute("BEGIN TRANSACTION")
            try:
                t0 = time.perf_counter()
                rows_written["stock_factors_daily"] += _compute_stock_factors(
                    con, window_start=window_start, from_date=c_from, to_date=c_to
                )
                timings_ms["stock_factors_daily"] += int((time.perf_counter() - t0) * 1000)

                t0 = time.perf_counter()
                rows_written["board_factors_daily"] += _compute_board_factors(
                    con, window_start=window_start, from_date=c_from, to_date=c_to
                )
                timings_ms["board_factors_daily"] += int((time.perf_counter() - t0) * 1000)

                t0 = time.perf_counter()
                rows_written["board_breadth_daily"] += _compute_board_breadth(
                    con, from_date=c_from, to_date=c_to
                )
                timings_ms["board_breadth_daily"] += int((time.perf_counter() - t0) * 1000)

                t0 = time.perf_counter()
                rows_written["limit_ladder_daily"] += _compute_limit_ladder(
                    con, from_date=c_from, to_date=c_to
                )
                timings_ms["limit_ladder_daily"] += int((time.perf_counter() - t0) * 1000)

                t0 = time.perf_counter()
                rows_written["market_metrics_daily"] += _compute_market_metrics(
                    con, from_date=c_from, to_date=c_to
                )
                timings_ms["market_metrics_daily"] += int((time.perf_counter() - t0) * 1000)

                con.execute("COMMIT")
            except Exception:
                con.execute("ROLLBACK")
                raise

        con.execute("BEGIN TRANSACTION")
        try:
            _refresh_l2_table_metadata(con, updated_at=updated_at)
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise

        total_counts = {
            t: int(con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0])
            for t in (
                "stock_factors_daily",
                "board_factors_daily",
                "board_breadth_daily",
                "market_metrics_daily",
                "limit_ladder_daily",
                "factor_metadata",
            )
        }
    finally:
        con.close()

    elapsed_ms = int((time.perf_counter() - total_t0) * 1000)
    return {
        "ok": True,
        "mode": eff_mode,
        "calc_version": CALC_VERSION,
        "chunks": len(chunks),
        "window_start": first_window_start,
        "from_date": eff_from,
        "to_date": eff_to,
        "elapsed_ms": elapsed_ms,
        "timings_ms": timings_ms,
        "rows_written": rows_written,
        "total_rows": total_counts,
        "db_path": str(db_path),
    }


def build_arg_parser() -> argparse.ArgumentParser:
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description="Compute L2 quantitative factor tables in data/market.duckdb.")
    parser.add_argument("--db", default=str(root / "data" / "market.duckdb"))
    parser.add_argument("--mode", choices=["incremental", "full"], default="incremental")
    parser.add_argument("--start-date", type=int, default=DEFAULT_FULL_START_DATE, help="Full build start date (YYYYMMDD)")
    parser.add_argument("--from-date", type=int, default=None, help="Explicit recompute start date (YYYYMMDD)")
    parser.add_argument("--to-date", type=int, default=None, help="Explicit recompute end date (YYYYMMDD)")
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    summary = compute_l2_factors(
        db_path=Path(args.db),
        mode=args.mode,
        from_date=args.from_date,
        to_date=args.to_date,
        full_start_date=args.start_date,
    )
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        rw = summary["rows_written"]
        print(
            f"L2 [{summary['mode']}] OK in {summary['elapsed_ms']} ms ({summary['from_date']}..{summary['to_date']}) | "
            f"stock={rw['stock_factors_daily']}, board={rw['board_factors_daily']}, breadth={rw['board_breadth_daily']}, "
            f"market={rw['market_metrics_daily']}, ladder={rw['limit_ladder_daily']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
