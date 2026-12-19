"""Read-only automated database integrity audit for data/market.duckdb."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import duckdb


PK_CHECKS: list[tuple[str, str]] = [
    ("daily_bar", "ts_code, trade_date"),
    ("index_daily", "ts_code, trade_date"),
    ("board_daily", "ts_code, trade_date"),
    ("adj_factor", "ts_code, trade_date"),
    ("trade_calendar", "trade_date"),
    ("stock_basic", "ts_code"),
    ("stock_status_snapshot", "snapshot_date, ts_code"),
    ("daily_basic", "trade_date, ts_code"),
    ("board_basic", "board_id"),
    ("board_member_snapshot", "snapshot_date, board_id, ts_code, source, relation_type"),
    ("limit_pool", "trade_date, ts_code"),
    ("stock_factors_daily", "trade_date, ts_code"),
    ("board_factors_daily", "trade_date, board_id"),
    ("board_breadth_daily", "trade_date, board_id"),
    ("market_metrics_daily", "trade_date"),
    ("limit_ladder_daily", "trade_date, ts_code"),
    ("factor_metadata", "factor_id, version"),
    ("market_cycle_daily", "trade_date"),
    ("board_state_daily", "trade_date, board_id"),
    ("leader_candidates_daily", "trade_date, ts_code, leader_role"),
    ("dragon_feedback_daily", "trade_date"),
    ("a_kill_events_daily", "trade_date, ts_code"),
]


def _existing_tables(con: duckdb.DuckDBPyConnection) -> set[str]:
    return {
        r[0]
        for r in con.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'main' AND table_type = 'BASE TABLE'"
        ).fetchall()
    }


def run_market_audit(db_path: Path) -> dict:
    """Run read-only structural, uniqueness, continuity, and quality audit on market.duckdb."""
    db_path = Path(db_path).resolve()
    if not db_path.exists():
        return {
            "ok": False,
            "passed": False,
            "error": f"Database not found: {db_path}",
        }

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        tables = _existing_tables(con)
        errors: list[str] = []
        warnings: list[str] = []

        # 1. Table inventory & metadata
        table_inventory: list[dict] = []
        meta_by_table: dict[str, dict] = {}
        if "table_metadata" in tables:
            for row in con.execute(
                """
                SELECT table_name, layer, primary_key, source, unit_notes, history_policy,
                       coverage_start_date, coverage_end_date, row_count, updated_at
                FROM table_metadata
                ORDER BY layer, table_name
                """
            ).fetchall():
                meta_by_table[row[0]] = {
                    "layer": row[1],
                    "primary_key": row[2],
                    "source": row[3],
                    "unit_notes": row[4],
                    "history_policy": row[5],
                    "coverage_start_date": row[6],
                    "coverage_end_date": row[7],
                    "row_count": int(row[8]),
                    "updated_at": row[9],
                }

        for t in sorted(tables):
            cnt = int(con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0])
            col_cnt = int(
                con.execute(
                    "SELECT COUNT(*) FROM information_schema.columns WHERE table_schema='main' AND table_name=?",
                    [t],
                ).fetchone()[0]
            )
            entry = {"table_name": t, "row_count": cnt, "column_count": col_cnt}
            if t in meta_by_table:
                entry.update(meta_by_table[t])
            table_inventory.append(entry)

        # 2. Primary key uniqueness checks
        pk_results: dict[str, int] = {}
        for t, pk_cols in PK_CHECKS:
            if t not in tables:
                continue
            dups = int(
                con.execute(
                    f'SELECT COUNT(*) FROM (SELECT {pk_cols} FROM "{t}" GROUP BY {pk_cols} HAVING COUNT(*) > 1)'
                ).fetchone()[0]
            )
            pk_results[t] = dups
            if dups > 0:
                errors.append(f"Duplicate primary keys in {t} ({pk_cols}): {dups}")

        # 3. Date coverage & continuity
        latest_date = None
        missing_recent_days = 0
        if "daily_bar" in tables:
            latest_date = con.execute("SELECT MAX(trade_date) FROM daily_bar").fetchone()[0]
            if "trade_calendar" in tables and latest_date is not None:
                missing_recent_days = int(
                    con.execute(
                        """
                        SELECT COUNT(*)
                        FROM trade_calendar c
                        LEFT JOIN (SELECT DISTINCT trade_date FROM daily_bar) d
                            ON c.trade_date = d.trade_date
                        WHERE c.trade_date >= 20200101
                          AND c.trade_date <= ?
                          AND d.trade_date IS NULL
                        """,
                        [int(latest_date)],
                    ).fetchone()[0]
                )
                if missing_recent_days > 0:
                    errors.append(f"Missing {missing_recent_days} trading days in daily_bar since 20200101")

        # 4. Data quality checks
        daily_quality: dict[str, int] = {}
        if "daily_bar" in tables:
            r = con.execute(
                """
                SELECT
                    SUM(CASE WHEN open <= 0 OR high <= 0 OR low <= 0 OR close <= 0 THEN 1 ELSE 0 END),
                    SUM(CASE WHEN high < low THEN 1 ELSE 0 END),
                    SUM(CASE WHEN high < GREATEST(open, close) OR low > LEAST(open, close) THEN 1 ELSE 0 END),
                    SUM(CASE WHEN volume < 0 OR amount < 0 THEN 1 ELSE 0 END),
                    SUM(CASE WHEN volume = 0 THEN 1 ELSE 0 END)
                FROM daily_bar
                """
            ).fetchone()
            daily_quality = {
                "non_pos_price": int(r[0] or 0),
                "high_lt_low": int(r[1] or 0),
                "ohlc_order_err": int(r[2] or 0),
                "neg_vol_amt": int(r[3] or 0),
                "zero_vol": int(r[4] or 0),
            }
            for k in ("non_pos_price", "high_lt_low", "ohlc_order_err", "neg_vol_amt"):
                if daily_quality[k] > 0:
                    errors.append(f"daily_bar quality error {k}={daily_quality[k]}")
            if daily_quality["zero_vol"] > 0:
                warnings.append(f"daily_bar contains {daily_quality['zero_vol']} historical zero-volume rows")

        adj_alignment = {}
        if "daily_bar" in tables and "adj_factor" in tables:
            d_cnt = int(con.execute("SELECT COUNT(*) FROM daily_bar").fetchone()[0])
            a_cnt = int(con.execute("SELECT COUNT(*) FROM adj_factor").fetchone()[0])
            bad_adj = int(
                con.execute(
                    "SELECT COUNT(*) FROM adj_factor WHERE hfq_factor IS NULL OR hfq_factor <= 0 OR qfq_factor IS NULL OR qfq_factor <= 0"
                ).fetchone()[0]
            )
            adj_alignment = {
                "daily_bar_rows": d_cnt,
                "adj_factor_rows": a_cnt,
                "invalid_factor_rows": bad_adj,
                "aligned": d_cnt == a_cnt and bad_adj == 0,
            }
            if d_cnt != a_cnt or bad_adj > 0:
                errors.append(
                    f"adj_factor mismatch: daily_bar={d_cnt}, adj_factor={a_cnt}, invalid={bad_adj}"
                )

        # 5. Coverage summary
        coverage: dict[str, object] = {}
        if "stock_basic" in tables:
            sb_total, sb_named, sb_listed, sb_delisted, sb_st = con.execute(
                """
                SELECT
                    COUNT(*),
                    SUM(CASE WHEN name IS NOT NULL THEN 1 ELSE 0 END),
                    SUM(CASE WHEN list_status = 'L' THEN 1 ELSE 0 END),
                    SUM(CASE WHEN list_status = 'D' THEN 1 ELSE 0 END),
                    SUM(CASE WHEN COALESCE(is_st, FALSE) THEN 1 ELSE 0 END)
                FROM stock_basic
                """
            ).fetchone()
            coverage["stock_basic"] = {
                "total": int(sb_total or 0),
                "named": int(sb_named or 0),
                "listed": int(sb_listed or 0),
                "delisted": int(sb_delisted or 0),
                "st_count": int(sb_st or 0),
            }
        if "board_basic" in tables:
            by_type = {
                row[0]: int(row[1])
                for row in con.execute(
                    "SELECT board_type, COUNT(*) FROM board_basic GROUP BY board_type ORDER BY COUNT(*) DESC"
                ).fetchall()
            }
            coverage["board_basic"] = {"total": sum(by_type.values()), "by_type": by_type}
        if "board_member_snapshot" in tables:
            snaps = [
                int(r[0])
                for r in con.execute(
                    "SELECT DISTINCT snapshot_date FROM board_member_snapshot ORDER BY snapshot_date"
                ).fetchall()
            ]
            coverage["board_member_snapshot"] = {
                "snapshot_dates": snaps,
                "total_rows": int(con.execute("SELECT COUNT(*) FROM board_member_snapshot").fetchone()[0]),
            }

        last_sync = None
        if "sync_log" in tables:
            row = con.execute(
                """
                SELECT synced_at, status, rust_elapsed_ms, duckdb_elapsed_ms,
                       stock_rows, index_rows, board_rows, instrument_count, latest_trade_date
                FROM sync_log
                ORDER BY synced_at DESC
                LIMIT 1
                """
            ).fetchone()
            if row:
                last_sync = {
                    "synced_at": row[0],
                    "status": row[1],
                    "rust_elapsed_ms": row[2],
                    "duckdb_elapsed_ms": row[3],
                    "stock_rows": int(row[4]),
                    "index_rows": int(row[5]),
                    "board_rows": int(row[6]),
                    "instrument_count": int(row[7]),
                    "latest_trade_date": row[8],
                }
    finally:
        con.close()

    passed = len(errors) == 0
    return {
        "ok": True,
        "passed": passed,
        "db_path": str(db_path),
        "db_size_mb": round(db_path.stat().st_size / (1024 * 1024), 2),
        "latest_trade_date": latest_date,
        "missing_recent_days": missing_recent_days,
        "pk_duplicate_counts": pk_results,
        "daily_bar_quality": daily_quality,
        "adj_factor_alignment": adj_alignment,
        "coverage": coverage,
        "last_sync": last_sync,
        "tables": table_inventory,
        "warnings": warnings,
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description="Run read-only audit on data/market.duckdb.")
    parser.add_argument("--db", default=str(root / "data" / "market.duckdb"))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    report = run_market_audit(Path(args.db))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if report.get("passed") else "FAIL"
        print(
            f"[{status}] {report.get('db_path')} ({report.get('db_size_mb')} MB) | "
            f"latest_date={report.get('latest_trade_date')} | errors={len(report.get('errors', []))} "
            f"warnings={len(report.get('warnings', []))}"
        )
    return 0 if report.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
