"""L3 Board Rotation State Engine & Empirical Forward-Excess-Return Validator.

Classifies active industry/sub_industry/concept/style boards along 5 orthogonal
measurements (Strength, Momentum, Persistence, Breadth, Liquidity) without
arbitrary subjective composite weights:
- MAIN_LINE (持续主线)
- LAUNCH    (启动加速)
- REFLOW    (分歧回流)
- FADING    (高位退潮)
- NEUTRAL   (中性震荡)
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import time

import duckdb

from src.market_l3 import L3_VERSION


def _ensure_board_state_table(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS board_state_daily (
            trade_date INTEGER NOT NULL,
            board_id VARCHAR NOT NULL,
            board_name VARCHAR NOT NULL,
            board_type VARCHAR NOT NULL,
            board_state VARCHAR NOT NULL,
            board_state_cn VARCHAR NOT NULL,
            ret_1d DOUBLE,
            ret_5d DOUBLE,
            ret_20d DOUBLE,
            rs_vs_hs300_5d DOUBLE,
            rs_vs_hs300_20d DOUBLE,
            pct_rank_5d DOUBLE,
            pct_rank_20d DOUBLE,
            rank_change_5d INTEGER,
            amount_ratio_5d DOUBLE,
            persistence_5d INTEGER,
            up_ratio DOUBLE,
            limit_up_count INTEGER,
            top3_amount_concentration DOUBLE,
            state_reason VARCHAR NOT NULL,
            l3_version INTEGER NOT NULL,
            updated_at VARCHAR NOT NULL,
            PRIMARY KEY (trade_date, board_id)
        )
        """
    )


