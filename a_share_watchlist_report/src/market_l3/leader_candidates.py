"""L3 Multi-Role Leader Candidate Identifier (6 objective roles, analysis-only).

Identifies deterministic review candidates across 6 distinct market roles:
1. HEIGHT_LEADER   (高度龙头) - highest consecutive limit-up tiers
2. BOARD_LEADER    (板块龙头) - top performers inside MAIN_LINE / LAUNCH / REFLOW boards (PIT member snapshot only)
3. CAPACITY_LEADER (容量龙头) - high liquidity (top 30 amount, >=10B float_mv) + top 15% 20d strength
4. TREND_LEADER    (趋势龙头) - MA bull alignment + 20d breakout or top 10% 60d position + tight drawdown
5. PIONEER_LEADER  (先锋龙头) - earliest seal-time limit-ups (<=09:45) from official limit_pool
6. CATCHUP_LEADER  (补涨龙头) - lower-position stocks breaking out / first-board inside strong boards (PIT snapshot only)

Strictly analysis-only: outputs objective role tags, metrics, and risk flags;
never emits BUY/SELL signals or target prices.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import time

import duckdb

from src.market_l3 import L3_VERSION

LEADER_ROLES: dict[str, str] = {
    "HEIGHT_LEADER": "高度龙头",
    "BOARD_LEADER": "板块龙头",
    "CAPACITY_LEADER": "容量龙头",
    "TREND_LEADER": "趋势龙头",
    "PIONEER_LEADER": "先锋龙头",
    "CATCHUP_LEADER": "补涨龙头",
}


def _ensure_leader_table(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS leader_candidates_daily (
            trade_date INTEGER NOT NULL,
            ts_code VARCHAR NOT NULL,
            symbol VARCHAR NOT NULL,
            name VARCHAR,
            board VARCHAR NOT NULL,
            leader_role VARCHAR NOT NULL,
            role_label_cn VARCHAR NOT NULL,
            role_rank INTEGER NOT NULL,
            close DOUBLE NOT NULL,
            ret_1d DOUBLE,
            ret_5d DOUBLE,
            ret_20d DOUBLE,
            amount DOUBLE NOT NULL,
            turnover_rate DOUBLE,
            turnover_sum_5d DOUBLE,
            float_mv DOUBLE,
            streak_limit_up INTEGER NOT NULL,
            related_board_id VARCHAR,
            related_board_name VARCHAR,
            evidence VARCHAR NOT NULL,
            risk_flags VARCHAR NOT NULL,
            l3_version INTEGER NOT NULL,
            updated_at VARCHAR NOT NULL,
            PRIMARY KEY (trade_date, ts_code, leader_role)
        )
        """
    )


