"""Build and query the local DuckDB market database from Rust-generated Parquet files."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import time

import duckdb


def materialize_market_duckdb(
    parquet_dir: Path,
    db_path: Path,
    rust_elapsed_ms: int | None = None,
) -> dict:
    """Load Rust-generated Parquet files into DuckDB tables and record sync_log."""
    started = time.perf_counter()
    parquet_dir = Path(parquet_dir).resolve()
    db_path = Path(db_path).resolve()
    db_path.parent.mkdir(parents=True, exist_ok=True)

    required = [
        "daily_bar.parquet",
        "index_daily.parquet",
        "board_daily.parquet",
        "instrument_summary.parquet",
    ]
    missing = [name for name in required if not (parquet_dir / name).exists()]
    if missing:
        raise FileNotFoundError(
            f"Missing Parquet files in {parquet_dir}: {', '.join(missing)}"
        )

    daily_bar_pq = str(parquet_dir / "daily_bar.parquet")
    index_daily_pq = str(parquet_dir / "index_daily.parquet")
    board_daily_pq = str(parquet_dir / "board_daily.parquet")
    summary_pq = str(parquet_dir / "instrument_summary.parquet")

    corp_pq = parquet_dir / "corporate_action.parquet"
    cap_pq = parquet_dir / "share_capital.parquet"
    adj_pq = parquet_dir / "adj_factor.parquet"

    con = duckdb.connect(str(db_path))
    try:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS sync_log (
                synced_at VARCHAR NOT NULL,
                status VARCHAR NOT NULL,
                rust_elapsed_ms BIGINT,
                duckdb_elapsed_ms BIGINT NOT NULL,
                stock_rows BIGINT NOT NULL,
                index_rows BIGINT NOT NULL,
                board_rows BIGINT NOT NULL,
                instrument_count BIGINT NOT NULL,
                latest_trade_date INTEGER
            )
            """
        )

        # Materialize ordered by trade_date, ts_code for fast cross-sectional & rotation scans.
        con.execute(
            "CREATE OR REPLACE TABLE daily_bar AS "
            "SELECT * FROM read_parquet(?) ORDER BY trade_date, ts_code",
            [daily_bar_pq],
        )
        con.execute(
            "CREATE OR REPLACE TABLE index_daily AS "
            "SELECT * FROM read_parquet(?) ORDER BY trade_date, ts_code",
            [index_daily_pq],
        )
        con.execute(
            "CREATE OR REPLACE TABLE board_daily AS "
            "SELECT * FROM read_parquet(?) ORDER BY trade_date, ts_code",
            [board_daily_pq],
        )
        con.execute(
            "CREATE OR REPLACE TABLE instrument_summary AS "
            "SELECT * FROM read_parquet(?) ORDER BY asset_type, ts_code",
            [summary_pq],
        )

        corp_rows = 0
        cap_rows = 0
        adj_rows = 0
        if corp_pq.exists():
            con.execute(
                "CREATE OR REPLACE TABLE corporate_action AS "
                "SELECT DISTINCT * FROM read_parquet(?) ORDER BY ts_code, ex_date, category",
                [str(corp_pq)],
            )
            corp_rows = int(con.execute("SELECT COUNT(*) FROM corporate_action").fetchone()[0])

        if cap_pq.exists():
            con.execute(
                "CREATE OR REPLACE TABLE share_capital AS "
                "SELECT DISTINCT * FROM read_parquet(?) ORDER BY ts_code, change_date, category",
                [str(cap_pq)],
            )
            cap_rows = int(con.execute("SELECT COUNT(*) FROM share_capital").fetchone()[0])

        if adj_pq.exists():
            con.execute(
                "CREATE OR REPLACE TABLE adj_factor AS "
                "SELECT * FROM read_parquet(?) ORDER BY trade_date, ts_code",
                [str(adj_pq)],
            )
            adj_rows = int(con.execute("SELECT COUNT(*) FROM adj_factor").fetchone()[0])

        # Base trade_calendar derived from SSE index (can be extended by L1 sync with future dates).
        con.execute(
            """
            CREATE OR REPLACE TABLE trade_calendar AS
            WITH dates AS (
                SELECT DISTINCT trade_date
                FROM index_daily
                WHERE ts_code = '000001.SH'
                ORDER BY trade_date
            )
            SELECT
                trade_date,
                TRUE AS is_open,
                LAG(trade_date) OVER (ORDER BY trade_date) AS prev_trade_date,
                'tdx_index_daily' AS source
            FROM dates
            ORDER BY trade_date
            """
        )

        stock_rows = int(con.execute("SELECT COUNT(*) FROM daily_bar").fetchone()[0])
        index_rows = int(con.execute("SELECT COUNT(*) FROM index_daily").fetchone()[0])
        board_rows = int(con.execute("SELECT COUNT(*) FROM board_daily").fetchone()[0])
        instrument_count = int(
            con.execute("SELECT COUNT(*) FROM instrument_summary").fetchone()[0]
        )
        calendar_days = int(
            con.execute("SELECT COUNT(*) FROM trade_calendar").fetchone()[0]
        )
        latest_trade_date = con.execute(
            "SELECT MAX(trade_date) FROM daily_bar"
        ).fetchone()[0]

        duckdb_elapsed_ms = int((time.perf_counter() - started) * 1000)
        synced_at = datetime.now(timezone.utc).isoformat()

        con.execute(
            """
            INSERT INTO sync_log (
                synced_at, status, rust_elapsed_ms, duckdb_elapsed_ms,
                stock_rows, index_rows, board_rows, instrument_count, latest_trade_date
            ) VALUES (?, 'OK', ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                synced_at,
                rust_elapsed_ms,
                duckdb_elapsed_ms,
                stock_rows,
                index_rows,
                board_rows,
                instrument_count,
                latest_trade_date,
            ],
        )

        board_breakdown = con.execute(
            """
            SELECT board, COUNT(*) AS symbols
            FROM instrument_summary
            GROUP BY board
            ORDER BY symbols DESC
            """
        ).fetchall()
    finally:
        con.close()

    return {
        "ok": True,
        "db_path": str(db_path),
        "db_size_mb": round(db_path.stat().st_size / (1024 * 1024), 2),
        "duckdb_elapsed_ms": duckdb_elapsed_ms,
        "rust_elapsed_ms": rust_elapsed_ms,
        "stock_rows": stock_rows,
        "index_rows": index_rows,
        "board_rows": board_rows,
        "corporate_action_rows": corp_rows,
        "share_capital_rows": cap_rows,
        "adj_factor_rows": adj_rows,
        "instrument_count": instrument_count,
        "calendar_days": calendar_days,
        "latest_trade_date": latest_trade_date,
        "board_breakdown": {row[0]: int(row[1]) for row in board_breakdown},
    }


def build_arg_parser() -> argparse.ArgumentParser:
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(
        description="Materialize Rust-generated TDX Parquet files into DuckDB."
    )
    parser.add_argument(
        "--parquet-dir",
        default=str(root / "data" / "market"),
        help="Directory containing daily_bar.parquet, adj_factor.parquet, etc.",
    )
    parser.add_argument(
        "--db",
        default=str(root / "data" / "market.duckdb"),
        help="Target DuckDB database path.",
    )
    parser.add_argument(
        "--rust-elapsed-ms",
        type=int,
        default=None,
        help="Optional elapsed time from rust_tdx_engine for sync_log.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output JSON summary.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    summary = materialize_market_duckdb(
        parquet_dir=Path(args.parquet_dir),
        db_path=Path(args.db),
        rust_elapsed_ms=args.rust_elapsed_ms,
    )
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(
            f"DuckDB OK in {summary['duckdb_elapsed_ms']} ms | db={summary['db_path']} "
            f"({summary['db_size_mb']} MB) | stocks={summary['stock_rows']} rows, "
            f"adj={summary['adj_factor_rows']} rows, latest_date={summary['latest_trade_date']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
