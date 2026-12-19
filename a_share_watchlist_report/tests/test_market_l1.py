from __future__ import annotations

import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import duckdb
import pandas as pd

from src.cli.market import execute_read_only_sql, main as market_cli_main, validate_read_only_sql
from src.data.market_audit import run_market_audit
from src.data.market_l1_sync import _statutory_limit_pct, sync_l1_standard_layer


def _build_fixture_db(db_path: Path, trade_date: int = 20261216) -> None:
    con = duckdb.connect(str(db_path))
    try:
        con.execute(
            """
            CREATE TABLE daily_bar (
                ts_code VARCHAR, symbol VARCHAR, market VARCHAR, board VARCHAR,
                trade_date INTEGER, open DOUBLE, high DOUBLE, low DOUBLE, close DOUBLE,
                amount DOUBLE, volume BIGINT
            )
            """
        )
        con.execute(
            """
            INSERT INTO daily_bar VALUES
                ('600519.SH', '600519', 'SH', 'SH_MAIN', 20261215, 1500.0, 1520.0, 1495.0, 1500.0, 3e9, 2000000),
                ('600519.SH', '600519', 'SH', 'SH_MAIN', ?, 1510.0, 1650.0, 1505.0, 1650.0, 4e9, 2500000),
                ('300750.SZ', '300750', 'SZ', 'CHINEXT', 20261215, 200.0, 205.0, 198.0, 200.0, 5e9, 25000000),
                ('300750.SZ', '300750', 'SZ', 'CHINEXT', ?, 202.0, 240.0, 201.0, 240.0, 6e9, 26000000),
                ('000002.SZ', '000002', 'SZ', 'SZ_MAIN', 20200102, 10.0, 10.2, 9.9, 10.0, 1e8, 10000000)
            """,
            [trade_date, trade_date],
        )
        con.execute(
            """
            CREATE TABLE index_daily (
                ts_code VARCHAR, symbol VARCHAR, market VARCHAR, board VARCHAR,
                trade_date INTEGER, open DOUBLE, high DOUBLE, low DOUBLE, close DOUBLE,
                amount DOUBLE, volume BIGINT
            )
            """
        )
        con.execute(
            """
            INSERT INTO index_daily VALUES
                ('000001.SH', '000001', 'SH', 'INDEX', 20200102, 3050.0, 3090.0, 3040.0, 3085.0, 3e11, 200000000),
                ('000001.SH', '000001', 'SH', 'INDEX', 20261215, 3600.0, 3620.0, 3590.0, 3610.0, 6e11, 400000000),
                ('000001.SH', '000001', 'SH', 'INDEX', ?, 3610.0, 3640.0, 3605.0, 3622.0, 6.5e11, 410000000)
            """,
            [trade_date],
        )
        con.execute(
            """
            CREATE TABLE board_daily (
                ts_code VARCHAR, symbol VARCHAR, market VARCHAR, board VARCHAR,
                trade_date INTEGER, open DOUBLE, high DOUBLE, low DOUBLE, close DOUBLE,
                amount DOUBLE, volume BIGINT
            )
            """
        )
        con.execute(
            """
            INSERT INTO board_daily VALUES
                ('880381.TDX', '880381', 'ZS', 'SECTOR_INDEX', ?, 2000.0, 2100.0, 1990.0, 2080.0, 5e10, 30000000),
                ('880005.TDX', '880005', 'ZS', 'SECTOR_INDEX', ?, 1500.0, 3000.0, 1200.0, 1800.0, 1e12, 800000000)
            """,
            [trade_date, trade_date],
        )
        con.execute(
            """
            CREATE TABLE instrument_summary (
                ts_code VARCHAR, symbol VARCHAR, market VARCHAR, board VARCHAR,
                asset_type VARCHAR, first_date INTEGER, last_date INTEGER, bar_count INTEGER,
                latest_close DOUBLE, latest_amount DOUBLE, latest_volume BIGINT
            )
            """
        )
        con.execute(
            """
            INSERT INTO instrument_summary VALUES
                ('600519.SH', '600519', 'SH', 'SH_MAIN', 'stock', 20261215, ?, 2, 1650.0, 4e9, 2500000),
                ('300750.SZ', '300750', 'SZ', 'CHINEXT', 'stock', 20261215, ?, 2, 240.0, 6e9, 26000000),
                ('000002.SZ', '000002', 'SZ', 'SZ_MAIN', 'stock', 20200102, 20200102, 1, 10.0, 1e8, 10000000),
                ('000001.SH', '000001', 'SH', 'INDEX', 'index', 20200102, ?, 3, 3622.0, 6.5e11, 410000000),
                ('880381.TDX', '880381', 'ZS', 'SECTOR_INDEX', 'sector_index', ?, ?, 1, 2080.0, 5e10, 30000000),
                ('880005.TDX', '880005', 'ZS', 'SECTOR_INDEX', 'sector_index', ?, ?, 1, 1800.0, 1e12, 800000000)
            """,
            [trade_date, trade_date, trade_date, trade_date, trade_date, trade_date, trade_date],
        )
        con.execute(
            """
            CREATE TABLE adj_factor (
                ts_code VARCHAR, trade_date INTEGER, hfq_factor DOUBLE, qfq_factor DOUBLE
            )
            """
        )
        con.execute(
            """
            INSERT INTO adj_factor VALUES
                ('600519.SH', 20261215, 2.0, 1.0),
                ('600519.SH', ?, 2.0, 1.0),
                ('300750.SZ', 20261215, 1.5, 1.0),
                ('300750.SZ', ?, 1.5, 1.0),
                ('000002.SZ', 20200102, 1.0, 1.0)
            """,
            [trade_date, trade_date],
        )
        con.execute(
            """
            CREATE TABLE sync_log (
                synced_at VARCHAR, status VARCHAR, rust_elapsed_ms BIGINT,
                duckdb_elapsed_ms BIGINT, stock_rows BIGINT, index_rows BIGINT,
                board_rows BIGINT, instrument_count BIGINT, latest_trade_date INTEGER
            )
            """
        )
        con.execute(
            "INSERT INTO sync_log VALUES ('2026-12-16T16:00:00Z', 'OK', 100, 50, 5, 3, 2, 6, ?)",
            [trade_date],
        )
    finally:
        con.close()