def compute_leader_candidates(
    db_path: Path,
    from_date: int | None = None,
    to_date: int | None = None,
) -> dict:
    """Compute or incrementally refresh leader_candidates_daily for [from_date, to_date]."""
    t0 = time.perf_counter()
    db_path = Path(db_path).resolve()
    updated_at = datetime.now(timezone.utc).isoformat()

    con = duckdb.connect(str(db_path))
    try:
        _ensure_leader_table(con)

        bounds = con.execute("SELECT MIN(trade_date), MAX(trade_date) FROM stock_factors_daily").fetchone()
        if not bounds or bounds[0] is None:
            raise RuntimeError("stock_factors_daily is empty; build L2 factors first.")
        eff_to = int(to_date) if to_date is not None else int(bounds[1])
        # Default to latest 30 trading days if from_date is omitted, or explicit range
        if from_date is not None:
            eff_from = int(from_date)
        else:
            d30 = con.execute(
                """
                SELECT MIN(trade_date) FROM (
                    SELECT DISTINCT trade_date FROM stock_factors_daily
                    WHERE trade_date <= ? ORDER BY trade_date DESC LIMIT 30
                )
                """,
                [eff_to],
            ).fetchone()
            eff_from = int(d30[0]) if d30 and d30[0] is not None else eff_to

        sql = f"""
        WITH base AS (
            SELECT
                sf.trade_date,
                sf.ts_code,
                sf.symbol,
                sb.name,
                sf.board,
                sf.close,
                sf.hfq_close,
                sf.ma20,
                sf.ret_1d,
                sf.ret_5d,
                sf.ret_20d,
                sf.ret_20d_pct_rank,
                sf.amount,
                sf.amount_rank_daily,
                sf.vol_ratio_5d,
                sf.turnover_rate,
                sf.turnover_sum_5d,
                sf.float_mv,
                sf.above_ma5,
                sf.above_ma20,
                sf.above_ma60,
                sf.ma20_slope_5d,
                sf.pos_60d,
                sf.breakout_20d,
                sf.drawdown_from_20d_high,
                sf.is_limit_up,
                sf.streak_limit_up,
                sf.body_ratio,
                COALESCE(ss.is_st, sb.is_st, FALSE) AS is_st,
                mc.cycle_state,
                lp.first_limit_time,
                lp.break_count,
                lp.seal_amount
            FROM stock_factors_daily sf
            LEFT JOIN stock_basic sb ON sb.ts_code = sf.ts_code
            LEFT JOIN stock_status_snapshot ss ON ss.ts_code = sf.ts_code AND ss.snapshot_date = sf.trade_date
            LEFT JOIN market_cycle_daily mc ON mc.trade_date = sf.trade_date
            LEFT JOIN limit_pool lp ON lp.trade_date = sf.trade_date AND lp.ts_code = sf.ts_code
            WHERE sf.trade_date BETWEEN ? AND ?
              AND COALESCE(ss.is_st, sb.is_st, FALSE) = FALSE
        ),
        with_flags AS (
            SELECT
                b.*,
                TRIM(BOTH ',' FROM (
                    CASE WHEN COALESCE(b.turnover_sum_5d, 0) >= 80.0 THEN 'HIGH_5D_TURNOVER,' ELSE '' END
                    || CASE WHEN b.ma20 > 0 AND (b.hfq_close / b.ma20 - 1.0) >= 0.25 THEN 'EXTENDED_FROM_MA20,' ELSE '' END
                    || CASE WHEN b.cycle_state IN ('ICE_POINT', 'EBB') THEN 'MARKET_EBB_OR_ICE,' ELSE '' END
                    || CASE WHEN b.is_limit_up AND b.body_ratio IS NULL THEN 'ONE_WORD_LIMIT_LOCKED,' ELSE '' END
                )) AS risk_flags
            FROM base b
        ),
        -- 1. HEIGHT_LEADER: streak >= 2 and in top 2 streak tiers of the day
        day_max_streak AS (
            SELECT trade_date, MAX(streak_limit_up) AS max_stk FROM with_flags GROUP BY trade_date
        ),
        height_cand AS (
            SELECT
                w.trade_date, w.ts_code, w.symbol, w.name, w.board,
                'HEIGHT_LEADER' AS leader_role, '高度龙头' AS role_label_cn,
                CAST(ROW_NUMBER() OVER (PARTITION BY w.trade_date ORDER BY w.streak_limit_up DESC, w.amount DESC) AS INTEGER) AS role_rank,
                w.close, w.ret_1d, w.ret_5d, w.ret_20d, w.amount, w.turnover_rate, w.turnover_sum_5d, w.float_mv, w.streak_limit_up,
                CAST(NULL AS VARCHAR) AS related_board_id, CAST(NULL AS VARCHAR) AS related_board_name,
                'streak=' || CAST(w.streak_limit_up AS VARCHAR) || ' (day_max=' || CAST(m.max_stk AS VARCHAR) || '), amt=' || CAST(ROUND(w.amount/1e8, 2) AS VARCHAR) || '亿' AS evidence,
                w.risk_flags
            FROM with_flags w
            JOIN day_max_streak m ON m.trade_date = w.trade_date
            WHERE w.streak_limit_up >= 2 AND w.streak_limit_up >= GREATEST(2, m.max_stk - 1)
        ),
        -- 2. CAPACITY_LEADER: top 30 amount + float_mv >= 10B + ret_20d top 15% + above_ma20
        capacity_cand AS (
            SELECT
                w.trade_date, w.ts_code, w.symbol, w.name, w.board,
                'CAPACITY_LEADER' AS leader_role, '容量龙头' AS role_label_cn,
                CAST(ROW_NUMBER() OVER (PARTITION BY w.trade_date ORDER BY w.amount DESC) AS INTEGER) AS role_rank,
                w.close, w.ret_1d, w.ret_5d, w.ret_20d, w.amount, w.turnover_rate, w.turnover_sum_5d, w.float_mv, w.streak_limit_up,
                CAST(NULL AS VARCHAR) AS related_board_id, CAST(NULL AS VARCHAR) AS related_board_name,
                'amt_rank=' || CAST(w.amount_rank_daily AS VARCHAR) || ', float_mv=' || CAST(ROUND(w.float_mv/1e8, 1) AS VARCHAR) || '亿, p20=' || CAST(ROUND(w.ret_20d_pct_rank*100, 1) AS VARCHAR) || '%' AS evidence,
                w.risk_flags
            FROM with_flags w
            WHERE w.amount_rank_daily <= 30
              AND COALESCE(w.float_mv, 0) >= 1e10
              AND COALESCE(w.ret_20d_pct_rank, 0) >= 0.85
              AND COALESCE(w.above_ma20, FALSE) = TRUE
        ),
        -- 3. TREND_LEADER: MA5/20/60 bull + positive MA20 slope + breakout_20d or high 60d pos + tight drawdown + >= 5亿 amount
        trend_cand AS (
            SELECT
                w.trade_date, w.ts_code, w.symbol, w.name, w.board,
                'TREND_LEADER' AS leader_role, '趋势龙头' AS role_label_cn,
                CAST(ROW_NUMBER() OVER (PARTITION BY w.trade_date ORDER BY w.ret_20d DESC, w.amount DESC) AS INTEGER) AS role_rank,
                w.close, w.ret_1d, w.ret_5d, w.ret_20d, w.amount, w.turnover_rate, w.turnover_sum_5d, w.float_mv, w.streak_limit_up,
                CAST(NULL AS VARCHAR) AS related_board_id, CAST(NULL AS VARCHAR) AS related_board_name,
                'MA5/20/60多头, ret20=' || CAST(ROUND(w.ret_20d*100, 1) AS VARCHAR) || '%, pos60=' || CAST(ROUND(COALESCE(w.pos_60d, 0)*100, 1) AS VARCHAR) || '%, dd20=' || CAST(ROUND(COALESCE(w.drawdown_from_20d_high, 0)*100, 1) AS VARCHAR) || '%' AS evidence,
                w.risk_flags
            FROM with_flags w
            WHERE COALESCE(w.above_ma5, FALSE) = TRUE
              AND COALESCE(w.above_ma20, FALSE) = TRUE
              AND COALESCE(w.above_ma60, FALSE) = TRUE
              AND COALESCE(w.ma20_slope_5d, 0) > 0.01
              AND (COALESCE(w.breakout_20d, FALSE) = TRUE OR COALESCE(w.pos_60d, 0) >= 0.90)
              AND COALESCE(w.drawdown_from_20d_high, -1) >= -0.05
              AND w.amount >= 5e8
            QUALIFY ROW_NUMBER() OVER (PARTITION BY w.trade_date ORDER BY w.ret_20d DESC, w.amount DESC) <= 20
        ),
        -- 4. PIONEER_LEADER: earliest seal-time limit-ups (<= 09:45:00) from official limit_pool
        pioneer_cand AS (
            SELECT
                w.trade_date, w.ts_code, w.symbol, w.name, w.board,
                'PIONEER_LEADER' AS leader_role, '先锋龙头' AS role_label_cn,
                CAST(ROW_NUMBER() OVER (PARTITION BY w.trade_date ORDER BY w.first_limit_time ASC, w.seal_amount DESC NULLS LAST) AS INTEGER) AS role_rank,
                w.close, w.ret_1d, w.ret_5d, w.ret_20d, w.amount, w.turnover_rate, w.turnover_sum_5d, w.float_mv, w.streak_limit_up,
                CAST(NULL AS VARCHAR) AS related_board_id, CAST(NULL AS VARCHAR) AS related_board_name,
                'first_seal=' || COALESCE(w.first_limit_time, '?') || ', breaks=' || CAST(COALESCE(w.break_count, 0) AS VARCHAR) || ', streak=' || CAST(w.streak_limit_up AS VARCHAR) AS evidence,
                w.risk_flags
            FROM with_flags w
            WHERE w.first_limit_time IS NOT NULL
              AND w.first_limit_time <= '09:45:00'
            QUALIFY ROW_NUMBER() OVER (PARTITION BY w.trade_date ORDER BY w.first_limit_time ASC, w.seal_amount DESC NULLS LAST) <= 15
        ),
        -- 5. BOARD_LEADER & 6. CATCHUP_LEADER: strictly PIT via board_member_snapshot ON snapshot_date = trade_date!
        strong_boards AS (
            SELECT trade_date, board_id, board_name, board_type, board_state, ret_5d
            FROM board_state_daily
            WHERE trade_date BETWEEN ? AND ?
              AND board_type IN ('industry', 'concept')
              AND board_state IN ('MAIN_LINE', 'LAUNCH', 'REFLOW')
        ),
        board_members_pit AS (
            SELECT
                sb.trade_date, sb.board_id, sb.board_name, sb.board_state, sb.ret_5d AS board_ret_5d,
                w.*
            FROM strong_boards sb
            JOIN board_member_snapshot bm
                ON bm.snapshot_date = sb.trade_date AND bm.board_id = sb.board_id
            JOIN with_flags w
                ON w.trade_date = sb.trade_date AND w.ts_code = bm.ts_code
        ),
        board_leader_cand AS (
            SELECT
                trade_date, ts_code, symbol, name, board,
                'BOARD_LEADER' AS leader_role, '板块龙头' AS role_label_cn,
                CAST(ROW_NUMBER() OVER (PARTITION BY trade_date ORDER BY streak_limit_up DESC, ret_1d DESC, amount DESC) AS INTEGER) AS role_rank,
                close, ret_1d, ret_5d, ret_20d, amount, turnover_rate, turnover_sum_5d, float_mv, streak_limit_up,
                board_id AS related_board_id, board_name AS related_board_name,
                'board=' || board_name || '(' || board_state || '), ret1d=' || CAST(ROUND(COALESCE(ret_1d,0)*100, 2) AS VARCHAR) || '%, streak=' || CAST(streak_limit_up AS VARCHAR) AS evidence,
                risk_flags
            FROM (
                SELECT *,
                    ROW_NUMBER() OVER (PARTITION BY trade_date, board_id ORDER BY streak_limit_up DESC, ret_1d DESC, amount DESC) AS in_board_rn
                FROM board_members_pit
                WHERE COALESCE(ret_1d, 0) >= 0.05 AND amount >= 2e8
            ) t
            WHERE in_board_rn <= 2
            QUALIFY ROW_NUMBER() OVER (PARTITION BY trade_date, ts_code ORDER BY board_ret_5d DESC, in_board_rn ASC) = 1
        ),
        catchup_cand AS (
            SELECT
                trade_date, ts_code, symbol, name, board,
                'CATCHUP_LEADER' AS leader_role, '补涨龙头' AS role_label_cn,
                CAST(ROW_NUMBER() OVER (PARTITION BY trade_date ORDER BY ret_1d DESC, vol_ratio_5d DESC) AS INTEGER) AS role_rank,
                close, ret_1d, ret_5d, ret_20d, amount, turnover_rate, turnover_sum_5d, float_mv, streak_limit_up,
                board_id AS related_board_id, board_name AS related_board_name,
                'board=' || board_name || '(' || board_state || '), pos60=' || CAST(ROUND(COALESCE(pos_60d,0)*100,1) AS VARCHAR) || '%, volR5=' || CAST(ROUND(COALESCE(vol_ratio_5d,0),2) AS VARCHAR) AS evidence,
                risk_flags
            FROM board_members_pit
            WHERE (streak_limit_up = 1 OR (COALESCE(ret_1d, 0) >= 0.05 AND COALESCE(vol_ratio_5d, 0) >= 1.8))
              AND COALESCE(pos_60d, 1.0) <= 0.65
              AND COALESCE(ret_20d, 1.0) <= 0.20
              AND amount >= 1.5e8
            QUALIFY ROW_NUMBER() OVER (PARTITION BY trade_date, ts_code ORDER BY board_ret_5d DESC) = 1
        ),
        all_cands AS (
            SELECT * FROM height_cand
            UNION ALL SELECT * FROM capacity_cand
            UNION ALL SELECT * FROM trend_cand
            UNION ALL SELECT * FROM pioneer_cand
            UNION ALL SELECT * FROM board_leader_cand
            UNION ALL SELECT * FROM catchup_cand
        )
        INSERT INTO leader_candidates_daily
        SELECT
            trade_date, ts_code, symbol, name, board, leader_role, role_label_cn, role_rank,
            close, ret_1d, ret_5d, ret_20d, amount, turnover_rate, turnover_sum_5d, float_mv,
            streak_limit_up, related_board_id, related_board_name, evidence, risk_flags,
            {L3_VERSION} AS l3_version,
            ? AS updated_at
        FROM all_cands
        ORDER BY trade_date, leader_role, role_rank
        """

        con.execute("BEGIN TRANSACTION")
        try:
            con.execute("DELETE FROM leader_candidates_daily WHERE trade_date BETWEEN ? AND ?", [eff_from, eff_to])
            con.execute(sql, [eff_from, eff_to, eff_from, eff_to, updated_at])
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise

        written = int(
            con.execute(
                "SELECT COUNT(*) FROM leader_candidates_daily WHERE trade_date BETWEEN ? AND ?",
                [eff_from, eff_to],
            ).fetchone()[0]
        )
        by_role = {
            r[0]: int(r[1])
            for r in con.execute(
                """
                SELECT leader_role, COUNT(*) FROM leader_candidates_daily
                WHERE trade_date BETWEEN ? AND ?
                GROUP BY leader_role ORDER BY COUNT(*) DESC
                """,
                [eff_from, eff_to],
            ).fetchall()
        }
    finally:
        con.close()

    return {
        "ok": True,
        "from_date": eff_from,
        "to_date": eff_to,
        "rows_written": written,
        "by_role": by_role,
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
    }
