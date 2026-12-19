"""L3 Loss Effect Index ("亏钱效应指数") and A-Kill Plunge Severity ("A杀幅度") Engine.

Measures leading/high-flyer stock negative feedback objectively with zero future leakage:
1. `a_kill_events_daily` PK (trade_date, ts_code):
   Tracks recent high-flyer stocks (streak >= 2 or ret_20d >= 30% in prior 20 trading days)
   that suffer sharp post-peak A-shaped crashes (5d/10d/20d hfq drawdown, consecutive
   limit-downs, one-word limit-down locks).
2. `dragon_feedback_daily` PK (trade_date):
   Daily market-wide leading-stock feedback metrics:
   - `dragon_bearish_index` (0..100, 亏钱效应指数: higher = more severe leader sell-off / negative feedback)
   - `dragon_bull_index`    (100 - dragon_bearish_index, 赚钱效应指数)
   - 5 transparent sub-scores (0..20 each):
     * `score_akill_spread`     (A-kill diffusion across recent high-flyers)
     * `score_akill_depth`      (average 5d A-kill plunge depth)
     * `score_nuclear_ld`       (high-flyer limit-downs & one-word limit-down locks)
     * `score_relay_loss`       (yesterday's limit-up & high-board next-day negative premium)
     * `score_streak_freeze`    (low 1->2 promotion rate & suppressed max streak height)
   - `a_kill_avg_dd_5d`, `a_kill_worst_dd_5d`, `worst_a_kill_ts_code`, `prev_high_board_next_ret`
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
import time

import duckdb

from src.market_l3 import L3_VERSION


def _js(val):
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, (date, datetime)):
        return val.isoformat()
    return val


def _ensure_dragon_feedback_tables(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS a_kill_events_daily (
            trade_date INTEGER NOT NULL,
            ts_code VARCHAR NOT NULL,
            symbol VARCHAR NOT NULL,
            name VARCHAR,
            board VARCHAR NOT NULL,
            close DOUBLE NOT NULL,
            ret_1d DOUBLE,
            amount DOUBLE NOT NULL,
            turnover_rate DOUBLE,
            turnover_sum_5d DOUBLE,
            dd_from_5d_high DOUBLE NOT NULL,
            dd_from_10d_high DOUBLE,
            dd_from_20d_high DOUBLE,
            hist_max_streak_20d INTEGER NOT NULL,
            hist_max_ret20_20d DOUBLE,
            limit_down_cnt_5d INTEGER NOT NULL,
            one_word_ld_cnt_5d INTEGER NOT NULL,
            down_limit_streak INTEGER NOT NULL,
            is_limit_down_today BOOLEAN NOT NULL,
            is_one_word_ld_today BOOLEAN NOT NULL,
            a_kill_severity VARCHAR NOT NULL,
            l3_version INTEGER NOT NULL,
            updated_at VARCHAR NOT NULL,
            PRIMARY KEY (trade_date, ts_code)
        )
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS dragon_feedback_daily (
            trade_date INTEGER PRIMARY KEY,
            recent_strong_count INTEGER NOT NULL,
            a_kill_count INTEGER NOT NULL,
            a_kill_ratio DOUBLE,
            a_kill_avg_dd_5d DOUBLE,
            a_kill_median_dd_5d DOUBLE,
            a_kill_avg_dd_10d DOUBLE,
            a_kill_worst_dd_5d DOUBLE,
            worst_a_kill_ts_code VARCHAR,
            worst_a_kill_name VARCHAR,
            recent_strong_limit_down_count INTEGER NOT NULL,
            recent_strong_one_word_ld_count INTEGER NOT NULL,
            prev_limit_up_next_ret DOUBLE,
            prev_high_board_next_ret DOUBLE,
            first_to_second_rate DOUBLE,
            max_streak INTEGER NOT NULL,
            score_akill_spread DOUBLE NOT NULL,
            score_akill_depth DOUBLE NOT NULL,
            score_nuclear_ld DOUBLE NOT NULL,
            score_relay_loss DOUBLE NOT NULL,
            score_streak_freeze DOUBLE NOT NULL,
            dragon_bearish_index DOUBLE NOT NULL,
            dragon_bull_index DOUBLE NOT NULL,
            dragon_regime VARCHAR NOT NULL,
            dragon_regime_cn VARCHAR NOT NULL,
            l3_version INTEGER NOT NULL,
            updated_at VARCHAR NOT NULL
        )
        """
    )