def _build_fixture_tdx_zips(tdx_raw_dir: Path) -> None:
    zips = tdx_raw_dir / "zips"
    zips.mkdir(parents=True, exist_ok=True)

    zhb_buf = io.BytesIO()
    with zipfile.ZipFile(zhb_buf, "w") as zhb:
        zhb.writestr("tdxzs3.cfg", "白酒|880381|2|1|1|T030501\n白酒概念|880564|4|1|0|白酒概念\n".encode("gbk"))

    with zipfile.ZipFile(zips / "gbbq.zip", "w") as gzf:
        gzf.writestr("zhb.zip", zhb_buf.getvalue())
        gzf.writestr(
            "infoharbor_block.dat",
            "#GN_白酒概念,1,880564,20100101,20261216,,\n1#600519,\n".encode("gbk"),
        )

    with zipfile.ZipFile(zips / "base.zip", "w") as bzf:
        bzf.writestr("tdxhy.cfg", "1|600519|T030501|||X210205\n".encode("gbk"))


class TestMarketL1(unittest.TestCase):
    def test_statutory_limit_pct_rules(self) -> None:
        self.assertEqual(_statutory_limit_pct("SH_MAIN", False, 20261216), 10.0)
        self.assertEqual(_statutory_limit_pct("SH_MAIN", True, 20261216), 5.0)
        self.assertEqual(_statutory_limit_pct("CHINEXT", False, 20200823), 10.0)
        self.assertEqual(_statutory_limit_pct("CHINEXT", True, 20200823), 5.0)
        self.assertEqual(_statutory_limit_pct("CHINEXT", False, 20200824), 20.0)
        self.assertEqual(_statutory_limit_pct("CHINEXT", True, 20261216), 20.0)

    def test_read_only_sql_validator_blocks_writes(self) -> None:
        self.assertEqual(validate_read_only_sql("SELECT COUNT(*) FROM daily_bar;"), "SELECT COUNT(*) FROM daily_bar")
        self.assertEqual(validate_read_only_sql("WITH x AS (SELECT 1) SELECT * FROM x"), "WITH x AS (SELECT 1) SELECT * FROM x")
        for bad in [
            "DELETE FROM daily_bar",
            "DROP TABLE stock_basic",
            "INSERT INTO sync_log VALUES ('a','b',1,1,1,1,1,1,1)",
            "SELECT 1; DROP TABLE daily_bar",
            "PRAGMA database_list",
            "COPY daily_bar TO '/tmp/x.csv'",
        ]:
            with self.assertRaises(ValueError, msg=bad):
                validate_read_only_sql(bad)

    def test_l1_sync_is_idempotent_and_preserves_historical_snapshots(self) -> None:
        em_fixture = [
            {
                "ts_code": "600519.SH",
                "symbol": "600519",
                "market": "SH",
                "board": "SH_MAIN",
                "name": "贵州茅台",
                "is_st": False,
                "is_suspended": False,
                "close": 1650.0,
                "change_pct": 10.0,
                "turnover_rate": 0.2,
                "pe_dynamic": 22.0,
                "total_mv": 2.0e12,
                "float_mv": 2.0e12,
                "pb": 8.0,
                "total_shares": 1.25e9,
                "float_shares": 1.25e9,
                "pe_ttm": 21.5,
            },
            {
                "ts_code": "300750.SZ",
                "symbol": "300750",
                "market": "SZ",
                "board": "CHINEXT",
                "name": "宁德时代",
                "is_st": False,
                "is_suspended": False,
                "close": 240.0,
                "change_pct": 20.0,
                "turnover_rate": 1.1,
                "pe_dynamic": 18.0,
                "total_mv": 1.0e12,
                "float_mv": 9.0e11,
                "pb": 4.2,
                "total_shares": 4.4e9,
                "float_shares": 3.9e9,
                "pe_ttm": 17.5,
            },
        ]
        zt_fixture = pd.DataFrame(
            [
                {
                    "symbol": "600519",
                    "name": "贵州茅台",
                    "trade_date": "2026-12-16",
                    "close": 1650.0,
                    "change_pct": 10.0,
                    "amount": 4e9,
                    "turnover_rate": 0.2,
                    "seal_amount": 5e8,
                    "first_limit_time": "10:05:00",
                    "last_limit_time": "10:05:00",
                    "break_count": 0,
                    "limit_up_stats": "1天1板",
                    "streak_count": 1,
                    "industry": "酿酒行业",
                    "source": "eastmoney_push2ex_zt_pool",
                }
            ]
        )

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db_path = tmp_path / "market.duckdb"
            tdx_raw = tmp_path / "tdx"
            _build_fixture_db(db_path, trade_date=20261216)
            _build_fixture_tdx_zips(tdx_raw)

            with (
                patch("src.data.market_l1_sync.fetch_sina_trade_calendar", return_value=[20200102, 20261215, 20261216]),
                patch("src.data.market_l1_sync.fetch_exchange_stock_names", return_value={"600519": "贵州茅台", "300750": "宁德时代"}),
                patch("src.data.market_l1_sync.fetch_em_main_gem_snapshot", return_value=em_fixture),
                patch("src.data.market_l1_sync.fetch_limit_up_pool_eastmoney_direct", return_value=zt_fixture),
            ):
                res1 = sync_l1_standard_layer(db_path, tdx_raw, include_em_valuation=True)
                res2 = sync_l1_standard_layer(db_path, tdx_raw, include_em_valuation=True)

            self.assertTrue(res1["ok"])
            self.assertTrue(res2["ok"])
            self.assertEqual(res1["stock_basic_total"], 3)
            self.assertEqual(res1["stock_basic_named"], 2)  # delisted 000002.SZ stays NULL, never fabricated

            audit = run_market_audit(db_path)
            self.assertTrue(audit["passed"], audit)
            for tbl, dups in audit["pk_duplicate_counts"].items():
                self.assertEqual(dups, 0, f"Duplicate PKs in {tbl}")

            # Verify historical snapshot is preserved when a new trading day arrives
            con = duckdb.connect(str(db_path))
            try:
                con.execute(
                    "INSERT INTO daily_bar VALUES ('600519.SH', '600519', 'SH', 'SH_MAIN', 20261217, 1650.0, 1660.0, 1640.0, 1655.0, 3e9, 1800000)"
                )
                con.execute("INSERT INTO adj_factor VALUES ('600519.SH', 20261217, 2.0, 1.0)")
                con.execute(
                    "INSERT INTO index_daily VALUES ('000001.SH', '000001', 'SH', 'INDEX', 20261217, 3622.0, 3650.0, 3620.0, 3640.0, 6e11, 400000000)"
                )
            finally:
                con.close()

            with (
                patch("src.data.market_l1_sync.fetch_sina_trade_calendar", return_value=[20200102, 20261215, 20261216, 20261217]),
                patch("src.data.market_l1_sync.fetch_exchange_stock_names", return_value={"600519": "贵州茅台", "300750": "宁德时代"}),
                patch("src.data.market_l1_sync.fetch_em_main_gem_snapshot", return_value=em_fixture),
                patch("src.data.market_l1_sync.fetch_limit_up_pool_eastmoney_direct", return_value=zt_fixture),
            ):
                sync_l1_standard_layer(db_path, tdx_raw)

            audit2 = run_market_audit(db_path)
            self.assertTrue(audit2["passed"], audit2)
            self.assertEqual(
                audit2["coverage"]["board_member_snapshot"]["snapshot_dates"],
                [20261216, 20261217],
            )

            # Verify read-only SQL & CLI commands
            sql_res = execute_read_only_sql(db_path, "SELECT ts_code, name, list_status FROM stock_basic ORDER BY ts_code")
            self.assertEqual(sql_res["row_count"], 3)
            self.assertIsNone(sql_res["rows"][0]["name"])
            self.assertEqual(sql_res["rows"][0]["list_status"], "D")

            self.assertEqual(market_cli_main(["status", "--db", str(db_path), "--json"]), 0)
            self.assertEqual(market_cli_main(["stock", "600519", "--db", str(db_path), "--json"]), 0)
            self.assertEqual(market_cli_main(["board", "白酒", "--db", str(db_path), "--json"]), 0)
            self.assertEqual(market_cli_main(["sql", "DROP TABLE daily_bar", "--db", str(db_path), "--json"]), 1)


if __name__ == "__main__":
    unittest.main()
