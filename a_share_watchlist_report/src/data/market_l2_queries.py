"""Read-only L2 quantitative query functions for CLI and AI research workflows."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import duckdb


ALLOWED_SCAN_SORTS: dict[str, str] = {
    "ret_1d": "sf.ret_1d DESC NULLS LAST",
    "ret_3d": "sf.ret_3d DESC NULLS LAST",
    "ret_5d": "sf.ret_5d DESC NULLS LAST",
    "ret_10d": "sf.ret_10d DESC NULLS LAST",
    "ret_20d": "sf.ret_20d DESC NULLS LAST",
    "ret_60d": "sf.ret_60d DESC NULLS LAST",
    "rs_vs_hs300_20d": "sf.rs_vs_hs300_20d DESC NULLS LAST",
    "amount": "sf.amount DESC NULLS LAST",
    "vol_ratio_5d": "sf.vol_ratio_5d DESC NULLS LAST",
    "turnover_rate": "sf.turnover_rate DESC NULLS LAST",
    "streak_limit_up": "sf.streak_limit_up DESC, sf.amount DESC NULLS LAST",
}


def _json_safe(val):
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, (date, datetime)):
        return val.isoformat()
    return val


def _rows_to_dicts(cols: list[str], rows: list[tuple]) -> list[dict]:
    return [{col: _json_safe(val) for col, val in zip(cols, row)} for row in rows]


def _resolve_target_date(con: duckdb.DuckDBPyConnection, table: str, raw_date: str | int | None) -> int:
    if raw_date is None or str(raw_date).strip().lower() == "latest":
        row = con.execute(f'SELECT MAX(trade_date) FROM "{table}"').fetchone()
        if not row or row[0] is None:
            raise LookupError(f"No data available in {table}")
        return int(row[0])
    text = str(raw_date).strip().replace("-", "")
    if not text.isdigit() or len(text) != 8:
        raise ValueError(f"Invalid date '{raw_date}': expected YYYYMMDD or 'latest'")
    dt = int(text)
    # Snap to nearest available date <= dt if exact date is non-trading, or raise if before history
    row = con.execute(f'SELECT MAX(trade_date) FROM "{table}" WHERE trade_date <= ?', [dt]).fetchone()
    if not row or row[0] is None:
        raise LookupError(f"No rows in {table} on or before {dt}")
    return int(row[0])


def _get_calc_version(con: duckdb.DuckDBPyConnection) -> int | None:
    row = con.execute("SELECT MAX(version) FROM factor_metadata").fetchone()
    return int(row[0]) if row and row[0] is not None else None


def query_stock_factors(
    db_path: Path,
    query: str,
    days: int = 20,
    target_date: str | None = "latest",
) -> dict:
    token = query.strip().upper()
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        if "." in token:
            sb = con.execute(
                "SELECT ts_code, symbol, name, board, list_status FROM stock_basic WHERE ts_code = ?",
                [token],
            ).fetchone()
        else:
            sym = token.zfill(6) if token.isdigit() else token
            sb = con.execute(
                "SELECT ts_code, symbol, name, board, list_status FROM stock_basic WHERE symbol = ? OR name = ? LIMIT 1",
                [sym, query.strip()],
            ).fetchone()
        if sb is None:
            raise LookupError(f"Stock not found: {query}")

        ts_code = sb[0]
        eff_date = _resolve_target_date(con, "stock_factors_daily", target_date)
        cur = con.execute(
            """
            SELECT *
            FROM stock_factors_daily
            WHERE ts_code = ? AND trade_date <= ?
            ORDER BY trade_date DESC
            LIMIT ?
            """,
            [ts_code, eff_date, max(1, min(int(days), 250))],
        )
        cols = [d[0] for d in cur.description]
        rows = _rows_to_dicts(cols, list(reversed(cur.fetchall())))
        calc_ver = _get_calc_version(con)
        dict_cur = con.execute(
            "SELECT factor_id, name, unit, lookback_days, null_policy, point_in_time_policy FROM factor_metadata WHERE table_name='stock_factors_daily' ORDER BY factor_id"
        )
        dict_cols = [d[0] for d in dict_cur.description]
        factor_defs = _rows_to_dicts(dict_cols, dict_cur.fetchall())
    finally:
        con.close()

    return {
        "as_of_date": eff_date,
        "calc_version": calc_ver,
        "stock": {
            "ts_code": sb[0],
            "symbol": sb[1],
            "name": sb[2],
            "board": sb[3],
            "list_status": sb[4],
        },
        "rows_returned": len(rows),
        "latest": rows[-1] if rows else None,
        "history": rows,
        "factor_dictionary": factor_defs,
    }


def query_market_scan(
    db_path: Path,
    target_date: str | None = "latest",
    board: str = "all",
    min_amount: float = 0.0,
    min_ret_20d: float | None = None,
    above_ma20_only: bool = False,
    breakout_20d_only: bool = False,
    exclude_st: bool = True,
    sort_by: str = "ret_20d",
    limit: int = 30,
) -> dict:
    if sort_by not in ALLOWED_SCAN_SORTS:
        raise ValueError(f"Unsupported sort '{sort_by}'. Allowed: {', '.join(ALLOWED_SCAN_SORTS)}")

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        eff_date = _resolve_target_date(con, "stock_factors_daily", target_date)
        calc_ver = _get_calc_version(con)

        clauses = ["sf.trade_date = ?"]
        params: list = [eff_date]
        if board != "all":
            clauses.append("sf.board = ?")
            params.append(board.upper())
        if min_amount > 0:
            clauses.append("sf.amount >= ?")
            params.append(float(min_amount))
        if min_ret_20d is not None:
            clauses.append("sf.ret_20d >= ?")
            params.append(float(min_ret_20d))
        if above_ma20_only:
            clauses.append("sf.above_ma20 = TRUE")
        if breakout_20d_only:
            clauses.append("sf.breakout_20d = TRUE")
        if exclude_st:
            clauses.append("COALESCE(ss.is_st, sb.is_st, FALSE) = FALSE")

        where_sql = " AND ".join(clauses)
        order_sql = ALLOWED_SCAN_SORTS[sort_by]

        total_matched = int(
            con.execute(
                f"""
                SELECT COUNT(*)
                FROM stock_factors_daily sf
                LEFT JOIN stock_basic sb ON sb.ts_code = sf.ts_code
                LEFT JOIN stock_status_snapshot ss ON ss.ts_code = sf.ts_code AND ss.snapshot_date = sf.trade_date
                WHERE {where_sql}
                """,
                params,
            ).fetchone()[0]
        )

        cur = con.execute(
            f"""
            SELECT
                sf.ts_code,
                sb.name,
                sf.board,
                sf.close,
                sf.ret_1d,
                sf.ret_5d,
                sf.ret_20d,
                sf.rs_vs_hs300_20d,
                sf.ret_20d_pct_rank,
                sf.amount,
                sf.vol_ratio_5d,
                sf.turnover_rate,
                sf.float_mv,
                sf.above_ma20,
                sf.breakout_20d,
                sf.drawdown_from_20d_high,
                sf.is_limit_up,
                sf.streak_limit_up,
                sf.limit_up_cnt_20d
            FROM stock_factors_daily sf
            LEFT JOIN stock_basic sb ON sb.ts_code = sf.ts_code
            LEFT JOIN stock_status_snapshot ss ON ss.ts_code = sf.ts_code AND ss.snapshot_date = sf.trade_date
            WHERE {where_sql}
            ORDER BY {order_sql}
            LIMIT ?
            """,
            [*params, max(1, min(int(limit), 200))],
        )
        cols = [d[0] for d in cur.description]
        items = _rows_to_dicts(cols, cur.fetchall())
    finally:
        con.close()

    return {
        "trade_date": eff_date,
        "calc_version": calc_ver,
        "filters": {
            "board": board,
            "min_amount": min_amount,
            "min_ret_20d": min_ret_20d,
            "above_ma20_only": above_ma20_only,
            "breakout_20d_only": breakout_20d_only,
            "exclude_st": exclude_st,
            "sort_by": sort_by,
        },
        "total_matched": total_matched,
        "rows_returned": len(items),
        "items": items,
    }


def query_market_sentiment(
    db_path: Path,
    days: int = 20,
    target_date: str | None = "latest",
) -> dict:
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        eff_date = _resolve_target_date(con, "market_metrics_daily", target_date)
        calc_ver = _get_calc_version(con)
        cur = con.execute(
            """
            SELECT *
            FROM market_metrics_daily
            WHERE trade_date <= ?
            ORDER BY trade_date DESC
            LIMIT ?
            """,
            [eff_date, max(1, min(int(days), 250))],
        )
        cols = [d[0] for d in cur.description]
        series = _rows_to_dicts(cols, list(reversed(cur.fetchall())))
    finally:
        con.close()

    return {
        "as_of_date": eff_date,
        "calc_version": calc_ver,
        "days_returned": len(series),
        "latest": series[-1] if series else None,
        "series": series,
    }


def query_board_rotation(
    db_path: Path,
    board_type: str = "industry",
    days: int = 10,
    target_date: str | None = "latest",
    top: int = 20,
) -> dict:
    valid_types = ("industry", "sub_industry", "concept", "style", "region")
    if board_type not in valid_types:
        raise ValueError(f"Unsupported board_type '{board_type}'. Allowed: {', '.join(valid_types)}")

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        eff_date = _resolve_target_date(con, "board_factors_daily", target_date)
        calc_ver = _get_calc_version(con)
        has_breadth = (
            con.execute(
                "SELECT COUNT(*) FROM board_breadth_daily WHERE trade_date = ? AND board_type = ?",
                [eff_date, board_type],
            ).fetchone()[0]
            > 0
        )

        # Latest day top boards by 5d strength + acceleration (rank_change_5d)
        cur = con.execute(
            """
            SELECT
                bf.board_id,
                bf.board_name,
                bf.board_type,
                bf.close,
                bf.amount,
                bf.amount_ratio_5d,
                bf.ret_1d,
                bf.ret_3d,
                bf.ret_5d,
                bf.ret_10d,
                bf.ret_20d,
                bf.rs_vs_hs300_5d,
                bf.rs_vs_hs300_20d,
                bf.strength_rank_5d,
                bf.strength_rank_20d,
                bf.rank_change_5d,
                bf.pct_rank_5d,
                bf.pct_rank_20d,
                bb.member_count,
                bb.active_member_count,
                bb.up_ratio,
                bb.limit_up_count,
                bb.limit_up_ratio,
                bb.median_ret_1d,
                bb.breakout_20d_ratio,
                bb.top3_amount_concentration,
                bb.max_streak_limit_up,
                bb.leader_ts_code,
                bb.leader_ret_1d
            FROM board_factors_daily bf
            LEFT JOIN board_breadth_daily bb
                ON bb.trade_date = bf.trade_date AND bb.board_id = bf.board_id
            WHERE bf.trade_date = ? AND bf.board_type = ?
            ORDER BY bf.strength_rank_5d ASC NULLS LAST
            LIMIT ?
            """,
            [eff_date, board_type, max(1, min(int(top), 100))],
        )
        cols = [d[0] for d in cur.description]
        top_boards = _rows_to_dicts(cols, cur.fetchall())

        # Fastest accelerating boards (rank_change_5d DESC)
        acc_cur = con.execute(
            """
            SELECT
                bf.board_id, bf.board_name, bf.ret_1d, bf.ret_5d, bf.ret_20d,
                bf.amount_ratio_5d, bf.strength_rank_5d, bf.rank_change_5d, bf.pct_rank_5d,
                bb.up_ratio, bb.limit_up_count
            FROM board_factors_daily bf
            LEFT JOIN board_breadth_daily bb
                ON bb.trade_date = bf.trade_date AND bb.board_id = bf.board_id
            WHERE bf.trade_date = ? AND bf.board_type = ? AND bf.rank_change_5d IS NOT NULL
            ORDER BY bf.rank_change_5d DESC, bf.ret_5d DESC
            LIMIT ?
            """,
            [eff_date, board_type, min(15, max(1, int(top)))],
        )
        acc_cols = [d[0] for d in acc_cur.description]
        accelerating = _rows_to_dicts(acc_cols, acc_cur.fetchall())

        # N-day trajectory for the top boards (rotation heatmap matrix)
        top_ids = [b["board_id"] for b in top_boards[:10]]
        trajectory: list[dict] = []
        if top_ids:
            dates_rows = con.execute(
                """
                SELECT DISTINCT trade_date FROM board_factors_daily
                WHERE trade_date <= ?
                ORDER BY trade_date DESC
                LIMIT ?
                """,
                [eff_date, max(1, min(int(days), 60))],
            ).fetchall()
            win_dates = sorted(int(r[0]) for r in dates_rows)
            if win_dates:
                tcur = con.execute(
                    """
                    SELECT trade_date, board_id, board_name, ret_1d, ret_5d, strength_rank_5d, pct_rank_5d
                    FROM board_factors_daily
                    WHERE trade_date BETWEEN ? AND ?
                      AND board_id IN (SELECT UNNEST(?))
                    ORDER BY board_id, trade_date
                    """,
                    [win_dates[0], win_dates[-1], top_ids],
                )
                tcols = [d[0] for d in tcur.description]
                trajectory = _rows_to_dicts(tcols, tcur.fetchall())
    finally:
        con.close()

    missing_info = []
    if not has_breadth:
        missing_info.append(
            f"No point-in-time board_member_snapshot for {eff_date}; member-level breadth fields are NULL (never backfilled)."
        )

    return {
        "trade_date": eff_date,
        "board_type": board_type,
        "calc_version": calc_ver,
        "has_member_breadth": has_breadth,
        "missing_info": missing_info,
        "top_strength_5d": top_boards,
        "top_accelerating_5d": accelerating,
        "trajectory_top10": trajectory,
    }


def query_limit_ladder(
    db_path: Path,
    target_date: str | None = "latest",
    min_streak: int = 1,
    exclude_st: bool = False,
    limit: int = 100,
) -> dict:
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        eff_date = _resolve_target_date(con, "limit_ladder_daily", target_date)
        calc_ver = _get_calc_version(con)
        clauses = ["trade_date = ?", "streak_count >= ?"]
        params: list = [eff_date, int(min_streak)]
        if exclude_st:
            clauses.append("COALESCE(is_st_observed, FALSE) = FALSE")

        where_sql = " AND ".join(clauses)
        cur = con.execute(
            f"""
            SELECT *
            FROM limit_ladder_daily
            WHERE {where_sql}
            ORDER BY streak_count DESC, amount DESC NULLS LAST
            LIMIT ?
            """,
            [*params, max(1, min(int(limit), 500))],
        )
        cols = [d[0] for d in cur.description]
        items = _rows_to_dicts(cols, cur.fetchall())

        tier_rows = con.execute(
            f"""
            SELECT streak_count, COUNT(*) AS cnt
            FROM limit_ladder_daily
            WHERE {where_sql}
            GROUP BY streak_count
            ORDER BY streak_count DESC
            """,
            params,
        ).fetchall()
        tiers = {str(r[0]): int(r[1]) for r in tier_rows}
        has_pool = any(item.get("in_limit_pool") for item in items)
        is_hist_approx = any(item.get("is_historical_st_approx") for item in items)
    finally:
        con.close()

    missing_info = []
    if not has_pool:
        missing_info.append(
            f"No official EastMoney limit_pool snapshot for {eff_date}; seal_amount/first_limit_time/break_count are NULL."
        )
    if is_hist_approx:
        missing_info.append(
            f"Date {eff_date} precedes first stock_status_snapshot; historical ST flags are approximated as non-ST."
        )

    return {
        "trade_date": eff_date,
        "calc_version": calc_ver,
        "min_streak": min_streak,
        "exclude_st": exclude_st,
        "has_limit_pool_snapshot": has_pool,
        "is_historical_st_approx": is_hist_approx,
        "missing_info": missing_info,
        "streak_tiers": tiers,
        "rows_returned": len(items),
        "items": items,
    }


def query_daily_review(
    db_path: Path,
    target_date: str | None = "latest",
) -> dict:
    """Assemble a deterministic daily review packet combining L2 sentiment, rotation, ladder, and liquidity leaders."""
    sentiment = query_market_sentiment(db_path, days=5, target_date=target_date)
    eff_date = sentiment["as_of_date"]
    industry_rot = query_board_rotation(db_path, board_type="industry", days=5, target_date=str(eff_date), top=10)
    concept_rot = query_board_rotation(db_path, board_type="concept", days=5, target_date=str(eff_date), top=10)
    ladder = query_limit_ladder(db_path, target_date=str(eff_date), min_streak=1, exclude_st=True, limit=60)
    amount_leaders = query_market_scan(
        db_path, target_date=str(eff_date), sort_by="amount", exclude_st=True, limit=15
    )
    breakout_leaders = query_market_scan(
        db_path,
        target_date=str(eff_date),
        min_amount=5e8,
        breakout_20d_only=True,
        sort_by="ret_20d",
        exclude_st=True,
        limit=15,
    )

    missing_info = list(
        dict.fromkeys(industry_rot["missing_info"] + concept_rot["missing_info"] + ladder["missing_info"])
    )
    return {
        "trade_date": eff_date,
        "calc_version": sentiment["calc_version"],
        "coverage": {
            "market_scope": "SH_MAIN + SZ_MAIN + CHINEXT (excludes 688/689 STAR and BJ)",
            "has_board_member_breadth": industry_rot["has_member_breadth"],
            "has_limit_pool_snapshot": ladder["has_limit_pool_snapshot"],
            "is_historical_st_approx": ladder["is_historical_st_approx"],
        },
        "missing_info": missing_info,
        "market_sentiment": sentiment["latest"],
        "sentiment_recent_5d": sentiment["series"],
        "industry_top10": industry_rot["top_strength_5d"],
        "industry_accelerating": industry_rot["top_accelerating_5d"][:8],
        "concept_top10": concept_rot["top_strength_5d"],
        "concept_accelerating": concept_rot["top_accelerating_5d"][:8],
        "limit_ladder": {
            "streak_tiers": ladder["streak_tiers"],
            "count": ladder["rows_returned"],
            "top_items": ladder["items"][:25],
        },
        "top_amount_stocks": amount_leaders["items"],
        "top_breakout_20d_stocks": breakout_leaders["items"],
    }
