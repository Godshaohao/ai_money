"""L3 Market Sentiment Cycle Classifier & Empirical Forward-Return Validator.

Classifies each trading day in market_metrics_daily into one of 6 transparent,
rule-based market regimes with full trigger evidence (zero black-box weights):
- ICE_POINT    (冰点)
- RECOVERY     (修复)
- FERMENTATION (发酵)
- CLIMAX       (高潮)
- DIVERGENCE   (分歧)
- EBB          (退潮)
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import time

import duckdb

from src.market_l3 import L3_VERSION


def _ensure_cycle_table(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS market_cycle_daily (
            trade_date INTEGER PRIMARY KEY,
            cycle_state VARCHAR NOT NULL,
            cycle_label_cn VARCHAR NOT NULL,
            up_ratio DOUBLE,
            amount_ratio_20d DOUBLE,
            limit_up_count INTEGER,
            limit_down_count INTEGER,
            max_streak INTEGER,
            first_to_second_rate DOUBLE,
            prev_limit_up_next_ret DOUBLE,
            above_ma20_ratio DOUBLE,
            rule_reason VARCHAR NOT NULL,
            l3_version INTEGER NOT NULL,
            updated_at VARCHAR NOT NULL
        )
        """
    )


def compute_market_cycles(
    db_path: Path,
    from_date: int | None = None,
    to_date: int | None = None,
) -> dict:
    """Compute or incrementally refresh market_cycle_daily from market_metrics_daily."""
    t0 = time.perf_counter()
    db_path = Path(db_path).resolve()
    updated_at = datetime.now(timezone.utc).isoformat()

    con = duckdb.connect(str(db_path))
    try:
        _ensure_cycle_table(con)

        bounds = con.execute("SELECT MIN(trade_date), MAX(trade_date) FROM market_metrics_daily").fetchone()
        if not bounds or bounds[0] is None:
            raise RuntimeError("market_metrics_daily is empty; build L2 factors first.")
        eff_from = int(from_date) if from_date is not None else int(bounds[0])
        eff_to = int(to_date) if to_date is not None else int(bounds[1])

        # Need 5 prior days for prev-day context (e.g. RECOVERY after weak breadth/ice)
        win_row = con.execute(
            """
            SELECT MIN(trade_date) FROM (
                SELECT trade_date FROM market_metrics_daily
                WHERE trade_date < ? ORDER BY trade_date DESC LIMIT 5
            )
            """,
            [eff_from],
        ).fetchone()
        win_start = int(win_row[0]) if win_row and win_row[0] is not None else eff_from

        sql = f"""
        WITH base AS (
            SELECT
                m.*,
                CASE WHEN m.amount_ma20 > 0 THEN m.total_amount / m.amount_ma20 END AS amount_ratio_20d,
                LAG(m.up_ratio, 1) OVER (ORDER BY m.trade_date) AS prev_up_ratio,
                LAG(m.limit_up_count, 1) OVER (ORDER BY m.trade_date) AS prev_limit_up,
                LAG(m.limit_down_count, 1) OVER (ORDER BY m.trade_date) AS prev_limit_down,
                LAG(m.prev_limit_up_next_ret, 1) OVER (ORDER BY m.trade_date) AS prev_day_lu_ret
            FROM market_metrics_daily m
            WHERE m.trade_date BETWEEN ? AND ?
        ),
        classified AS (
            SELECT
                trade_date,
                up_ratio,
                amount_ratio_20d,
                limit_up_count,
                limit_down_count,
                max_streak,
                first_to_second_rate,
                prev_limit_up_next_ret,
                above_ma20_ratio,
                CASE
                    -- 1. CLIMAX (高潮): strong breadth + high limit-ups + strong volume + height
                    WHEN up_ratio >= 0.72
                     AND limit_up_count >= 70
                     AND COALESCE(amount_ratio_20d, 1.0) >= 1.15
                     AND limit_down_count <= 15
                    THEN 'CLIMAX'

                    -- 2. ICE_POINT (冰点): broad sell-off, limit-downs dominate or extreme low limit-ups + low promotion
                    WHEN (up_ratio <= 0.22 AND limit_down_count >= 25)
                      OR (up_ratio <= 0.25 AND limit_up_count <= 25 AND COALESCE(prev_limit_up_next_ret, 0) < -0.01)
                      OR (limit_down_count >= 40 AND limit_down_count >= limit_up_count)
                    THEN 'ICE_POINT'

                    -- 3. EBB (退潮): losing effect on yesterday's limit-ups + weak breadth + elevated limit-downs
                    WHEN (up_ratio < 0.38 AND COALESCE(prev_limit_up_next_ret, 0) < -0.005)
                      OR (limit_down_count >= 20 AND limit_down_count > limit_up_count * 0.5)
                      OR (up_ratio < 0.35 AND COALESCE(first_to_second_rate, 0) < 0.15)
                    THEN 'EBB'

                    -- 4. RECOVERY (修复): bounce after prior weak session (prev_up_ratio < 0.35 or prev_limit_down >= 20)
                    WHEN up_ratio >= 0.52
                     AND (COALESCE(prev_up_ratio, 0.5) < 0.38 OR COALESCE(prev_limit_down, 0) >= 20)
                    THEN 'RECOVERY'

                    -- 5. FERMENTATION (发酵): healthy breadth + active limit-ups + positive relay profit effect
                    WHEN up_ratio >= 0.50
                     AND limit_up_count >= 40
                     AND COALESCE(prev_limit_up_next_ret, 0) >= 0.005
                     AND limit_down_count <= 15
                    THEN 'FERMENTATION'

                    -- 6. DIVERGENCE (分歧): remaining mixed / rotational / high-low split sessions
                    ELSE 'DIVERGENCE'
                END AS cycle_state
            FROM base
            WHERE trade_date BETWEEN ? AND ?
        )
        INSERT INTO market_cycle_daily
        SELECT
            trade_date,
            cycle_state,
            CASE cycle_state
                WHEN 'CLIMAX' THEN '高潮'
                WHEN 'ICE_POINT' THEN '冰点'
                WHEN 'EBB' THEN '退潮'
                WHEN 'RECOVERY' THEN '修复'
                WHEN 'FERMENTATION' THEN '发酵'
                ELSE '分歧'
            END AS cycle_label_cn,
            up_ratio,
            amount_ratio_20d,
            limit_up_count,
            limit_down_count,
            max_streak,
            first_to_second_rate,
            prev_limit_up_next_ret,
            above_ma20_ratio,
            'up_ratio=' || COALESCE(CAST(ROUND(up_ratio * 100, 1) AS VARCHAR), 'NULL') || '%'
            || ', lu=' || CAST(limit_up_count AS VARCHAR)
            || ', ld=' || CAST(limit_down_count AS VARCHAR)
            || ', max_stk=' || CAST(max_streak AS VARCHAR)
            || ', p_lu_ret=' || COALESCE(CAST(ROUND(prev_limit_up_next_ret * 100, 2) AS VARCHAR), 'NULL') || '%'
            || ', amt_r20=' || COALESCE(CAST(ROUND(amount_ratio_20d, 2) AS VARCHAR), 'NULL') AS rule_reason,
            {L3_VERSION} AS l3_version,
            ? AS updated_at
        FROM classified
        ORDER BY trade_date
        """

        con.execute("BEGIN TRANSACTION")
        try:
            con.execute("DELETE FROM market_cycle_daily WHERE trade_date BETWEEN ? AND ?", [eff_from, eff_to])
            con.execute(sql, [win_start, eff_to, eff_from, eff_to, updated_at])
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise

        written = int(
            con.execute(
                "SELECT COUNT(*) FROM market_cycle_daily WHERE trade_date BETWEEN ? AND ?",
                [eff_from, eff_to],
            ).fetchone()[0]
        )
        dist = {
            r[0]: int(r[1])
            for r in con.execute(
                "SELECT cycle_state, COUNT(*) FROM market_cycle_daily GROUP BY cycle_state ORDER BY COUNT(*) DESC"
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


def evaluate_market_cycles_empirically(
    db_path: Path,
    start_date: int = 20180101,
    end_date: int | None = None,
) -> list[dict]:
    """Verify whether classified cycles produce distinct forward T+1/T+3/T+5 market outcomes."""
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        eff_end = int(end_date) if end_date is not None else int(
            con.execute("SELECT MAX(trade_date) FROM market_cycle_daily").fetchone()[0]
        )
        cur = con.execute(
            """
            WITH idx AS (
                SELECT
                    trade_date,
                    LEAD(close, 1) OVER (ORDER BY trade_date) / close - 1.0 AS hs300_fwd_1d,
                    LEAD(close, 3) OVER (ORDER BY trade_date) / close - 1.0 AS hs300_fwd_3d,
                    LEAD(close, 5) OVER (ORDER BY trade_date) / close - 1.0 AS hs300_fwd_5d
                FROM index_daily
                WHERE ts_code = '000300.SH'
            ),
            mm AS (
                SELECT
                    trade_date,
                    LEAD(prev_limit_up_next_ret, 1) OVER (ORDER BY trade_date) AS next_day_lu_premium,
                    LEAD(first_to_second_rate, 1) OVER (ORDER BY trade_date) AS next_day_1to2_rate,
                    LEAD(second_to_third_rate, 1) OVER (ORDER BY trade_date) AS next_day_2to3_rate,
                    LEAD(median_ret_1d, 1) OVER (ORDER BY trade_date) AS next_day_median_ret
                FROM market_metrics_daily
            )
            SELECT
                c.cycle_state,
                MAX(c.cycle_label_cn) AS cycle_label_cn,
                COUNT(*) AS days,
                ROUND(AVG(mm.next_day_median_ret) * 100, 3) AS next_day_median_ret_pct,
                ROUND(AVG(mm.next_day_lu_premium) * 100, 3) AS next_day_lu_premium_pct,
                ROUND(AVG(mm.next_day_1to2_rate) * 100, 2) AS next_day_1to2_rate_pct,
                ROUND(AVG(mm.next_day_2to3_rate) * 100, 2) AS next_day_2to3_rate_pct,
                ROUND(AVG(idx.hs300_fwd_1d) * 100, 3) AS hs300_fwd_1d_pct,
                ROUND(AVG(idx.hs300_fwd_3d) * 100, 3) AS hs300_fwd_3d_pct,
                ROUND(AVG(idx.hs300_fwd_5d) * 100, 3) AS hs300_fwd_5d_pct
            FROM market_cycle_daily c
            LEFT JOIN mm ON mm.trade_date = c.trade_date
            LEFT JOIN idx ON idx.trade_date = c.trade_date
            WHERE c.trade_date BETWEEN ? AND ?
            GROUP BY c.cycle_state
            ORDER BY days DESC
            """,
            [start_date, eff_end],
        )
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        con.close()
