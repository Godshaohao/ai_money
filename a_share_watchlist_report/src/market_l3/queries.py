"""Read-only L3 query helpers for CLI and AI research workflows."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import duckdb

from src.market_l3.backtest_engine import STRATEGIES, run_constrained_backtest
from src.market_l3.board_rotation import evaluate_board_states_empirically
from src.market_l3.dragon_feedback import evaluate_dragon_feedback_empirically
from src.market_l3.leader_candidates import LEADER_ROLES
from src.market_l3.market_cycle import evaluate_market_cycles_empirically


def _json_safe(val):
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, (date, datetime)):
        return val.isoformat()
    return val


def _rows_to_dicts(cols: list[str], rows: list[tuple]) -> list[dict]:
    return [{col: _json_safe(val) for col, val in zip(cols, row)} for row in rows]


def _resolve_date(con: duckdb.DuckDBPyConnection, table: str, raw_date: str | int | None) -> int:
    if raw_date is None or str(raw_date).strip().lower() == "latest":
        row = con.execute(f'SELECT MAX(trade_date) FROM "{table}"').fetchone()
        if not row or row[0] is None:
            raise LookupError(f"No data in {table}")
        return int(row[0])
    s = str(raw_date).strip().replace("-", "")
    if not s.isdigit() or len(s) != 8:
        raise ValueError(f"Invalid date '{raw_date}': expected YYYYMMDD or 'latest'")
    dt = int(s)
    row = con.execute(f'SELECT MAX(trade_date) FROM "{table}" WHERE trade_date <= ?', [dt]).fetchone()
    if not row or row[0] is None:
        raise LookupError(f"No rows in {table} on or before {dt}")
    return int(row[0])


def query_market_cycle(
    db_path: Path,
    days: int = 20,
    target_date: str | None = "latest",
    include_empirical: bool = False,
) -> dict:
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        eff_date = _resolve_date(con, "market_cycle_daily", target_date)
        cur = con.execute(
            """
            SELECT * FROM market_cycle_daily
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

    out: dict = {
        "as_of_date": eff_date,
        "days_returned": len(series),
        "latest": series[-1] if series else None,
        "series": series,
    }
    if include_empirical:
        out["empirical_validation_2018_now"] = evaluate_market_cycles_empirically(db_path, start_date=20180101, end_date=eff_date)
    return out


def query_board_states(
    db_path: Path,
    board_type: str = "industry",
    state: str = "all",
    target_date: str | None = "latest",
    limit: int = 40,
    include_empirical: bool = False,
) -> dict:
    valid_states = ("all", "MAIN_LINE", "LAUNCH", "REFLOW", "FADING", "NEUTRAL")
    if state not in valid_states:
        raise ValueError(f"Invalid state '{state}'. Allowed: {', '.join(valid_states)}")

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        eff_date = _resolve_date(con, "board_state_daily", target_date)
        clauses = ["trade_date = ?", "board_type = ?"]
        params: list = [eff_date, board_type]
        if state != "all":
            clauses.append("board_state = ?")
            params.append(state)
        else:
            clauses.append("board_state != 'NEUTRAL'")
        where_sql = " AND ".join(clauses)

        cur = con.execute(
            f"""
            SELECT * FROM board_state_daily
            WHERE {where_sql}
            ORDER BY
                CASE board_state
                    WHEN 'MAIN_LINE' THEN 1
                    WHEN 'LAUNCH' THEN 2
                    WHEN 'REFLOW' THEN 3
                    WHEN 'FADING' THEN 4
                    ELSE 5
                END,
                pct_rank_5d DESC NULLS LAST
            LIMIT ?
            """,
            [*params, max(1, min(int(limit), 200))],
        )
        cols = [d[0] for d in cur.description]
        items = _rows_to_dicts(cols, cur.fetchall())

        dist_rows = con.execute(
            """
            SELECT board_state, COUNT(*) FROM board_state_daily
            WHERE trade_date = ? AND board_type = ?
            GROUP BY board_state ORDER BY COUNT(*) DESC
            """,
            [eff_date, board_type],
        ).fetchall()
        dist = {str(r[0]): int(r[1]) for r in dist_rows}
    finally:
        con.close()

    out: dict = {
        "trade_date": eff_date,
        "board_type": board_type,
        "state_filter": state,
        "state_distribution": dist,
        "rows_returned": len(items),
        "items": items,
    }
    if include_empirical:
        out["empirical_validation_2018_now"] = evaluate_board_states_empirically(
            db_path, board_type=board_type, start_date=20180101, end_date=eff_date
        )
    return out


