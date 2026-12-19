"""Deterministic data packet generator for the `a-share-leader` V2.2 Skill.

Directly grounds Sections 1-9 of `a-share-leader/SKILL.md` in local DuckDB L0-L3 facts:
1. Data gate (Beijing time, trade_date, CLOSE vs HISTORICAL grade, explicit missing modules)
2. Fixed 9-domain full-market scan (消费/农业/电池/科技/资源/金融/医药/军工/电力) + concept dedup audit
3. Market structure & inverted-pyramid warning
4. Multi-role leader candidates (from L3 leader_candidates_daily)
5. Complete mother-set streak promotion tracker (especially 2->3, 3->4, split by 10cm/20cm/ST)
6. Old-dragon reflow scanner (distinguishing BOARD_CONFIRMED_REFLOW vs SINGLE_STOCK_BOUNCE_ONLY)
   and non-limit-up 20cm ChiNext elastic watchlist.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import duckdb

from src.market_l3.queries import _resolve_date

CST = timezone(timedelta(hours=8))

# Fixed 9 mandatory domains required by a-share-leader V2.2 Section 2
FIXED_NINE_DOMAINS: dict[str, list[str]] = {
    "消费": ["880406.TDX", "880372.TDX", "880381.TDX", "880387.TDX", "880424.TDX", "880572.TDX"],
    "农业": ["880360.TDX", "880710.TDX", "880626.TDX", "880361.TDX", "880364.TDX"],
    "电池": ["880742.TDX", "880730.TDX", "880534.TDX", "880755.TDX"],
    "科技": ["880948.TDX", "880669.TDX", "880550.TDX", "880491.TDX", "880703.TDX", "880493.TDX"],
    "资源": ["880301.TDX", "880324.TDX", "880335.TDX", "880310.TDX", "880328.TDX", "880535.TDX"],
    "金融": ["880471.TDX", "880472.TDX", "880473.TDX", "880474.TDX"],
    "医药": ["880400.TDX", "880398.TDX", "880652.TDX", "880402.TDX"],
    "军工": ["880507.TDX", "880430.TDX", "880431.TDX", "880528.TDX"],
    "电力": ["880305.TDX", "880964.TDX", "880520.TDX", "880753.TDX"],
}


def _js(val):
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, (date, datetime)):
        return val.isoformat()
    return val


def _rows_to_dicts(cols: list[str], rows: list[tuple]) -> list[dict]:
    return [{c: _js(v) for c, v in zip(cols, r)} for r in rows]


def _classify_data_grade(trade_date: int, now_cst: datetime | None = None) -> tuple[str, str]:
    now = now_cst or datetime.now(CST)
    today_int = int(now.strftime("%Y%m%d"))
    if trade_date == today_int:
        if now.hour >= 15:
            return "CLOSE", "已核实当日收盘离线全市场数据"
        return "DELAYED", "盘中/午盘阶段读取本地日线快照"
    return "HISTORICAL", f"仅历史收盘行情（库内最新交易日 {trade_date} < 今日 {today_int}，不得冒充今日实时排行或买点）"


def _compute_streak_promotion_bucket(
    con: duckdb.DuckDBPyConnection,
    prev_date: int,
    curr_date: int,
    streak_filter_sql: str,
    bucket_name: str,
) -> dict:
    """Track EVERY stock in the T-1 mother set on day T (10cm / 20cm / ST separated)."""
    cur = con.execute(
        f"""
        WITH prev_mother AS (
            SELECT
                sf.ts_code,
                sf.symbol,
                sb.name,
                sf.board,
                sf.close AS prev_close,
                sf.streak_limit_up AS prev_streak,
                sf.amount AS prev_amount,
                sf.turnover_rate AS prev_turnover,
                COALESCE(ss_p.is_st, sb.is_st, FALSE) AS is_st,
                lp_p.first_limit_time AS prev_first_seal_time,
                lp_p.break_count AS prev_break_count
            FROM stock_factors_daily sf
            LEFT JOIN stock_basic sb ON sb.ts_code = sf.ts_code
            LEFT JOIN stock_status_snapshot ss_p ON ss_p.ts_code = sf.ts_code AND ss_p.snapshot_date = sf.trade_date
            LEFT JOIN limit_pool lp_p ON lp_p.ts_code = sf.ts_code AND lp_p.trade_date = sf.trade_date
            WHERE sf.trade_date = ?
              AND ({streak_filter_sql})
        ),
        curr_bars AS (
            SELECT
                d.ts_code,
                d.open,
                d.high,
                d.low,
                d.close,
                d.amount,
                sf.ret_1d,
                sf.gap_pct,
                sf.turnover_rate,
                sf.is_limit_up,
                sf.streak_limit_up,
                lp.first_limit_time,
                lp.last_limit_time,
                lp.break_count,
                lp.seal_amount,
                COALESCE(a.hfq_factor, 1.0) AS curr_hfq,
                COALESCE(a_p.hfq_factor, 1.0) AS prev_hfq
            FROM daily_bar d
            LEFT JOIN stock_factors_daily sf ON sf.ts_code = d.ts_code AND sf.trade_date = d.trade_date
            LEFT JOIN limit_pool lp ON lp.ts_code = d.ts_code AND lp.trade_date = d.trade_date
            LEFT JOIN adj_factor a ON a.ts_code = d.ts_code AND a.trade_date = d.trade_date
            LEFT JOIN adj_factor a_p ON a_p.ts_code = d.ts_code AND a_p.trade_date = ?
            WHERE d.trade_date = ?
        )
        SELECT
            m.ts_code,
            m.symbol,
            m.name,
            m.board,
            m.is_st,
            CASE
                WHEN m.is_st THEN 'ST'
                WHEN m.board = 'CHINEXT' THEN 'CHINEXT_20CM'
                ELSE 'MAIN_10CM'
            END AS segment,
            m.prev_streak,
            m.prev_close,
            m.prev_amount,
            m.prev_turnover,
            m.prev_first_seal_time,
            m.prev_break_count,
            c.open,
            c.high,
            c.low,
            c.close,
            c.ret_1d,
            c.gap_pct,
            c.amount,
            c.turnover_rate,
            c.is_limit_up,
            c.streak_limit_up,
            c.first_limit_time,
            c.last_limit_time,
            c.break_count,
            c.seal_amount,
            CASE
                WHEN c.ts_code IS NULL THEN 'SUSPENDED'
                WHEN c.is_limit_up = TRUE THEN 'PROMOTED'
                WHEN c.high >= ROUND(
                    (m.prev_close * (c.prev_hfq / NULLIF(c.curr_hfq, 0)))
                    * (1.0 + (CASE WHEN m.board = 'CHINEXT' AND ? >= 20200824 THEN 20.0 WHEN m.is_st THEN 5.0 ELSE 10.0 END) / 100.0),
                    2
                ) - 0.005 THEN 'BROKE_LIMIT'
                ELSE 'NOT_TOUCHED'
            END AS outcome
        FROM prev_mother m
        LEFT JOIN curr_bars c ON c.ts_code = m.ts_code
        ORDER BY
            CASE WHEN m.is_st THEN 1 ELSE 0 END,
            CASE
                WHEN c.ts_code IS NULL THEN 4
                WHEN c.is_limit_up = TRUE THEN 1
                ELSE 2
            END,
            c.ret_1d DESC NULLS LAST,
            m.prev_amount DESC NULLS LAST
        """,
        [prev_date, prev_date, curr_date, curr_date],
    )
    cols = [d[0] for d in cur.description]
    items = _rows_to_dicts(cols, cur.fetchall())

    def _agg(subset: list[dict]) -> dict:
        total = len(subset)
        promoted = sum(1 for x in subset if x["outcome"] == "PROMOTED")
        broke = sum(1 for x in subset if x["outcome"] == "BROKE_LIMIT")
        not_touched = sum(1 for x in subset if x["outcome"] == "NOT_TOUCHED")
        suspended = sum(1 for x in subset if x["outcome"] == "SUSPENDED")
        rate = round(promoted / total * 100.0, 2) if total > 0 else None
        return {
            "mother_count": total,
            "promoted_count": promoted,
            "broke_limit_count": broke,
            "not_touched_count": not_touched,
            "suspended_count": suspended,
            "promotion_ratio_str": f"{promoted}/{total}",
            "promotion_rate_pct": rate,
        }

    non_st = [x for x in items if not x["is_st"]]
    main_10 = [x for x in non_st if x["segment"] == "MAIN_10CM"]
    gem_20 = [x for x in non_st if x["segment"] == "CHINEXT_20CM"]
    st_only = [x for x in items if x["is_st"]]

    return {
        "bucket": bucket_name,
        "prev_trade_date": prev_date,
        "trade_date": curr_date,
        "non_st_summary": _agg(non_st),
        "by_segment": {
            "MAIN_10CM": _agg(main_10),
            "CHINEXT_20CM": _agg(gem_20),
            "ST": _agg(st_only),
        },
        "items": items,
    }


def build_leader_skill_packet(
    db_path: Path,
    target_date: str | None = "latest",
    now_cst: datetime | None = None,
) -> dict:
    """Build the complete deterministic review packet for `a-share-leader` V2.2."""
    db_path = Path(db_path).resolve()
    now = now_cst or datetime.now(CST)

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        eff_date = _resolve_date(con, "stock_factors_daily", target_date)
        prev_row = con.execute(
            "SELECT MAX(trade_date) FROM stock_factors_daily WHERE trade_date < ?",
            [eff_date],
        ).fetchone()
        prev_date = int(prev_row[0]) if prev_row and prev_row[0] is not None else None

        data_grade, grade_note = _classify_data_grade(eff_date, now_cst=now)
        has_pit_members = (
            con.execute(
                "SELECT COUNT(*) FROM board_member_snapshot WHERE snapshot_date = ?", [eff_date]
            ).fetchall()[0][0]
            > 0
        )
        has_limit_pool = (
            con.execute(
                "SELECT COUNT(*) FROM limit_pool WHERE trade_date = ?", [eff_date]
            ).fetchall()[0][0]
            > 0
        )

        # ---- Section 3: Market Structure + Inverted-Pyramid Warning ----
        mm_cur = con.execute("SELECT * FROM market_metrics_daily WHERE trade_date = ?", [eff_date])
        mm_rows = _rows_to_dicts([d[0] for d in mm_cur.description], mm_cur.fetchall())
        mm = mm_rows[0] if mm_rows else {}

        mc_cur = con.execute("SELECT * FROM market_cycle_daily WHERE trade_date = ?", [eff_date])
        mc_rows = _rows_to_dicts([d[0] for d in mc_cur.description], mc_cur.fetchall())
        mc = mc_rows[0] if mc_rows else {}

        # Optional Dragon Bearishness ("龙熊度") & A-Kill Plunge ("A杀幅度")
        existing_tables = {
            r[0]
            for r in con.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'"
            ).fetchall()
        }
        dragon_today: dict = {}
        top_a_kill_stocks: list[dict] = []
        if "dragon_feedback_daily" in existing_tables:
            df_cur = con.execute("SELECT * FROM dragon_feedback_daily WHERE trade_date = ?", [eff_date])
            df_rows = _rows_to_dicts([d[0] for d in df_cur.description], df_cur.fetchall())
            dragon_today = df_rows[0] if df_rows else {}
        if "a_kill_events_daily" in existing_tables:
            ak_cur = con.execute(
                """
                SELECT ts_code, symbol, name, board, close, ret_1d, amount, turnover_rate,
                       dd_from_5d_high, dd_from_10d_high, dd_from_20d_high,
                       hist_max_streak_20d, limit_down_cnt_5d, one_word_ld_cnt_5d,
                       down_limit_streak, a_kill_severity
                FROM a_kill_events_daily
                WHERE trade_date = ?
                ORDER BY dd_from_5d_high ASC, amount DESC
                LIMIT 10
                """,
                [eff_date],
            )
            top_a_kill_stocks = _rows_to_dicts([d[0] for d in ak_cur.description], ak_cur.fetchall())

        structure_warnings: list[str] = []
        if (mm.get("max_streak") or 0) >= 4 and (
            (mm.get("second_board_count") or 0) <= 2 or (mm.get("up_ratio") or 1.0) < 0.35
        ):
            structure_warnings.append("INVERTED_PYRAMID_WARNING: 高标孤立且中位/广度偏弱，严禁判为全面主升")
        if (mm.get("limit_down_count") or 0) >= 25:
            structure_warnings.append(f"HIGH_LIMIT_DOWN_PRESSURE: 跌停达 {mm.get('limit_down_count')} 家")
        if (dragon_today.get("dragon_bearish_index") or 0.0) >= 65.0:
            avg_dd = dragon_today.get("a_kill_avg_dd_5d")
            avg_dd_str = f"{avg_dd * 100:.1f}%" if avg_dd is not None else "N/A"
            structure_warnings.append(
                f"SEVERE_LOSS_EFFECT: 亏钱效应指数={dragon_today.get('dragon_bearish_index')} "
                f"({dragon_today.get('dragon_regime_cn')}), A杀={dragon_today.get('a_kill_count')}家, "
                f"平均5日A杀幅度={avg_dd_str}"
            )

        # ---- Section 2: Fixed 9-Domain Scan (NEVER omit 消费/农业/电池/科技/资源/金融/医药/军工/电力!) ----
        all_domain_ids = [bid for bids in FIXED_NINE_DOMAINS.values() for bid in bids]
        bf_cur = con.execute(
            """
            SELECT
                bf.board_id, bf.board_name, bf.board_type, bf.ret_1d, bf.ret_5d, bf.ret_20d,
                bf.amount, bf.amount_ratio_5d, bf.strength_rank_5d, bf.rank_change_5d, bf.pct_rank_5d,
                bs.board_state, bs.board_state_cn,
                bb.member_count, bb.active_member_count, bb.up_ratio, bb.limit_up_count,
                bb.median_ret_1d, bb.leader_ts_code, sb.name AS leader_name, bb.leader_ret_1d
            FROM board_factors_daily bf
            LEFT JOIN board_state_daily bs ON bs.trade_date = bf.trade_date AND bs.board_id = bf.board_id
            LEFT JOIN board_breadth_daily bb ON bb.trade_date = bf.trade_date AND bb.board_id = bf.board_id
            LEFT JOIN stock_basic sb ON sb.ts_code = bb.leader_ts_code
            WHERE bf.trade_date = ? AND bf.board_id IN (SELECT UNNEST(?))
            """,
            [eff_date, all_domain_ids],
        )
        bf_by_id = {r["board_id"]: r for r in _rows_to_dicts([d[0] for d in bf_cur.description], bf_cur.fetchall())}

        # Backbone stock (highest amount member) per domain board when PIT snapshot exists
        backbone_by_board: dict[str, dict] = {}
        if has_pit_members:
            bk_cur = con.execute(
                """
                SELECT bm.board_id, bm.ts_code, sb.name, sf.ret_1d, sf.amount, sf.float_mv
                FROM board_member_snapshot bm
                JOIN stock_factors_daily sf ON sf.trade_date = bm.snapshot_date AND sf.ts_code = bm.ts_code
                LEFT JOIN stock_basic sb ON sb.ts_code = bm.ts_code
                WHERE bm.snapshot_date = ? AND bm.board_id IN (SELECT UNNEST(?))
                QUALIFY ROW_NUMBER() OVER (PARTITION BY bm.board_id ORDER BY sf.amount DESC NULLS LAST) = 1
                """,
                [eff_date, all_domain_ids],
            )
            for row in _rows_to_dicts([d[0] for d in bk_cur.description], bk_cur.fetchall()):
                backbone_by_board[row["board_id"]] = row

        fixed_domains: list[dict] = []
        for domain_name, bid_list in FIXED_NINE_DOMAINS.items():
            sub_boards = []
            for bid in bid_list:
                info = bf_by_id.get(bid)
                if info is not None:
                    enriched = dict(info)
                    enriched["backbone_stock"] = backbone_by_board.get(bid)
                    sub_boards.append(enriched)
            sub_boards.sort(key=lambda x: (x.get("ret_5d") if x.get("ret_5d") is not None else -999.0), reverse=True)
            best = sub_boards[0] if sub_boards else None
            fixed_domains.append(
                {
                    "domain": domain_name,
                    "covered": best is not None,
                    "lead_sub_board": best,
                    "sub_boards_count": len(sub_boards),
                    "sub_boards": sub_boards,
                }
            )

        # Emerging / top active concepts + deduplication across overlapping concepts
        em_cur = con.execute(
            """
            SELECT
                bf.board_id, bf.board_name, bf.ret_1d, bf.ret_5d, bf.ret_20d,
                bf.amount_ratio_5d, bf.strength_rank_5d, bf.rank_change_5d,
                bs.board_state, bs.board_state_cn,
                bb.up_ratio, bb.limit_up_count, bb.leader_ts_code, sb.name AS leader_name
            FROM board_factors_daily bf
            LEFT JOIN board_state_daily bs ON bs.trade_date = bf.trade_date AND bs.board_id = bf.board_id
            LEFT JOIN board_breadth_daily bb ON bb.trade_date = bf.trade_date AND bb.board_id = bf.board_id
            LEFT JOIN stock_basic sb ON sb.ts_code = bb.leader_ts_code
            WHERE bf.trade_date = ? AND bf.board_type = 'concept'
              AND bs.board_state IN ('MAIN_LINE', 'LAUNCH', 'REFLOW')
            ORDER BY
                CASE bs.board_state WHEN 'LAUNCH' THEN 1 WHEN 'REFLOW' THEN 2 ELSE 3 END,
                bf.ret_5d DESC NULLS LAST
            LIMIT 12
            """,
            [eff_date],
        )
        emerging_concepts = _rows_to_dicts([d[0] for d in em_cur.description], em_cur.fetchall())

        concept_dedup_audit: dict = {"has_pit_members": has_pit_members}
        if has_pit_members and emerging_concepts:
            top_cids = [c["board_id"] for c in emerging_concepts[:10]]
            dedup_row = con.execute(
                """
                SELECT
                    COUNT(*) AS raw_member_links,
                    COUNT(DISTINCT bm.ts_code) AS unique_stocks,
                    SUM(CASE WHEN sf.is_limit_up THEN 1 ELSE 0 END) AS raw_limit_up_sum,
                    COUNT(DISTINCT CASE WHEN sf.is_limit_up THEN bm.ts_code END) AS unique_limit_up_stocks
                FROM board_member_snapshot bm
                JOIN stock_factors_daily sf ON sf.trade_date = bm.snapshot_date AND sf.ts_code = bm.ts_code
                WHERE bm.snapshot_date = ? AND bm.board_id IN (SELECT UNNEST(?))
                """,
                [eff_date, top_cids],
            ).fetchone()
            raw_lu = int(dedup_row[2] or 0)
            uniq_lu = int(dedup_row[3] or 0)
            concept_dedup_audit.update(
                {
                    "boards_checked": len(top_cids),
                    "raw_member_links": int(dedup_row[0] or 0),
                    "unique_stocks": int(dedup_row[1] or 0),
                    "raw_limit_up_sum": raw_lu,
                    "unique_limit_up_stocks": uniq_lu,
                    "overlap_inflation_ratio": round(raw_lu / uniq_lu, 2) if uniq_lu > 0 else 1.0,
                }
            )

        # ---- Section 4: L3 Multi-role Leader Candidates ----
        ld_cur = con.execute(
            """
            SELECT * FROM leader_candidates_daily
            WHERE trade_date = ?
            ORDER BY leader_role, role_rank
            """,
            [eff_date],
        )
        leader_rows = _rows_to_dicts([d[0] for d in ld_cur.description], ld_cur.fetchall())
        leaders_by_role: dict[str, list[dict]] = {}
        for item in leader_rows:
            leaders_by_role.setdefault(item["leader_role"], []).append(item)

        # ---- Section 5: Complete Mother-Set Streak Promotion Audits ----
        streak_audits: dict = {}
        if prev_date is not None:
            streak_audits["two_to_three"] = _compute_streak_promotion_bucket(
                con, prev_date, eff_date, "sf.streak_limit_up = 2", "two_to_three"
            )
            streak_audits["three_plus"] = _compute_streak_promotion_bucket(
                con, prev_date, eff_date, "sf.streak_limit_up >= 3", "three_plus"
            )
            streak_audits["one_to_two"] = _compute_streak_promotion_bucket(
                con, prev_date, eff_date, "sf.streak_limit_up = 1", "one_to_two"
            )

        # ---- Section 6A: Old-Dragon Reflow Scanner (distinguishes single-stock bounce vs board resonance) ----
        lookback_45_row = con.execute(
            """
            SELECT MIN(trade_date) FROM (
                SELECT DISTINCT trade_date FROM stock_factors_daily
                WHERE trade_date < ? ORDER BY trade_date DESC LIMIT 45
            )
            """,
            [eff_date],
        ).fetchone()
        lookback_5_row = con.execute(
            """
            SELECT MIN(trade_date) FROM (
                SELECT DISTINCT trade_date FROM stock_factors_daily
                WHERE trade_date < ? ORDER BY trade_date DESC LIMIT 5
            )
            """,
            [eff_date],
        ).fetchone()
        lb45 = int(lookback_45_row[0]) if lookback_45_row and lookback_45_row[0] else eff_date
        lb5 = int(lookback_5_row[0]) if lookback_5_row and lookback_5_row[0] else eff_date

        od_cur = con.execute(
            """
            WITH past_dragons AS (
                SELECT
                    ts_code,
                    MAX(streak_limit_up) AS hist_max_streak,
                    SUM(CASE WHEN is_limit_up THEN 1 ELSE 0 END) AS hist_lu_count,
                    MAX(CASE WHEN is_limit_up THEN trade_date END) AS last_lu_date
                FROM stock_factors_daily
                WHERE trade_date BETWEEN ? AND ?
                  AND trade_date < ?
                GROUP BY ts_code
                HAVING MAX(streak_limit_up) >= 3 OR SUM(CASE WHEN is_limit_up THEN 1 ELSE 0 END) >= 4
            ),
            today_cand AS (
                SELECT
                    sf.ts_code, sf.symbol, sb.name, sf.board, sf.close, sf.ret_1d, sf.ret_5d,
                    sf.amount, sf.vol_ratio_5d, sf.turnover_rate, sf.float_mv,
                    sf.above_ma20, sf.drawdown_from_60d_high, sf.is_limit_up, sf.streak_limit_up,
                    pd.hist_max_streak, pd.hist_lu_count, pd.last_lu_date
                FROM past_dragons pd
                JOIN stock_factors_daily sf ON sf.ts_code = pd.ts_code AND sf.trade_date = ?
                LEFT JOIN stock_basic sb ON sb.ts_code = sf.ts_code
                LEFT JOIN stock_status_snapshot ss ON ss.ts_code = sf.ts_code AND ss.snapshot_date = sf.trade_date
                WHERE COALESCE(ss.is_st, sb.is_st, FALSE) = FALSE
                  AND sf.streak_limit_up <= 2
                  AND sf.ret_1d >= 0.03
                  AND COALESCE(sf.vol_ratio_5d, 0) >= 1.15
                  AND sf.amount >= 3e8
            ),
            stock_best_board AS (
                SELECT
                    bm.ts_code,
                    bm.board_id,
                    bb.name AS board_name,
                    bf.ret_1d AS board_ret_1d,
                    br.up_ratio AS board_up_ratio,
                    br.limit_up_count AS board_lu_count
                FROM board_member_snapshot bm
                JOIN board_basic bb ON bb.board_id = bm.board_id
                LEFT JOIN board_factors_daily bf ON bf.trade_date = bm.snapshot_date AND bf.board_id = bm.board_id
                LEFT JOIN board_breadth_daily br ON br.trade_date = bm.snapshot_date AND br.board_id = bm.board_id
                WHERE bm.snapshot_date = ?
                  AND bb.board_type IN ('industry', 'concept')
                QUALIFY ROW_NUMBER() OVER (PARTITION BY bm.ts_code ORDER BY bf.ret_1d DESC NULLS LAST) = 1
            )
            SELECT
                t.*,
                sbb.board_id AS primary_board_id,
                sbb.board_name AS primary_board_name,
                sbb.board_ret_1d,
                sbb.board_up_ratio,
                sbb.board_lu_count,
                CASE
                    WHEN sbb.board_id IS NULL THEN 'NO_PIT_BOARD_DATA'
                    WHEN COALESCE(sbb.board_ret_1d, 0) >= 0.01 AND COALESCE(sbb.board_up_ratio, 0) >= 0.50
                    THEN 'BOARD_CONFIRMED_REFLOW'
                    ELSE 'SINGLE_STOCK_BOUNCE_ONLY'
                END AS reflow_classification
            FROM today_cand t
            LEFT JOIN stock_best_board sbb ON sbb.ts_code = t.ts_code
            ORDER BY
                CASE
                    WHEN COALESCE(sbb.board_ret_1d, 0) >= 0.01 AND COALESCE(sbb.board_up_ratio, 0) >= 0.50 THEN 1
                    ELSE 2
                END,
                t.ret_1d DESC,
                t.amount DESC
            LIMIT 20
            """,
            [lb45, lb5, eff_date, eff_date, eff_date],
        )
        old_dragon_reflow = _rows_to_dicts([d[0] for d in od_cur.description], od_cur.fetchall())

        # ---- Section 6B: Non-limit-up 20cm ChiNext Elastic Watchlist ----
        gem_cur = con.execute(
            """
            SELECT
                sf.ts_code, sf.symbol, sb.name, sf.close, sf.ret_1d, sf.ret_5d, sf.ret_20d,
                sf.ret_20d_pct_rank, sf.amount, sf.vol_ratio_5d, sf.turnover_rate,
                sf.float_mv, sf.limit_up_cnt_20d, sf.above_ma20, sf.breakout_20d
            FROM stock_factors_daily sf
            LEFT JOIN stock_basic sb ON sb.ts_code = sf.ts_code
            LEFT JOIN stock_status_snapshot ss ON ss.ts_code = sf.ts_code AND ss.snapshot_date = sf.trade_date
            WHERE sf.trade_date = ?
              AND sf.board = 'CHINEXT'
              AND sf.is_limit_up = FALSE
              AND COALESCE(ss.is_st, sb.is_st, FALSE) = FALSE
              AND sf.ret_1d >= 0.04
              AND COALESCE(sf.vol_ratio_5d, 0) >= 1.3
              AND COALESCE(sf.ret_20d_pct_rank, 0) >= 0.70
              AND sf.amount >= 3e8
              AND COALESCE(sf.float_mv, 0) BETWEEN 1.5e9 AND 4e10
            ORDER BY sf.ret_1d DESC, sf.amount DESC
            LIMIT 15
            """,
            [eff_date],
        )
        gem_elastic = _rows_to_dicts([d[0] for d in gem_cur.description], gem_cur.fetchall())
    finally:
        con.close()

    missing_modules: list[str] = [
        "intraday_tick_and_auction: 本地库为日线底座，不含盘中分时高低点与竞价明细，如需盘中复核请补充实时数据源",
        "policy_and_announcements: 本地库尚未接入公告/政策/新闻事件表，政策预期差与减持/监管风险需联网交叉核验",
    ]
    if not has_pit_members:
        missing_modules.append(f"board_member_snapshot: {eff_date} 无点时成分快照，板块广度与板块内去重/共振回流留空")
    if not has_limit_pool:
        missing_modules.append(f"limit_pool: {eff_date} 无官方涨停池快照，首封/末封时间与封单额留空")

    return {
        "skill": "a-share-leader",
        "skill_version": "2.2",
        "data_gate": {
            "generated_at_cst": now.strftime("%Y-%m-%d %H:%M:%S+08:00"),
            "trade_date": eff_date,
            "prev_trade_date": prev_date,
            "data_grade": data_grade,
            "grade_note": grade_note,
            "market_scope": "SH_MAIN + SZ_MAIN + CHINEXT (default excludes 688/689 STAR and BJ)",
            "has_pit_board_members": has_pit_members,
            "has_limit_pool": has_limit_pool,
            "missing_modules": missing_modules,
        },
        "market_structure": {
            "cycle": mc,
            "metrics": mm,
            "structure_warnings": structure_warnings,
        },
        "dragon_feedback": {
            "available": bool(dragon_today),
            "today_metrics": dragon_today,
            "top_a_kill_stocks": top_a_kill_stocks,
        },
        "fixed_nine_domains": fixed_domains,
        "emerging_concepts": emerging_concepts,
        "concept_dedup_audit": concept_dedup_audit,
        "leaders_by_role": leaders_by_role,
        "streak_promotion_audit": streak_audits,
        "old_dragon_reflow": old_dragon_reflow,
        "gem_elastic_watchlist": gem_elastic,
    }
