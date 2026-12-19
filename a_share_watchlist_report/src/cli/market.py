"""Read-only CLI interface for querying data/market.duckdb (L0 + L1)."""

from __future__ import annotations

import argparse
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
import re
from typing import Sequence

import duckdb

from src.cli.json_contract import build_cli_response, emit_cli_response
from src.data.market_audit import run_market_audit
from src.data.market_l2_queries import (
    ALLOWED_SCAN_SORTS,
    query_board_rotation,
    query_daily_review,
    query_limit_ladder,
    query_market_scan,
    query_market_sentiment,
    query_stock_factors,
)
from src.market_l3.backtest_engine import STRATEGIES
from src.market_l3.leader_candidates import LEADER_ROLES
from src.market_l3.leader_skill_packet import build_leader_skill_packet
from src.market_l3.queries import (
    query_backtest_cli,
    query_board_states,
    query_dragon_feedback,
    query_leader_candidates,
    query_market_cycle,
)


def _json_safe(val):
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, (date, datetime)):
        return val.isoformat()
    return val


def _rows_to_dicts(cols: list[str], rows: list[tuple]) -> list[dict]:
    return [{col: _json_safe(val) for col, val in zip(cols, row)} for row in rows]

ALLOWED_SQL_PREFIXES = ("SELECT", "WITH", "SHOW", "DESCRIBE", "EXPLAIN", "SUMMARIZE")
FORBIDDEN_SQL_PATTERN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|TRUNCATE|ATTACH|DETACH|COPY|EXPORT|IMPORT|CALL|PRAGMA|LOAD|INSTALL|VACUUM|CHECKPOINT)\b",
    re.IGNORECASE,
)


def _default_db_path() -> str:
    return str(Path(__file__).resolve().parents[2] / "data" / "market.duckdb")


def _normalize_symbol_filter(raw: str) -> tuple[str | None, str]:
    token = raw.strip().upper()
    if "." in token:
        return token, token.split(".", 1)[0]
    return None, token.zfill(6) if token.isdigit() else token


def validate_read_only_sql(sql: str) -> str:
    cleaned = sql.strip()
    if not cleaned:
        raise ValueError("SQL query must not be empty")
    # Disallow multi-statement queries (allow at most one trailing semicolon)
    body = cleaned[:-1].strip() if cleaned.endswith(";") else cleaned
    if ";" in body:
        raise ValueError("Multiple SQL statements are not allowed")
    first_word = body.split(None, 1)[0].upper()
    if first_word not in ALLOWED_SQL_PREFIXES:
        raise ValueError(
            f"Only read-only queries ({', '.join(ALLOWED_SQL_PREFIXES)}) are allowed; got '{first_word}'"
        )
    match = FORBIDDEN_SQL_PATTERN.search(body)
    if match:
        raise ValueError(f"Forbidden SQL keyword in read-only mode: {match.group(1).upper()}")
    return body


def query_market_status(db_path: Path) -> dict:
    report = run_market_audit(db_path)
    return {
        "db_path": report.get("db_path"),
        "db_size_mb": report.get("db_size_mb"),
        "passed": report.get("passed"),
        "latest_trade_date": report.get("latest_trade_date"),
        "coverage": report.get("coverage"),
        "last_sync": report.get("last_sync"),
        "tables": report.get("tables"),
    }