def compute_board_states(
    db_path: Path,
    from_date: int | None = None,
    to_date: int | None = None,
) -> dict:
    """Compute or incrementally refresh board_state_daily from L2 board_factors_daily + board_breadth_daily."""
    t0 = time.perf_counter()
    db_path = Path(db_path).resolve()
    updated_at = datetime.now(timezone.utc).isoformat()

    con = duckdb.connect(str(db_path))
    try:
        _ensure_board_state_table(con)

        bounds = con.execute("SELECT MIN(trade_date), MAX(trade_date) FROM board_factors_daily").fetchone()
        if not bounds or bounds[0] is None:
            raise RuntimeError("board_factors_daily is empty; build L2 factors first.")
        eff_from = int(from_date) if from_date is not None else int(bounds[0])
        eff_to = int(to_date) if to_date is not None else int(bounds[1])

        # 15-trading-day lookback for persistence & prior 5d rank/strength context
        win_row = con.execute(
            """
            SELECT MIN(trade_date) FROM (
                SELECT DISTINCT trade_date FROM board_factors_daily
                WHERE trade_date < ? ORDER BY trade_date DESC LIMIT 15
            )
            """,
            [eff_from],
        ).fetchone()
        win_start = int(win_row[0]) if win_row and win_row[0] is not None else eff_from

        sql = f"""
        WITH bf_win AS (
            SELECT
                bf.*,
                SUM(CASE WHEN bf.rs_vs_hs300_5d > 0 THEN 1 ELSE 0 END) OVER (
                    PARTITION BY bf.board_id ORDER BY bf.trade_date ROWS BETWEEN 4 PRECEDING AND CURRENT ROW
                ) AS persistence_5d,
                LAG(bf.pct_rank_5d, 5) OVER (PARTITION BY bf.board_id ORDER BY bf.trade_date) AS prev5_pct_rank_5d,
                LAG(bf.pct_rank_5d, 1) OVER (PARTITION BY bf.board_id ORDER BY bf.trade_date) AS prev1_pct_rank_5d,
                LAG(bf.ret_3d, 1) OVER (PARTITION BY bf.board_id ORDER BY bf.trade_date) AS prev1_ret_3d,
                COUNT(*) OVER (PARTITION BY bf.trade_date, bf.board_type) AS type_board_cnt
            FROM board_factors_daily bf
            WHERE bf.trade_date BETWEEN ? AND ?
        ),
        joined AS (
            SELECT
                w.trade_date,
                w.board_id,
                w.board_name,
                w.board_type,
                w.ret_1d,
                w.ret_5d,
                w.ret_20d,
                w.rs_vs_hs300_5d,
                w.rs_vs_hs300_20d,
                w.pct_rank_5d,
                w.pct_rank_20d,
                w.rank_change_5d,
                w.amount_ratio_5d,
                CAST(w.persistence_5d AS INTEGER) AS persistence_5d,
                w.prev5_pct_rank_5d,
                w.prev1_pct_rank_5d,
                w.prev1_ret_3d,
                w.type_board_cnt,
                bb.up_ratio,
                bb.limit_up_count,
                bb.top3_amount_concentration
            FROM bf_win w
            LEFT JOIN board_breadth_daily bb
                ON bb.trade_date = w.trade_date AND bb.board_id = w.board_id
            WHERE w.trade_date BETWEEN ? AND ?
        ),
        classified AS (
            SELECT
                j.*,
                CASE
                    -- 1. MAIN_LINE (持续主线): top 20% in both 5d & 20d strength + persistent outperformance
                    WHEN j.pct_rank_5d >= 0.80
                     AND j.pct_rank_20d >= 0.80
                     AND j.persistence_5d >= 4
                     AND COALESCE(j.ret_5d, 0) > 0.015
                    THEN 'MAIN_LINE'

                    -- 2. LAUNCH (启动加速): jumped from non-crowded rank into top 35% with volume expansion
                    WHEN j.pct_rank_5d >= 0.65
                     AND COALESCE(j.prev5_pct_rank_5d, 0.5) < 0.55
                     AND COALESCE(j.rank_change_5d, 0) >= GREATEST(10, CAST(j.type_board_cnt * 0.15 AS INTEGER))
                     AND COALESCE(j.amount_ratio_5d, 0) >= 1.15
                     AND COALESCE(j.rs_vs_hs300_5d, 0) > 0.01
                    THEN 'LAUNCH'

                    -- 3. REFLOW (分歧回流): strong 20d trend + recent 3d pullback/pause + today's rebound
                    WHEN j.pct_rank_20d >= 0.70
                     AND COALESCE(j.prev1_ret_3d, 0) < 0.0
                     AND COALESCE(j.ret_1d, 0) >= 0.012
                     AND COALESCE(j.amount_ratio_5d, 1.0) >= 0.95
                    THEN 'REFLOW'

                    -- 4. FADING (高位退潮): strong 20d history losing 5d momentum sharply
                    WHEN j.pct_rank_20d >= 0.65
                     AND j.pct_rank_5d <= 0.35
                     AND COALESCE(j.ret_5d, 0) < -0.015
                     AND COALESCE(j.rank_change_5d, 0) <= -GREATEST(10, CAST(j.type_board_cnt * 0.15 AS INTEGER))
                    THEN 'FADING'

                    ELSE 'NEUTRAL'
                END AS board_state
            FROM joined j
        )
        INSERT INTO board_state_daily
        SELECT
            trade_date,
            board_id,
            board_name,
            board_type,
            board_state,
            CASE board_state
                WHEN 'MAIN_LINE' THEN '持续主线'
                WHEN 'LAUNCH' THEN '启动加速'
                WHEN 'REFLOW' THEN '分歧回流'
                WHEN 'FADING' THEN '高位退潮'
                ELSE '中性震荡'
            END AS board_state_cn,
            ret_1d,
            ret_5d,
            ret_20d,
            rs_vs_hs300_5d,
            rs_vs_hs300_20d,
            pct_rank_5d,
            pct_rank_20d,
            rank_change_5d,
            amount_ratio_5d,
            persistence_5d,
            up_ratio,
            limit_up_count,
            top3_amount_concentration,
            'p5=' || COALESCE(CAST(ROUND(pct_rank_5d * 100, 1) AS VARCHAR), 'NULL')
            || ', p20=' || COALESCE(CAST(ROUND(pct_rank_20d * 100, 1) AS VARCHAR), 'NULL')
            || ', dRank5=' || COALESCE(CAST(rank_change_5d AS VARCHAR), 'NULL')
            || ', amtR5=' || COALESCE(CAST(ROUND(amount_ratio_5d, 2) AS VARCHAR), 'NULL')
            || ', pers5=' || CAST(persistence_5d AS VARCHAR) AS state_reason,
            {L3_VERSION} AS l3_version,
            ? AS updated_at
        FROM classified
        ORDER BY trade_date, board_type, board_id
        """

        con.execute("BEGIN TRANSACTION")
        try:
            con.execute("DELETE FROM board_state_daily WHERE trade_date BETWEEN ? AND ?", [eff_from, eff_to])
            con.execute(sql, [win_start, eff_to, eff_from, eff_to, updated_at])
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise

        written = int(
            con.execute(
                "SELECT COUNT(*) FROM board_state_daily WHERE trade_date BETWEEN ? AND ?",
                [eff_from, eff_to],
            ).fetchone()[0]
        )
        dist = {
            r[0]: int(r[1])
            for r in con.execute(
                "SELECT board_state, COUNT(*) FROM board_state_daily GROUP BY board_state ORDER BY COUNT(*) DESC"
            ).fetchall()
        }
    finally:
        con.close()

    return {
        "ok": True,
        "from_date": eff_from,
        "to_date": eff_to,
        "rows_written": written,
        "distribution": dist,
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
    }