def _split_year_chunks(from_date: int, to_date: int) -> list[tuple[int, int]]:
    sy, ey = from_date // 10000, to_date // 10000
    if ey <= sy:
        return [(from_date, to_date)]
    out: list[tuple[int, int]] = []
    for yr in range(sy, ey + 1):
        cf = from_date if yr == sy else yr * 10000 + 101
        ct = to_date if yr == ey else yr * 10000 + 1231
        if cf <= ct:
            out.append((cf, ct))
    return out


def compute_dragon_feedback(
    db_path: Path,
    from_date: int | None = None,
    to_date: int | None = None,
) -> dict:
    """Compute or incrementally refresh a_kill_events_daily and dragon_feedback_daily."""
    t0 = time.perf_counter()
    db_path = Path(db_path).resolve()
    updated_at = datetime.now(timezone.utc).isoformat()

    con = duckdb.connect(str(db_path))
    try:
        _ensure_dragon_feedback_tables(con)

        bounds = con.execute("SELECT MIN(trade_date), MAX(trade_date) FROM stock_factors_daily").fetchone()
        if not bounds or bounds[0] is None:
            raise RuntimeError("stock_factors_daily is empty; build L2 factors first.")
        eff_from = int(from_date) if from_date is not None else int(bounds[0])
        eff_to = int(to_date) if to_date is not None else int(bounds[1])

        chunks = _split_year_chunks(eff_from, eff_to)
        total_akill_rows = 0
        total_df_rows = 0

        for c_from, c_to in chunks:
            # Need 25 prior trading days for 20d strong-stock lookback + 10d high + limit-down streak
            win_row = con.execute(
                """
                SELECT MIN(trade_date) FROM (
                    SELECT DISTINCT trade_date FROM stock_factors_daily
                    WHERE trade_date < ? ORDER BY trade_date DESC LIMIT 25
                )
                """,
                [c_from],
            ).fetchone()
            win_start = int(win_row[0]) if win_row and win_row[0] is not None else c_from

            con.execute("BEGIN TRANSACTION")
            try:
                # 1. Build per-stock high-flyer & A-kill window metrics into temp table for this chunk
                con.execute("DROP TABLE IF EXISTS _tmp_dragon_chunk")
                con.execute(
                    """
                    CREATE TEMP TABLE _tmp_dragon_chunk AS
                    WITH base AS (
                        SELECT
                            sf.trade_date,
                            sf.ts_code,
                            sf.symbol,
                            sb.name,
                            sf.board,
                            sf.close,
                            sf.hfq_close,
                            d.high * COALESCE(a.hfq_factor, 1.0) AS hfq_high,
                            sf.ret_1d,
                            sf.ret_20d,
                            sf.amount,
                            sf.turnover_rate,
                            sf.turnover_sum_5d,
                            sf.drawdown_from_20d_high,
                            sf.is_limit_down,
                            sf.streak_limit_up,
                            sf.prev_streak_limit_up,
                            CASE WHEN sf.is_limit_down AND ABS(d.high - d.low) <= 1e-6 THEN TRUE ELSE FALSE END AS is_one_word_ld,
                            COALESCE(ss.is_st, sb.is_st, FALSE) AS is_st
                        FROM stock_factors_daily sf
                        JOIN daily_bar d ON d.trade_date = sf.trade_date AND d.ts_code = sf.ts_code
                        LEFT JOIN adj_factor a ON a.trade_date = sf.trade_date AND a.ts_code = sf.ts_code
                        LEFT JOIN stock_basic sb ON sb.ts_code = sf.ts_code
                        LEFT JOIN stock_status_snapshot ss ON ss.snapshot_date = sf.trade_date AND ss.ts_code = sf.ts_code
                        WHERE sf.trade_date BETWEEN ? AND ?
                    ),
                    win1 AS (
                        SELECT
                            b.*,
                            -- Strictly PRIOR 20 trading days (20 PRECEDING .. 1 PRECEDING) to define recent high-flyer mother set
                            COALESCE(MAX(b.streak_limit_up) OVER (
                                PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING
                            ), 0) AS hist_max_streak_20d,
                            MAX(b.ret_20d) OVER (
                                PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING
                            ) AS hist_max_ret20_20d,
                            MAX(b.hfq_high) OVER (
                                PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 4 PRECEDING AND CURRENT ROW
                            ) AS hfq_high_5d,
                            MAX(b.hfq_high) OVER (
                                PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 9 PRECEDING AND CURRENT ROW
                            ) AS hfq_high_10d,
                            CAST(SUM(CASE WHEN b.is_limit_down THEN 1 ELSE 0 END) OVER (
                                PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 4 PRECEDING AND CURRENT ROW
                            ) AS INTEGER) AS limit_down_cnt_5d,
                            CAST(SUM(CASE WHEN b.is_one_word_ld THEN 1 ELSE 0 END) OVER (
                                PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN 4 PRECEDING AND CURRENT ROW
                            ) AS INTEGER) AS one_word_ld_cnt_5d,
                            SUM(CASE WHEN NOT b.is_limit_down THEN 1 ELSE 0 END) OVER (
                                PARTITION BY b.ts_code ORDER BY b.trade_date ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
                            ) AS non_ld_grp
                        FROM base b
                    ),
                    win2 AS (
                        SELECT
                            w.*,
                            CASE WHEN w.hfq_high_5d > 0 THEN w.hfq_close / w.hfq_high_5d - 1.0 ELSE 0.0 END AS dd_from_5d_high,
                            CASE WHEN w.hfq_high_10d > 0 THEN w.hfq_close / w.hfq_high_10d - 1.0 ELSE NULL END AS dd_from_10d_high,
                            CASE
                                WHEN w.is_limit_down THEN CAST(
                                    SUM(CASE WHEN w.is_limit_down THEN 1 ELSE 0 END) OVER (
                                        PARTITION BY w.ts_code, w.non_ld_grp ORDER BY w.trade_date ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
                                    ) AS INTEGER
                                )
                                ELSE 0
                            END AS down_limit_streak,
                            CASE
                                WHEN NOT w.is_st AND (w.hist_max_streak_20d >= 2 OR COALESCE(w.hist_max_ret20_20d, 0) >= 0.30)
                                THEN TRUE ELSE FALSE
                            END AS is_recent_strong
                        FROM win1 w
                    )
                    SELECT
                        *,
                        CASE
                            WHEN is_recent_strong AND (
                                (dd_from_5d_high <= -0.15 AND COALESCE(ret_1d, 0) <= -0.05)
                                OR (COALESCE(dd_from_10d_high, 0) <= -0.20 AND limit_down_cnt_5d >= 1)
                                OR dd_from_5d_high <= -0.22
                            ) THEN TRUE
                            ELSE FALSE
                        END AS is_a_kill
                    FROM win2
                    WHERE trade_date BETWEEN ? AND ?
                    """,
                    [win_start, c_to, c_from, c_to],
                )

                # 2. Persist per-stock a_kill_events_daily
                con.execute("DELETE FROM a_kill_events_daily WHERE trade_date BETWEEN ? AND ?", [c_from, c_to])
                con.execute(
                    f"""
                    INSERT INTO a_kill_events_daily
                    SELECT
                        trade_date, ts_code, symbol, name, board, close, ret_1d, amount,
                        turnover_rate, turnover_sum_5d, dd_from_5d_high, dd_from_10d_high,
                        drawdown_from_20d_high AS dd_from_20d_high,
                        CAST(hist_max_streak_20d AS INTEGER),
                        hist_max_ret20_20d,
                        limit_down_cnt_5d,
                        one_word_ld_cnt_5d,
                        down_limit_streak,
                        is_limit_down AS is_limit_down_today,
                        is_one_word_ld AS is_one_word_ld_today,
                        CASE
                            WHEN dd_from_5d_high <= -0.28 OR one_word_ld_cnt_5d >= 1 OR down_limit_streak >= 2 THEN 'EXTREME_A_KILL'
                            WHEN dd_from_5d_high <= -0.20 OR limit_down_cnt_5d >= 2 THEN 'SEVERE_A_KILL'
                            ELSE 'MODERATE_A_KILL'
                        END AS a_kill_severity,
                        {L3_VERSION} AS l3_version,
                        ? AS updated_at
                    FROM _tmp_dragon_chunk
                    WHERE is_a_kill = TRUE
                    ORDER BY trade_date, dd_from_5d_high ASC
                    """,
                    [updated_at],
                )

                # 3. Aggregate market-wide dragon_feedback_daily (龙熊度 0..100)
                con.execute("DELETE FROM dragon_feedback_daily WHERE trade_date BETWEEN ? AND ?", [c_from, c_to])
                con.execute(
                    f"""
                    WITH daily_ak AS (
                        SELECT
                            trade_date,
                            CAST(SUM(CASE WHEN is_recent_strong THEN 1 ELSE 0 END) AS INTEGER) AS recent_strong_count,
                            CAST(SUM(CASE WHEN is_a_kill THEN 1 ELSE 0 END) AS INTEGER) AS a_kill_count,
                            AVG(CASE WHEN is_a_kill THEN dd_from_5d_high END) AS a_kill_avg_dd_5d,
                            MEDIAN(CASE WHEN is_a_kill THEN dd_from_5d_high END) AS a_kill_median_dd_5d,
                            AVG(CASE WHEN is_a_kill THEN dd_from_10d_high END) AS a_kill_avg_dd_10d,
                            MIN(CASE WHEN is_a_kill THEN dd_from_5d_high END) AS a_kill_worst_dd_5d,
                            CAST(SUM(CASE WHEN is_recent_strong AND is_limit_down THEN 1 ELSE 0 END) AS INTEGER) AS recent_strong_limit_down_count,
                            CAST(SUM(CASE WHEN is_recent_strong AND is_one_word_ld THEN 1 ELSE 0 END) AS INTEGER) AS recent_strong_one_word_ld_count,
                            AVG(CASE WHEN COALESCE(prev_streak_limit_up, 0) >= 2 THEN ret_1d END) AS prev_high_board_next_ret
                        FROM _tmp_dragon_chunk
                        GROUP BY trade_date
                    ),
                    worst_stock AS (
                        SELECT trade_date, ts_code AS worst_a_kill_ts_code, name AS worst_a_kill_name
                        FROM _tmp_dragon_chunk
                        WHERE is_a_kill = TRUE
                        QUALIFY ROW_NUMBER() OVER (PARTITION BY trade_date ORDER BY dd_from_5d_high ASC, amount DESC) = 1
                    ),
                    scored AS (
                        SELECT
                            d.trade_date,
                            d.recent_strong_count,
                            d.a_kill_count,
                            CASE WHEN d.recent_strong_count > 0 THEN d.a_kill_count * 1.0 / d.recent_strong_count END AS a_kill_ratio,
                            d.a_kill_avg_dd_5d,
                            d.a_kill_median_dd_5d,
                            d.a_kill_avg_dd_10d,
                            d.a_kill_worst_dd_5d,
                            w.worst_a_kill_ts_code,
                            w.worst_a_kill_name,
                            d.recent_strong_limit_down_count,
                            d.recent_strong_one_word_ld_count,
                            mm.prev_limit_up_next_ret,
                            d.prev_high_board_next_ret,
                            mm.first_to_second_rate,
                            COALESCE(mm.max_streak, 0) AS max_streak,
                            -- Sub-score 1 (0..20): A-kill diffusion ratio among recent high-flyers (20% spread = 20 pts)
                            LEAST(20.0, GREATEST(0.0, COALESCE(CASE WHEN d.recent_strong_count > 0 THEN d.a_kill_count * 100.0 / d.recent_strong_count ELSE 0.0 END, 0.0))) AS score_akill_spread,
                            -- Sub-score 2 (0..20): Average 5d A-kill depth (-10% -> 0 pts, -25% -> 20 pts)
                            CASE
                                WHEN d.a_kill_count = 0 OR d.a_kill_avg_dd_5d IS NULL THEN 0.0
                                ELSE LEAST(20.0, GREATEST(0.0, (-d.a_kill_avg_dd_5d - 0.10) / 0.15 * 20.0))
                            END AS score_akill_depth,
                            -- Sub-score 3 (0..20): High-flyer limit-downs & one-word nuclear locks
                            LEAST(20.0, d.recent_strong_limit_down_count * 1.5 + d.recent_strong_one_word_ld_count * 2.5) AS score_nuclear_ld,
                            -- Sub-score 4 (0..20): Relay negative premium (worst of prev_limit_up_next_ret and prev_high_board_next_ret)
                            LEAST(
                                20.0,
                                GREATEST(
                                    0.0,
                                    (0.02 - LEAST(COALESCE(mm.prev_limit_up_next_ret, 0.0), COALESCE(d.prev_high_board_next_ret, COALESCE(mm.prev_limit_up_next_ret, 0.0)))) / 0.05 * 20.0
                                )
                            ) AS score_relay_loss,
                            -- Sub-score 5 (0..20): Promotion freeze & suppressed height
                            LEAST(
                                20.0,
                                GREATEST(0.0, (0.30 - COALESCE(mm.first_to_second_rate, 0.0)) / 0.25 * 14.0)
                                + CASE WHEN COALESCE(mm.max_streak, 0) <= 2 THEN 6.0 WHEN COALESCE(mm.max_streak, 0) = 3 THEN 3.0 ELSE 0.0 END
                            ) AS score_streak_freeze
                        FROM daily_ak d
                        LEFT JOIN worst_stock w ON w.trade_date = d.trade_date
                        LEFT JOIN market_metrics_daily mm ON mm.trade_date = d.trade_date
                    ),
                    final_df AS (
                        SELECT
                            s.*,
                            ROUND(s.score_akill_spread + s.score_akill_depth + s.score_nuclear_ld + s.score_relay_loss + s.score_streak_freeze, 2) AS dragon_bearish_index
                        FROM scored s
                    )
                    INSERT INTO dragon_feedback_daily
                    SELECT
                        trade_date,
                        recent_strong_count,
                        a_kill_count,
                        a_kill_ratio,
                        a_kill_avg_dd_5d,
                        a_kill_median_dd_5d,
                        a_kill_avg_dd_10d,
                        a_kill_worst_dd_5d,
                        worst_a_kill_ts_code,
                        worst_a_kill_name,
                        recent_strong_limit_down_count,
                        recent_strong_one_word_ld_count,
                        prev_limit_up_next_ret,
                        prev_high_board_next_ret,
                        first_to_second_rate,
                        max_streak,
                        ROUND(score_akill_spread, 2),
                        ROUND(score_akill_depth, 2),
                        ROUND(score_nuclear_ld, 2),
                        ROUND(score_relay_loss, 2),
                        ROUND(score_streak_freeze, 2),
                        dragon_bearish_index,
                        ROUND(100.0 - dragon_bearish_index, 2) AS dragon_bull_index,
                        CASE
                            WHEN dragon_bearish_index >= 80.0 THEN 'EXTREME_FREEZE'
                            WHEN dragon_bearish_index >= 65.0 THEN 'SEVERE_A_KILL'
                            WHEN dragon_bearish_index >= 45.0 THEN 'BEAR_PRESSURE'
                            WHEN dragon_bearish_index >= 25.0 THEN 'MILD_ROTATION'
                            ELSE 'BULL_DRAGON'
                        END AS dragon_regime,
                        CASE
                            WHEN dragon_bearish_index >= 80.0 THEN '极端冰点核按钮'
                            WHEN dragon_bearish_index >= 65.0 THEN '重度亏钱效应'
                            WHEN dragon_bearish_index >= 45.0 THEN '高位承压'
                            WHEN dragon_bearish_index >= 25.0 THEN '温和分歧'
                            ELSE '强正反馈'
                        END AS dragon_regime_cn,
                        {L3_VERSION} AS l3_version,
                        ? AS updated_at
                    FROM final_df
                    ORDER BY trade_date
                    """,
                    [updated_at],
                )

                con.execute("DROP TABLE IF EXISTS _tmp_dragon_chunk")
                con.execute("COMMIT")
            except Exception:
                con.execute("ROLLBACK")
                raise

            total_akill_rows += int(
                con.execute(
                    "SELECT COUNT(*) FROM a_kill_events_daily WHERE trade_date BETWEEN ? AND ?",
                    [c_from, c_to],
                ).fetchone()[0]
            )
            total_df_rows += int(
                con.execute(
                    "SELECT COUNT(*) FROM dragon_feedback_daily WHERE trade_date BETWEEN ? AND ?",
                    [c_from, c_to],
                ).fetchone()[0]
            )

        dist = {
            r[0]: int(r[1])
            for r in con.execute(
                "SELECT dragon_regime, COUNT(*) FROM dragon_feedback_daily GROUP BY dragon_regime ORDER BY COUNT(*) DESC"
            ).fetchall()
        }
    finally:
        con.close()

    return {
        "ok": True,
        "from_date": eff_from,
        "to_date": eff_to,
        "chunks": len(chunks),
        "dragon_feedback_rows": total_df_rows,
        "a_kill_event_rows": total_akill_rows,
        "regime_distribution": dist,
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
    }