def query_stock_detail(db_path: Path, query: str, days: int = 30) -> dict:
    ts_code_exact, symbol = _normalize_symbol_filter(query)
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        if ts_code_exact:
            basic = con.execute(
                """
                SELECT ts_code, symbol, market, board, name, is_st, list_status,
                       first_trade_date, last_trade_date, bar_count, source
                FROM stock_basic WHERE ts_code = ?
                """,
                [ts_code_exact],
            ).fetchone()
        else:
            basic = con.execute(
                """
                SELECT ts_code, symbol, market, board, name, is_st, list_status,
                       first_trade_date, last_trade_date, bar_count, source
                FROM stock_basic WHERE symbol = ? OR name = ?
                LIMIT 1
                """,
                [symbol, query.strip()],
            ).fetchone()

        if basic is None:
            raise LookupError(f"Stock not found in stock_basic: {query}")

        ts_code = basic[0]
        basic_dict = {
            "ts_code": basic[0],
            "symbol": basic[1],
            "market": basic[2],
            "board": basic[3],
            "name": basic[4],
            "is_st": basic[5],
            "list_status": basic[6],
            "first_trade_date": basic[7],
            "last_trade_date": basic[8],
            "bar_count": basic[9],
            "source": basic[10],
        }

        boards = [
            {"board_id": r[0], "name": r[1], "board_type": r[2], "relation_type": r[3], "snapshot_date": r[4]}
            for r in con.execute(
                """
                WITH latest_snap AS (SELECT MAX(snapshot_date) AS dt FROM board_member_snapshot)
                SELECT bm.board_id, bb.name, bb.board_type, bm.relation_type, bm.snapshot_date
                FROM board_member_snapshot bm
                JOIN latest_snap ls ON bm.snapshot_date = ls.dt
                LEFT JOIN board_basic bb ON bb.board_id = bm.board_id
                WHERE bm.ts_code = ?
                ORDER BY bm.relation_type, bm.board_id
                """,
                [ts_code],
            ).fetchall()
        ]

        cur = con.execute(
            """
            SELECT trade_date, open, high, low, close, prev_close, pct_chg, amount, volume,
                   hfq_factor, qfq_factor, qfq_close, limit_pct, limit_up_price, is_limit_up_close,
                   snapshot_turnover_rate, snapshot_float_mv, snapshot_pe_ttm, snapshot_pb
            FROM v_daily_enriched
            WHERE ts_code = ?
            ORDER BY trade_date DESC
            LIMIT ?
            """,
            [ts_code, max(1, min(int(days), 500))],
        )
        cols = [d[0] for d in cur.description]
        bars = _rows_to_dicts(cols, list(reversed(cur.fetchall())))
    finally:
        con.close()

    return {
        "stock": basic_dict,
        "boards": boards,
        "bars": bars,
        "bar_count_returned": len(bars),
    }


def query_board_detail(db_path: Path, query: str, days: int = 20, member_limit: int = 50) -> dict:
    q = query.strip()
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        matches = con.execute(
            """
            SELECT board_id, symbol, name, board_type, source, tdx_key, level
            FROM board_basic
            WHERE board_id = ? OR symbol = ? OR name = ?
            LIMIT 5
            """,
            [q.upper(), q, q],
        ).fetchall()
        if not matches:
            matches = con.execute(
                """
                SELECT board_id, symbol, name, board_type, source, tdx_key, level
                FROM board_basic
                WHERE name LIKE ?
                ORDER BY LENGTH(name), board_id
                LIMIT 10
                """,
                [f"%{q}%"],
            ).fetchall()
        if not matches:
            raise LookupError(f"Board not found in board_basic: {query}")

        primary = matches[0]
        board_id = primary[0]
        board_dict = {
            "board_id": primary[0],
            "symbol": primary[1],
            "name": primary[2],
            "board_type": primary[3],
            "source": primary[4],
            "tdx_key": primary[5],
            "level": primary[6],
        }

        cur = con.execute(
            """
            SELECT trade_date, open, high, low, close, amount, volume
            FROM board_daily
            WHERE ts_code = ?
            ORDER BY trade_date DESC
            LIMIT ?
            """,
            [board_id, max(1, min(int(days), 250))],
        )
        bcols = [d[0] for d in cur.description]
        bars = _rows_to_dicts(bcols, list(reversed(cur.fetchall())))

        latest_dt = con.execute("SELECT MAX(trade_date) FROM daily_bar").fetchone()[0]
        mcur = con.execute(
            """
            WITH latest_snap AS (SELECT MAX(snapshot_date) AS dt FROM board_member_snapshot)
            SELECT
                bm.ts_code,
                sb.name,
                sb.board,
                e.close,
                e.pct_chg,
                e.amount,
                e.is_limit_up_close,
                e.snapshot_turnover_rate,
                e.snapshot_float_mv,
                bm.snapshot_date
            FROM board_member_snapshot bm
            JOIN latest_snap ls ON bm.snapshot_date = ls.dt
            JOIN stock_basic sb ON sb.ts_code = bm.ts_code
            LEFT JOIN v_daily_enriched e ON e.ts_code = bm.ts_code AND e.trade_date = ?
            WHERE bm.board_id = ?
            ORDER BY e.pct_chg DESC NULLS LAST, e.amount DESC NULLS LAST
            LIMIT ?
            """,
            [latest_dt, board_id, max(1, min(int(member_limit), 500))],
        )
        mcols = [d[0] for d in mcur.description]
        members = _rows_to_dicts(mcols, mcur.fetchall())
    finally:
        con.close()

    return {
        "board": board_dict,
        "other_matches": [{"board_id": m[0], "name": m[2], "board_type": m[3]} for m in matches[1:]],
        "bars": bars,
        "members": members,
        "member_count_returned": len(members),
    }