def evaluate_board_states_empirically(
    db_path: Path,
    board_type: str = "industry",
    start_date: int = 20180101,
    end_date: int | None = None,
) -> list[dict]:
    """Empirically test forward T+1/T+3/T+5/T+10 excess returns vs HS300 for each board state."""
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        eff_end = int(end_date) if end_date is not None else int(
            con.execute("SELECT MAX(trade_date) FROM board_state_daily").fetchone()[0]
        )
        cur = con.execute(
            """
            WITH idx AS (
                SELECT
                    trade_date,
                    LEAD(close, 1) OVER (ORDER BY trade_date) / close - 1.0 AS idx_fwd_1d,
                    LEAD(close, 3) OVER (ORDER BY trade_date) / close - 1.0 AS idx_fwd_3d,
                    LEAD(close, 5) OVER (ORDER BY trade_date) / close - 1.0 AS idx_fwd_5d,
                    LEAD(close, 10) OVER (ORDER BY trade_date) / close - 1.0 AS idx_fwd_10d
                FROM index_daily
                WHERE ts_code = '000300.SH'
            ),
            bd AS (
                SELECT
                    ts_code AS board_id,
                    trade_date,
                    LEAD(close, 1) OVER (PARTITION BY ts_code ORDER BY trade_date) / close - 1.0 AS fwd_1d,
                    LEAD(close, 3) OVER (PARTITION BY ts_code ORDER BY trade_date) / close - 1.0 AS fwd_3d,
                    LEAD(close, 5) OVER (PARTITION BY ts_code ORDER BY trade_date) / close - 1.0 AS fwd_5d,
                    LEAD(close, 10) OVER (PARTITION BY ts_code ORDER BY trade_date) / close - 1.0 AS fwd_10d
                FROM board_daily
            )
            SELECT
                s.board_state,
                MAX(s.board_state_cn) AS board_state_cn,
                COUNT(*) AS samples,
                ROUND(AVG(bd.fwd_1d - idx.idx_fwd_1d) * 100, 3) AS excess_1d_pct,
                ROUND(AVG(bd.fwd_3d - idx.idx_fwd_3d) * 100, 3) AS excess_3d_pct,
                ROUND(AVG(bd.fwd_5d - idx.idx_fwd_5d) * 100, 3) AS excess_5d_pct,
                ROUND(AVG(bd.fwd_10d - idx.idx_fwd_10d) * 100, 3) AS excess_10d_pct,
                ROUND(AVG(CASE WHEN bd.fwd_5d > idx.idx_fwd_5d THEN 1.0 ELSE 0.0 END) * 100, 2) AS beat_hs300_5d_win_pct
            FROM board_state_daily s
            JOIN bd ON bd.board_id = s.board_id AND bd.trade_date = s.trade_date
            JOIN idx ON idx.trade_date = s.trade_date
            WHERE s.board_type = ? AND s.trade_date BETWEEN ? AND ?
              AND bd.fwd_5d IS NOT NULL
            GROUP BY s.board_state
            ORDER BY excess_5d_pct DESC
            """,
            [board_type, start_date, eff_end],
        )
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        con.close()