def evaluate_dragon_feedback_empirically(
    db_path: Path,
    start_date: int = 20180101,
    end_date: int | None = None,
) -> list[dict]:
    """Verify forward T+1/T+3/T+5 market & relay outcomes grouped by dragon_regime."""
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        eff_end = int(end_date) if end_date is not None else int(
            con.execute("SELECT MAX(trade_date) FROM dragon_feedback_daily").fetchone()[0]
        )
        cur = con.execute(
            """
            WITH idx AS (
                SELECT
                    trade_date,
                    LEAD(close, 1) OVER (ORDER BY trade_date) / close - 1.0 AS hs300_fwd_1d,
                    LEAD(close, 3) OVER (ORDER BY trade_date) / close - 1.0 AS hs300_fwd_3d,
                    LEAD(close, 5) OVER (ORDER BY trade_date) / close - 1.0 AS hs300_fwd_5d
                FROM index_daily WHERE ts_code = '000300.SH'
            ),
            mm AS (
                SELECT
                    trade_date,
                    LEAD(prev_limit_up_next_ret, 1) OVER (ORDER BY trade_date) AS next_lu_ret,
                    LEAD(first_to_second_rate, 1) OVER (ORDER BY trade_date) AS next_1to2_rate,
                    LEAD(median_ret_1d, 1) OVER (ORDER BY trade_date) AS next_median_ret
                FROM market_metrics_daily
            )
            SELECT
                df.dragon_regime,
                MAX(df.dragon_regime_cn) AS dragon_regime_cn,
                COUNT(*) AS days,
                ROUND(AVG(df.dragon_bearish_index), 1) AS avg_bearish_idx,
                ROUND(AVG(df.a_kill_count), 1) AS avg_akill_cnt,
                ROUND(AVG(df.a_kill_avg_dd_5d) * 100, 2) AS avg_akill_dd5d_pct,
                ROUND(AVG(mm.next_median_ret) * 100, 3) AS next_day_median_ret_pct,
                ROUND(AVG(mm.next_lu_ret) * 100, 3) AS next_day_lu_premium_pct,
                ROUND(AVG(mm.next_1to2_rate) * 100, 2) AS next_day_1to2_rate_pct,
                ROUND(AVG(idx.hs300_fwd_5d) * 100, 3) AS hs300_fwd_5d_pct
            FROM dragon_feedback_daily df
            LEFT JOIN mm ON mm.trade_date = df.trade_date
            LEFT JOIN idx ON idx.trade_date = df.trade_date
            WHERE df.trade_date BETWEEN ? AND ?
            GROUP BY df.dragon_regime
            ORDER BY avg_bearish_idx DESC
            """,
            [start_date, eff_end],
        )
        cols = [d[0] for d in cur.description]
        return [{c: _js(v) for c, v in zip(cols, r)} for r in cur.fetchall()]
    finally:
        con.close()