def execute_read_only_sql(db_path: Path, sql: str, limit: int = 100) -> dict:
    clean_sql = validate_read_only_sql(sql)
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        cur = con.execute(clean_sql)
        cols = [d[0] for d in cur.description] if cur.description else []
        rows = cur.fetchmany(max(1, min(int(limit), 1000)))
        records = _rows_to_dicts(cols, rows)
    finally:
        con.close()
    return {
        "sql": clean_sql,
        "columns": cols,
        "row_count": len(records),
        "rows": records,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m src.cli.market",
        description="Read-only CLI for querying local DuckDB A-share market database.",
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)

    p_status = sub.add_parser("status", help="Show database status, coverage, and metadata.")
    p_status.add_argument("--db", default=_default_db_path())
    p_status.add_argument("--json", action="store_true", dest="as_json")

    p_audit = sub.add_parser("audit", help="Run full integrity and quality audit.")
    p_audit.add_argument("--db", default=_default_db_path())
    p_audit.add_argument("--json", action="store_true", dest="as_json")

    p_stock = sub.add_parser("stock", help="Inspect a stock's master info, boards, and recent bars.")
    p_stock.add_argument("query", help="Symbol, ts_code, or exact name (e.g. 600519, 300750.SZ, 贵州茅台)")
    p_stock.add_argument("--days", type=int, default=30)
    p_stock.add_argument("--db", default=_default_db_path())
    p_stock.add_argument("--json", action="store_true", dest="as_json")

    p_board = sub.add_parser("board", help="Inspect a board's recent bars and latest constituent snapshot.")
    p_board.add_argument("query", help="Board code or Chinese name (e.g. 白酒, 半导体, 880381)")
    p_board.add_argument("--days", type=int, default=20)
    p_board.add_argument("--member-limit", type=int, default=50)
    p_board.add_argument("--db", default=_default_db_path())
    p_board.add_argument("--json", action="store_true", dest="as_json")

    p_sql = sub.add_parser("sql", help="Run a guarded read-only SQL query against market.duckdb.")
    p_sql.add_argument("query", help="Read-only SQL statement (SELECT / WITH / SHOW / DESCRIBE)")
    p_sql.add_argument("--limit", type=int, default=100)
    p_sql.add_argument("--db", default=_default_db_path())
    p_sql.add_argument("--json", action="store_true", dest="as_json")

    # ---- L2 Quantitative Research Read-Only Subcommands ----
    p_factors = sub.add_parser("factors", help="Query stock L2 quantitative factors and dictionary.")
    p_factors.add_argument("query", help="Symbol, ts_code, or name (e.g. 600519, 300750.SZ, 贵州茅台)")
    p_factors.add_argument("--days", type=int, default=20)
    p_factors.add_argument("--date", default="latest", help="As-of trade_date (YYYYMMDD or latest)")
    p_factors.add_argument("--db", default=_default_db_path())
    p_factors.add_argument("--json", action="store_true", dest="as_json")

    p_scan = sub.add_parser("scan", help="Scan full market by deterministic L2 factors.")
    p_scan.add_argument("--date", default="latest", help="Trade date (YYYYMMDD or latest)")
    p_scan.add_argument("--board", default="all", choices=["all", "SH_MAIN", "SZ_MAIN", "CHINEXT"])
    p_scan.add_argument("--min-amount", type=float, default=0.0, help="Minimum daily amount in CNY")
    p_scan.add_argument("--min-ret-20d", type=float, default=None, help="Minimum 20d return ratio (e.g. 0.15)")
    p_scan.add_argument("--above-ma20", action="store_true")
    p_scan.add_argument("--breakout-20d", action="store_true")
    p_scan.add_argument("--include-st", action="store_true")
    p_scan.add_argument("--sort", default="ret_20d", choices=list(ALLOWED_SCAN_SORTS.keys()))
    p_scan.add_argument("--limit", type=int, default=30)
    p_scan.add_argument("--db", default=_default_db_path())
    p_scan.add_argument("--json", action="store_true", dest="as_json")

    p_sent = sub.add_parser("sentiment", help="Query full-market sentiment metrics series.")
    p_sent.add_argument("--days", type=int, default=20)
    p_sent.add_argument("--date", default="latest", help="As-of trade_date (YYYYMMDD or latest)")
    p_sent.add_argument("--db", default=_default_db_path())
    p_sent.add_argument("--json", action="store_true", dest="as_json")

    p_rot = sub.add_parser("rotation", help="Query board strength, acceleration, breadth, and trajectory.")
    p_rot.add_argument("--board-type", default="industry", choices=["industry", "sub_industry", "concept", "style", "region"])
    p_rot.add_argument("--days", type=int, default=10)
    p_rot.add_argument("--date", default="latest", help="Trade date (YYYYMMDD or latest)")
    p_rot.add_argument("--top", type=int, default=20)
    p_rot.add_argument("--db", default=_default_db_path())
    p_rot.add_argument("--json", action="store_true", dest="as_json")

    p_lad = sub.add_parser("ladder", help="Query limit-up consecutive board ladder.")
    p_lad.add_argument("--date", default="latest", help="Trade date (YYYYMMDD or latest)")
    p_lad.add_argument("--min-streak", type=int, default=1)
    p_lad.add_argument("--exclude-st", action="store_true")
    p_lad.add_argument("--limit", type=int, default=100)
    p_lad.add_argument("--db", default=_default_db_path())
    p_lad.add_argument("--json", action="store_true", dest="as_json")

    p_rev = sub.add_parser("review", help="Generate daily structured review packet from L2 tables.")
    p_rev.add_argument("--date", default="latest", help="Trade date (YYYYMMDD or latest)")
    p_rev.add_argument("--db", default=_default_db_path())
    p_rev.add_argument("--json", action="store_true", dest="as_json")

    # ---- L3 Market Research & Constrained Backtest Subcommands ----
    p_cyc = sub.add_parser("cycle", help="Query L3 market sentiment cycle classifications.")
    p_cyc.add_argument("--days", type=int, default=20)
    p_cyc.add_argument("--date", default="latest")
    p_cyc.add_argument("--empirical", action="store_true", help="Include 2018-now empirical forward-return validation.")
    p_cyc.add_argument("--db", default=_default_db_path())
    p_cyc.add_argument("--json", action="store_true", dest="as_json")

    p_bs = sub.add_parser("board-states", help="Query L3 board rotation states (MAIN_LINE/LAUNCH/REFLOW/FADING).")
    p_bs.add_argument("--board-type", default="industry", choices=["industry", "sub_industry", "concept", "style", "region"])
    p_bs.add_argument("--state", default="all", choices=["all", "MAIN_LINE", "LAUNCH", "REFLOW", "FADING", "NEUTRAL"])
    p_bs.add_argument("--date", default="latest")
    p_bs.add_argument("--limit", type=int, default=40)
    p_bs.add_argument("--empirical", action="store_true")
    p_bs.add_argument("--db", default=_default_db_path())
    p_bs.add_argument("--json", action="store_true", dest="as_json")

    p_lead = sub.add_parser("leaders", help="Query L3 multi-role leader review candidates (analysis-only).")
    p_lead.add_argument("--role", default="all", choices=["all", *LEADER_ROLES.keys()])
    p_lead.add_argument("--date", default="latest")
    p_lead.add_argument("--limit", type=int, default=80)
    p_lead.add_argument("--db", default=_default_db_path())
    p_lead.add_argument("--json", action="store_true", dest="as_json")

    p_bt = sub.add_parser("backtest", help="Run A-share constrained historical backtest (T+1, limit locks, costs).")
    p_bt.add_argument("--strategy", required=True, choices=list(STRATEGIES.keys()))
    p_bt.add_argument("--start", type=int, default=20200101)
    p_bt.add_argument("--end", default="latest")
    p_bt.add_argument("--hold-days", type=int, default=3)
    p_bt.add_argument("--oos-split", type=int, default=20240101)
    p_bt.add_argument("--db", default=_default_db_path())
    p_bt.add_argument("--json", action="store_true", dest="as_json")

    p_lp = sub.add_parser("leader-packet", help="Build full deterministic review packet for a-share-leader V2.2 Skill.")
    p_lp.add_argument("--date", default="latest", help="Trade date (YYYYMMDD or latest)")
    p_lp.add_argument("--db", default=_default_db_path())
    p_lp.add_argument("--json", action="store_true", dest="as_json")

    p_df = sub.add_parser(
        "dragon-feedback",
        help="Query L3 loss effect index ('亏钱效应指数') and recent high-flyer A-kill plunges ('A杀幅度').",
    )
    p_df.add_argument("--days", type=int, default=20)
    p_df.add_argument("--date", default="latest", help="As-of trade_date (YYYYMMDD or latest)")
    p_df.add_argument("--top-akill", type=int, default=15, help="Number of worst A-kill stocks on target date")
    p_df.add_argument("--empirical", action="store_true", help="Include 2018-now empirical forward-return validation.")
    p_df.add_argument("--db", default=_default_db_path())
    p_df.add_argument("--json", action="store_true", dest="as_json")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    db_path = Path(args.db)
    cmd_name = f"market.{args.subcommand}"

    try:
        if args.subcommand == "status":
            data = query_market_status(db_path)
            ok = bool(data.get("passed"))
            warnings = []
            errors = [] if ok else ["Database audit did not pass; run market audit for details."]
        elif args.subcommand == "audit":
            data = run_market_audit(db_path)
            ok = bool(data.get("passed"))
            warnings = list(data.get("warnings", []))
            errors = list(data.get("errors", []))
        elif args.subcommand == "stock":
            data = query_stock_detail(db_path, args.query, days=args.days)
            ok, warnings, errors = True, [], []
        elif args.subcommand == "board":
            data = query_board_detail(db_path, args.query, days=args.days, member_limit=args.member_limit)
            ok, warnings, errors = True, [], []
        elif args.subcommand == "sql":
            data = execute_read_only_sql(db_path, args.query, limit=args.limit)
            ok, warnings, errors = True, [], []
        elif args.subcommand == "factors":
            data = query_stock_factors(db_path, args.query, days=args.days, target_date=args.date)
            ok, warnings, errors = True, [], []
        elif args.subcommand == "scan":
            data = query_market_scan(
                db_path,
                target_date=args.date,
                board=args.board,
                min_amount=args.min_amount,
                min_ret_20d=args.min_ret_20d,
                above_ma20_only=args.above_ma20,
                breakout_20d_only=args.breakout_20d,
                exclude_st=not args.include_st,
                sort_by=args.sort,
                limit=args.limit,
            )
            ok, warnings, errors = True, [], []
        elif args.subcommand == "sentiment":
            data = query_market_sentiment(db_path, days=args.days, target_date=args.date)
            ok, warnings, errors = True, [], []
        elif args.subcommand == "rotation":
            data = query_board_rotation(
                db_path,
                board_type=args.board_type,
                days=args.days,
                target_date=args.date,
                top=args.top,
            )
            ok, warnings, errors = True, list(data.get("missing_info", [])), []
        elif args.subcommand == "ladder":
            data = query_limit_ladder(
                db_path,
                target_date=args.date,
                min_streak=args.min_streak,
                exclude_st=args.exclude_st,
                limit=args.limit,
            )
            ok, warnings, errors = True, list(data.get("missing_info", [])), []
        elif args.subcommand == "review":
            data = query_daily_review(db_path, target_date=args.date)
            ok, warnings, errors = True, list(data.get("missing_info", [])), []
        elif args.subcommand == "cycle":
            data = query_market_cycle(db_path, days=args.days, target_date=args.date, include_empirical=args.empirical)
            ok, warnings, errors = True, [], []
        elif args.subcommand == "board-states":
            data = query_board_states(
                db_path,
                board_type=args.board_type,
                state=args.state,
                target_date=args.date,
                limit=args.limit,
                include_empirical=args.empirical,
            )
            ok, warnings, errors = True, [], []
        elif args.subcommand == "leaders":
            data = query_leader_candidates(db_path, role=args.role, target_date=args.date, limit=args.limit)
            ok, warnings, errors = True, list(data.get("missing_info", [])), []
        elif args.subcommand == "backtest":
            data = query_backtest_cli(
                db_path,
                strategy=args.strategy,
                start_date=args.start,
                end_date=args.end,
                hold_days=args.hold_days,
                oos_split_date=args.oos_split,
            )
            ok, warnings, errors = True, [], []
        elif args.subcommand == "leader-packet":
            data = build_leader_skill_packet(db_path, target_date=args.date)
            ok = True
            warnings = list(data["data_gate"]["missing_modules"]) + list(
                data["market_structure"]["structure_warnings"]
            )
            errors = []
        elif args.subcommand == "dragon-feedback":
            data = query_dragon_feedback(
                db_path,
                days=args.days,
                target_date=args.date,
                top_akill=args.top_akill,
                include_empirical=args.empirical,
            )
            ok, warnings, errors = True, [], []
        else:  # pragma: no cover
            raise ValueError(f"Unsupported subcommand: {args.subcommand}")
    except Exception as exc:  # noqa: BLE001
        payload = build_cli_response(
            command=cmd_name,
            ok=False,
            data={},
            errors=[str(exc)],
        )
        if args.as_json:
            emit_cli_response(payload, as_json=True)
        else:
            print(f"[ERROR] {cmd_name}: {exc}")
        return 1

    payload = build_cli_response(
        command=cmd_name,
        ok=ok,
        data=data,
        warnings=warnings,
        errors=errors,
    )
    if args.as_json:
        emit_cli_response(payload, as_json=True)
    else:
        if args.subcommand in ("status", "audit"):
            print(
                f"[{'PASS' if ok else 'FAIL'}] {data.get('db_path')} ({data.get('db_size_mb')} MB) | "
                f"latest_date={data.get('latest_trade_date')}"
            )
        elif args.subcommand == "stock":
            s = data["stock"]
            print(
                f"{s['ts_code']} {s['name'] or '(未命名)'} [{s['board']}/{s['list_status']}] | "
                f"boards={len(data['boards'])}, bars={len(data['bars'])}"
            )
        elif args.subcommand == "board":
            b = data["board"]
            print(
                f"{b['board_id']} {b['name']} [{b['board_type']}] | "
                f"bars={len(data['bars'])}, members_shown={len(data['members'])}"
            )
        elif args.subcommand == "sql":
            print(f"Returned {data['row_count']} rows: columns={data['columns']}")
        elif args.subcommand == "factors":
            s = data["stock"]
            lat = data.get("latest") or {}
            print(
                f"{s['ts_code']} {s['name'] or '(未命名)'} as_of={data['as_of_date']} | "
                f"ret_1d={lat.get('ret_1d')}, ret_20d={lat.get('ret_20d')}, rows={data['rows_returned']}"
            )
        elif args.subcommand == "scan":
            print(
                f"scan date={data['trade_date']} matched={data['total_matched']} returned={data['rows_returned']}"
            )
        elif args.subcommand == "sentiment":
            lat = data.get("latest") or {}
            print(
                f"sentiment as_of={data['as_of_date']} | up={lat.get('up_count')} down={lat.get('down_count')} "
                f"limit_up={lat.get('limit_up_count')} max_streak={lat.get('max_streak')} "
                f"amount_yi={round((lat.get('total_amount') or 0)/1e8, 1)}"
            )
        elif args.subcommand == "rotation":
            top_names = [b["board_name"] for b in data["top_strength_5d"][:5]]
            print(
                f"rotation date={data['trade_date']} type={data['board_type']} breadth={data['has_member_breadth']} | "
                f"top5={', '.join(top_names)}"
            )
        elif args.subcommand == "ladder":
            print(
                f"ladder date={data['trade_date']} count={data['rows_returned']} tiers={data['streak_tiers']}"
            )
        elif args.subcommand == "review":
            m = data.get("market_sentiment") or {}
            print(
                f"review date={data['trade_date']} | up={m.get('up_count')} limit_up={m.get('limit_up_count')} "
                f"top_ind={[b['board_name'] for b in data['industry_top10'][:3]]}"
            )
        elif args.subcommand == "cycle":
            lat = data.get("latest") or {}
            print(
                f"cycle as_of={data['as_of_date']} | state={lat.get('cycle_state')}({lat.get('cycle_label_cn')}) | {lat.get('rule_reason')}"
            )
        elif args.subcommand == "board-states":
            print(
                f"board-states date={data['trade_date']} type={data['board_type']} dist={data['state_distribution']} shown={data['rows_returned']}"
            )
        elif args.subcommand == "leaders":
            print(
                f"leaders date={data['trade_date']} role={data['role_filter']} counts={data['role_counts']} shown={data['rows_returned']}"
            )
        elif args.subcommand == "backtest":
            ov = data.get("overall") or {}
            ea = data.get("execution_audit") or {}
            print(
                f"backtest {data['strategy']} ({data['start_date']}..{data['end_date']}, H={data['hold_days']}d) | "
                f"filled={ea.get('filled_trades')}/{ea.get('total_signals')} (blocked_lu={ea.get('blocked_limit_up_open')}) | "
                f"win={ov.get('win_rate_pct')}% mean={ov.get('mean_net_ret_pct')}% pf={ov.get('profit_factor')}"
            )
        elif args.subcommand == "leader-packet":
            dg = data["data_gate"]
            cyc = data["market_structure"]["cycle"]
            t23 = (data.get("streak_promotion_audit") or {}).get("two_to_three", {}).get("non_st_summary", {})
            df_today = (data.get("dragon_feedback") or {}).get("today_metrics") or {}
            print(
                f"leader-packet date={dg['trade_date']} grade={dg['data_grade']} | "
                f"cycle={cyc.get('cycle_state')}({cyc.get('cycle_label_cn')}) | "
                f"亏钱效应={df_today.get('dragon_bearish_index')}({df_today.get('dragon_regime_cn')}) | "
                f"2->3={t23.get('promotion_ratio_str')} ({t23.get('promotion_rate_pct')}%) | "
                f"old_dragons={len(data['old_dragon_reflow'])} gem_elastic={len(data['gem_elastic_watchlist'])}"
            )
        elif args.subcommand == "dragon-feedback":
            lat = data.get("latest") or {}
            avg_dd = lat.get("a_kill_avg_dd_5d")
            worst_dd = lat.get("a_kill_worst_dd_5d")
            avg_s = f"{avg_dd * 100:.2f}%" if avg_dd is not None else "N/A"
            worst_s = f"{worst_dd * 100:.2f}%" if worst_dd is not None else "N/A"
            print(
                f"dragon-feedback as_of={data['as_of_date']} | "
                f"亏钱效应指数={lat.get('dragon_bearish_index')}/100 ({lat.get('dragon_regime_cn')}) | "
                f"A杀={lat.get('a_kill_count')}/{lat.get('recent_strong_count')} | "
                f"均5日A杀={avg_s} 最深={worst_s} ({lat.get('worst_a_kill_ts_code')} {lat.get('worst_a_kill_name')})"
            )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