def query_leader_candidates(
    db_path: Path,
    role: str = "all",
    target_date: str | None = "latest",
    limit: int = 80,
) -> dict:
    role_norm = role.upper() if role != "all" else "all"
    if role_norm != "all" and role_norm not in LEADER_ROLES:
        raise ValueError(f"Invalid role '{role}'. Allowed: all, {', '.join(LEADER_ROLES.keys())}")

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        eff_date = _resolve_date(con, "leader_candidates_daily", target_date)
        clauses = ["trade_date = ?"]
        params: list = [eff_date]
        if role_norm != "all":
            clauses.append("leader_role = ?")
            params.append(role_norm)
        where_sql = " AND ".join(clauses)

        cur = con.execute(
            f"""
            SELECT * FROM leader_candidates_daily
            WHERE {where_sql}
            ORDER BY leader_role, role_rank
            LIMIT ?
            """,
            [*params, max(1, min(int(limit), 300))],
        )
        cols = [d[0] for d in cur.description]
        items = _rows_to_dicts(cols, cur.fetchall())

        role_counts = {
            str(r[0]): int(r[1])
            for r in con.execute(
                "SELECT leader_role, COUNT(*) FROM leader_candidates_daily WHERE trade_date = ? GROUP BY leader_role",
                [eff_date],
            ).fetchall()
        }
        has_pit_board = (
            con.execute(
                "SELECT COUNT(*) FROM board_member_snapshot WHERE snapshot_date = ?", [eff_date]
            ).fetchone()[0]
            > 0
        )
    finally:
        con.close()

    missing_info = []
    if not has_pit_board:
        missing_info.append(
            f"No point-in-time board_member_snapshot on {eff_date}; BOARD_LEADER and CATCHUP_LEADER are omitted (never backfilled)."
        )

    return {
        "trade_date": eff_date,
        "role_filter": role_norm,
        "has_pit_board_snapshot": has_pit_board,
        "missing_info": missing_info,
        "role_counts": role_counts,
        "rows_returned": len(items),
        "items": items,
    }


def query_backtest_cli(
    db_path: Path,
    strategy: str,
    start_date: int = 20200101,
    end_date: str | None = "latest",
    hold_days: int = 3,
    oos_split_date: int = 20240101,
) -> dict:
    eff_end = None
    if end_date is not None and str(end_date).strip().lower() != "latest":
        eff_end = int(str(end_date).strip().replace("-", ""))
    return run_constrained_backtest(
        db_path=db_path,
        strategy=strategy,
        start_date=int(start_date),
        end_date=eff_end,
        hold_days=int(hold_days),
        oos_split_date=int(oos_split_date),
    )


def query_dragon_feedback(
    db_path: Path,
    days: int = 20,
    target_date: str | None = "latest",
    top_akill: int = 15,
    include_empirical: bool = False,
) -> dict:
    """Query daily loss effect index ('亏钱效应指数') series and A-kill plunge events ('A杀幅度')."""
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        eff_date = _resolve_date(con, "dragon_feedback_daily", target_date)
        cur = con.execute(
            """
            SELECT * FROM dragon_feedback_daily
            WHERE trade_date <= ?
            ORDER BY trade_date DESC
            LIMIT ?
            """,
            [eff_date, max(1, min(int(days), 250))],
        )
        cols = [d[0] for d in cur.description]
        series = _rows_to_dicts(cols, list(reversed(cur.fetchall())))

        ak_cur = con.execute(
            """
            SELECT * FROM a_kill_events_daily
            WHERE trade_date = ?
            ORDER BY dd_from_5d_high ASC, amount DESC
            LIMIT ?
            """,
            [eff_date, max(1, min(int(top_akill), 100))],
        )
        ak_cols = [d[0] for d in ak_cur.description]
        ak_items = _rows_to_dicts(ak_cols, ak_cur.fetchall())
    finally:
        con.close()

    out: dict = {
        "as_of_date": eff_date,
        "days_returned": len(series),
        "latest": series[-1] if series else None,
        "series": series,
        "top_a_kill_stocks": ak_items,
        "a_kill_stocks_returned": len(ak_items),
        "definition_notes": {
            "dragon_bearish_index": "亏钱效应指数（0..100，越高代表高位强势股负反馈与亏钱效应越重），由5项0..20分透明子项相加构成",
            "dragon_bull_index": "赚钱效应指数（100 - 亏钱效应指数，越高代表短线接力正反馈越强）",
            "a_kill_definition": "近20交易日曾连板(>=2板)或20日涨幅>=30%的非ST强势股，出现5日高点回撤<=-15%且当日跌<=-5%，或10日高点回撤<=-20%且近5日有跌停，或5日高点回撤<=-22%",
            "a_kill_dd_5d": "基于后复权价计算：hfq_close / max(近5日hfq_high) - 1（零未来数据泄漏）",
        },
    }
    if include_empirical:
        out["empirical_validation_2018_now"] = evaluate_dragon_feedback_empirically(
            db_path, start_date=20180101, end_date=eff_date
        )
    return out
