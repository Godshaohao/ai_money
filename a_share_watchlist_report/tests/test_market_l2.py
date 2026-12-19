from __future__ import annotations

import json
import math
from pathlib import Path
import tempfile
import unittest

import duckdb
import numpy as np
import pandas as pd

from src.cli.market import main as market_cli_main
from src.data.market_audit import run_market_audit
from src.data.market_l2_factors import compute_l2_factors


def _make_trade_dates(n: int = 45, start: int = 20260105) -> list[int]:
    dates = pd.bdate_range(str(start), periods=n)
    return [int(d.strftime("%Y%m%d")) for d in dates]


def _seed_l0_l1_fixture(db_path: Path, dates: list[int]) -> None:
    """Create a rich synthetic L0+L1 database covering normal stocks, ex-dividend, streak limit-ups, IPO, and suspension."""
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
            CREATE TABLE adj_factor (
                ts_code VARCHAR, trade_date INTEGER, hfq_factor DOUBLE, qfq_factor DOUBLE
            )
            """
        )
        con.execute(
            """
            CREATE TABLE share_capital (
                ts_code VARCHAR, symbol VARCHAR, market VARCHAR, change_date INTEGER,
                category UTINYINT, prev_float_10k DOUBLE, prev_total_10k DOUBLE,
                post_float_10k DOUBLE, post_total_10k DOUBLE
            )
            """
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
            CREATE TABLE board_daily (
                ts_code VARCHAR, symbol VARCHAR, market VARCHAR, board VARCHAR,
                trade_date INTEGER, open DOUBLE, high DOUBLE, low DOUBLE, close DOUBLE,
                amount DOUBLE, volume BIGINT
            )
            """
        )
        con.execute(
            """
            CREATE TABLE board_basic (
                board_id VARCHAR, symbol VARCHAR, name VARCHAR, board_type VARCHAR,
                source VARCHAR, tdx_key VARCHAR, level INTEGER, updated_at VARCHAR
            )
            """
        )
        con.execute(
            """
            CREATE TABLE board_member_snapshot (
                snapshot_date INTEGER, board_id VARCHAR, ts_code VARCHAR, symbol VARCHAR,
                source VARCHAR, relation_type VARCHAR
            )
            """
        )
        con.execute(
            """
            CREATE TABLE stock_basic (
                ts_code VARCHAR, symbol VARCHAR, market VARCHAR, board VARCHAR,
                name VARCHAR, is_st BOOLEAN, list_status VARCHAR,
                first_trade_date INTEGER, last_trade_date INTEGER, bar_count INTEGER,
                source VARCHAR, updated_at VARCHAR
            )
            """
        )
        con.execute(
            """
            CREATE TABLE stock_status_snapshot (
                snapshot_date INTEGER, ts_code VARCHAR, symbol VARCHAR, name VARCHAR,
                board VARCHAR, is_st BOOLEAN, is_suspended BOOLEAN, list_status VARCHAR,
                limit_pct DOUBLE, source VARCHAR
            )
            """
        )
        con.execute(
            """
            CREATE TABLE limit_pool (
                trade_date INTEGER, ts_code VARCHAR, symbol VARCHAR, name VARCHAR,
                close DOUBLE, change_pct DOUBLE, amount DOUBLE, turnover_rate DOUBLE,
                seal_amount DOUBLE, first_limit_time VARCHAR, last_limit_time VARCHAR,
                break_count INTEGER, limit_up_stats VARCHAR, streak_count INTEGER,
                industry VARCHAR, source VARCHAR
            )
            """
        )
        con.execute(
            """
            CREATE TABLE trade_calendar (
                trade_date INTEGER, is_open BOOLEAN, prev_trade_date INTEGER, source VARCHAR
            )
            """
        )
        con.execute(
            """
            CREATE TABLE table_metadata (
                table_name VARCHAR PRIMARY KEY, layer VARCHAR, primary_key VARCHAR,
                source VARCHAR, unit_notes VARCHAR, history_policy VARCHAR,
                coverage_start_date INTEGER, coverage_end_date INTEGER,
                row_count BIGINT, updated_at VARCHAR
            )
            """
        )

        # Calendar & HS300 + SSE index
        prev_d = None
        for i, d in enumerate(dates):
            con.execute("INSERT INTO trade_calendar VALUES (?, TRUE, ?, 'test')", [d, prev_d])
            idx_c = 4000.0 * (1.0 + 0.001 * i)
            con.execute(
                "INSERT INTO index_daily VALUES ('000300.SH','000300','SH','INDEX',?,?,?,?,?,?,?)",
                [d, idx_c * 0.999, idx_c * 1.005, idx_c * 0.995, idx_c, 3e11, 100000000],
            )
            con.execute(
                "INSERT INTO index_daily VALUES ('000001.SH','000001','SH','INDEX',?,?,?,?,?,?,?)",
                [d, idx_c * 0.9, idx_c * 0.905, idx_c * 0.895, idx_c * 0.9, 5e11, 200000000],
            )
            prev_d = d

        # Stock A (600001.SH): smooth trend + 2-for-1 split on day 25 + 3-day limit-up streak on days 38,39,40
        bars_a = []
        adjs_a = []
        p = 10.0
        hfq = 1.0
        for i, d in enumerate(dates):
            if i == 25:
                # 10-for-10 split: raw price halves, hfq_factor doubles -> hfq_close stays continuous!
                p = round(p / 2.0, 2)
                hfq = 2.0
            if i in (38, 39, 40):
                p = round(p * 1.10, 2)
            elif i == 41:
                p = round(p * 1.03, 2)  # next day profit effect after limit-up
            elif i > 0:
                p = round(p * (1.005 + (0.002 if i % 3 == 0 else -0.001)), 2)
            o = round(p * 0.99, 2)
            h = round(max(p, o) * 1.01, 2)
            l = round(min(p, o) * 0.98, 2)
            vol = 10_000_000 + i * 100_000
            amt = round(p * vol, 2)
            bars_a.append(("600001.SH", "600001", "SH", "SH_MAIN", d, o, h, l, p, amt, vol))
            adjs_a.append(("600001.SH", d, hfq, hfq / 2.0))

        # Stock B (300001.SZ): ChiNext stock with 20% limit-up on day 38, then drops on day 39; suspended on days 20..22
        bars_b = []
        adjs_b = []
        pb = 20.0
        for i, d in enumerate(dates):
            if i in (20, 21, 22):
                continue  # suspended
            if i == 38:
                pb = round(pb * 1.20, 2)
            elif i == 39:
                pb = round(pb * 0.95, 2)
            elif i > 0:
                pb = round(pb * 0.998, 2)
            o = round(pb * 0.995, 2)
            h = round(max(pb, o) * 1.005, 2)
            l = round(min(pb, o) * 0.99, 2)
            vol = 5_000_000
            amt = round(pb * vol, 2)
            bars_b.append(("300001.SZ", "300001", "SZ", "CHINEXT", d, o, h, l, pb, amt, vol))
            adjs_b.append(("300001.SZ", d, 1.0, 1.0))

        # Stock C (000001.SZ): New IPO listed only on the last 5 trading days (insufficient history -> NULL)
        bars_c = []
        adjs_c = []
        pc = 15.0
        for idx, d in enumerate(dates[-5:]):
            pc = round(pc * 1.02, 2)
            bars_c.append(("000001.SZ", "000001", "SZ", "SZ_MAIN", d, pc * 0.99, pc * 1.01, pc * 0.98, pc, pc * 2e6, 2_000_000))
            adjs_c.append(("000001.SZ", d, 1.0, 1.0))

        con.executemany("INSERT INTO daily_bar VALUES (?,?,?,?,?,?,?,?,?,?,?)", bars_a + bars_b + bars_c)
        con.executemany("INSERT INTO adj_factor VALUES (?,?,?,?)", adjs_a + adjs_b + adjs_c)
        con.executemany(
            "INSERT INTO share_capital VALUES (?,?,?,?,?,?,?,?,?)",
            [
                ("600001.SH", "600001", "SH", dates[0], 5, 100000.0, 100000.0, 100000.0, 100000.0),
                ("300001.SZ", "300001", "SZ", dates[0], 5, 50000.0, 60000.0, 50000.0, 60000.0),
                ("000001.SZ", "000001", "SZ", dates[-5], 5, 20000.0, 20000.0, 20000.0, 20000.0),
            ],
        )
        con.executemany(
            "INSERT INTO stock_basic VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                ("600001.SH", "600001", "SH", "SH_MAIN", "测试龙头", False, "L", dates[0], dates[-1], len(bars_a), "test", "2026-01-01"),
                ("300001.SZ", "300001", "SZ", "CHINEXT", "创业样本", False, "L", dates[0], dates[-1], len(bars_b), "test", "2026-01-01"),
                ("000001.SZ", "000001", "SZ", "SZ_MAIN", "次新样本", False, "L", dates[-5], dates[-1], len(bars_c), "test", "2026-01-01"),
            ],
        )
        # Status snapshot exists ONLY for last 2 dates (so earlier dates flag is_historical_st_approx=True)
        for d in dates[-2:]:
            con.executemany(
                "INSERT INTO stock_status_snapshot VALUES (?,?,?,?,?,?,?,?,?,?)",
                [
                    (d, "600001.SH", "600001", "测试龙头", "SH_MAIN", False, False, "L", 10.0, "test"),
                    (d, "300001.SZ", "300001", "创业样本", "CHINEXT", False, False, "L", 20.0, "test"),
                    (d, "000001.SZ", "000001", "次新样本", "SZ_MAIN", False, False, "L", 10.0, "test"),
                ],
            )

        # Boards: 1 industry, 1 concept, 1 stat (must be excluded from board_factors_daily)
        con.executemany(
            "INSERT INTO board_basic VALUES (?,?,?,?,?,?,?,?)",
            [
                ("880381.TDX", "880381", "白酒", "industry", "tdx", "T030501", 1, "2026-01-01"),
                ("880564.TDX", "880564", "白酒概念", "concept", "tdx", "白酒概念", 0, "2026-01-01"),
                ("880005.TDX", "880005", "涨跌家数统计指数", "stat", "tdx", "", 0, "2026-01-01"),
            ],
        )
        for i, d in enumerate(dates):
            bc = 1000.0 * (1.0 + 0.004 * i)
            con.execute(
                "INSERT INTO board_daily VALUES ('880381.TDX','880381','ZS','SECTOR_INDEX',?,?,?,?,?,?,?)",
                [d, bc * 0.99, bc * 1.01, bc * 0.98, bc, 5e9 * (1 + 0.01 * i), 1000000],
            )
            con.execute(
                "INSERT INTO board_daily VALUES ('880564.TDX','880564','ZS','SECTOR_INDEX',?,?,?,?,?,?,?)",
                [d, bc * 0.98, bc * 1.02, bc * 0.97, bc * 1.01, 6e9, 1200000],
            )
            con.execute(
                "INSERT INTO board_daily VALUES ('880005.TDX','880005','ZS','SECTOR_INDEX',?,?,?,?,?,?,?)",
                [d, 1000, 2000, 500, 1500, 1e12, 99999999],
            )

        # Point-in-time board_member_snapshot ONLY on the last date!
        con.executemany(
            "INSERT INTO board_member_snapshot VALUES (?,?,?,?,?,?)",
            [
                (dates[-1], "880381.TDX", "600001.SH", "600001", "tdx", "industry"),
                (dates[-1], "880381.TDX", "300001.SZ", "300001", "tdx", "industry"),
                (dates[-1], "880564.TDX", "600001.SH", "600001", "tdx", "concept"),
            ],
        )

        # Official limit_pool snapshot for day 40 (3-board streak for 600001.SH)
        con.execute(
            """
            INSERT INTO limit_pool VALUES (
                ?, '600001.SH', '600001', '测试龙头', 10.0, 10.0, 1e8, 1.5, 5e7,
                '09:31:00', '09:31:00', 0, '3天3板', 3, '白酒', 'test'
            )
            """,
            [dates[40]],
        )
    finally:
        con.close()


class TestMarketL2(unittest.TestCase):
    def test_full_vs_incremental_exact_equivalence_and_zero_duplicates(self) -> None:
        dates = _make_trade_dates(45)
        with tempfile.TemporaryDirectory() as tmp:
            db_full = Path(tmp) / "full.duckdb"
            db_inc = Path(tmp) / "inc.duckdb"
            _seed_l0_l1_fixture(db_full, dates)
            _seed_l0_l1_fixture(db_inc, dates)

            res_full = compute_l2_factors(db_full, mode="full", full_start_date=dates[0])
            self.assertTrue(res_full["ok"])

            # Incremental: build up to day 34, then incrementally update day 35..44, then re-run day 44 (idempotency)
            compute_l2_factors(db_inc, mode="range", from_date=dates[0], to_date=dates[34])
            compute_l2_factors(db_inc, mode="incremental")
            compute_l2_factors(db_inc, mode="incremental")  # duplicate run must yield 0 dup keys

            audit_inc = run_market_audit(db_inc)
            self.assertTrue(audit_inc["passed"], audit_inc)
            for tbl, dups in audit_inc["pk_duplicate_counts"].items():
                self.assertEqual(dups, 0, f"Duplicate PKs in {tbl}")

            con_f = duckdb.connect(str(db_full), read_only=True)
            con_i = duckdb.connect(str(db_inc), read_only=True)
            try:
                for tbl, order_col in [
                    ("stock_factors_daily", "trade_date, ts_code"),
                    ("board_factors_daily", "trade_date, board_id"),
                    ("board_breadth_daily", "trade_date, board_id"),
                    ("market_metrics_daily", "trade_date"),
                    ("limit_ladder_daily", "trade_date, ts_code"),
                ]:
                    df_f = con_f.execute(f'SELECT * FROM "{tbl}" ORDER BY {order_col}').fetchdf()
                    df_i = con_i.execute(f'SELECT * FROM "{tbl}" ORDER BY {order_col}').fetchdf()
                    self.assertEqual(len(df_f), len(df_i), f"Row count mismatch in {tbl}")
                    for col in df_f.columns:
                        s_f, s_i = df_f[col], df_i[col]
                        if pd.api.types.is_numeric_dtype(s_f) and not pd.api.types.is_bool_dtype(s_f):
                            np.testing.assert_allclose(
                                s_f.to_numpy(dtype=float, na_value=np.nan),
                                s_i.to_numpy(dtype=float, na_value=np.nan),
                                rtol=1e-9,
                                atol=1e-9,
                                equal_nan=True,
                                err_msg=f"Numeric mismatch in {tbl}.{col}",
                            )
                        else:
                            self.assertEqual(
                                s_f.where(s_f.notna(), None).tolist(),
                                s_i.where(s_i.notna(), None).tolist(),
                                f"Value mismatch in {tbl}.{col}",
                            )
            finally:
                con_f.close()
                con_i.close()

    def test_independent_pandas_reference_and_edge_cases(self) -> None:
        dates = _make_trade_dates(45)
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "ref.duckdb"
            _seed_l0_l1_fixture(db, dates)
            compute_l2_factors(db, mode="full", full_start_date=dates[0])

            con = duckdb.connect(str(db), read_only=True)
            try:
                # 1. Cross-check Stock A (600001.SH) with split on day 25 & 3-board streak on days 38..40
                raw_a = con.execute(
                    """
                    SELECT d.trade_date, d.open, d.high, d.low, d.close, a.hfq_factor
                    FROM daily_bar d JOIN adj_factor a ON a.ts_code=d.ts_code AND a.trade_date=d.trade_date
                    WHERE d.ts_code='600001.SH' ORDER BY d.trade_date
                    """
                ).fetchdf()
                sf_a = con.execute(
                    "SELECT * FROM stock_factors_daily WHERE ts_code='600001.SH' ORDER BY trade_date"
                ).fetchdf()

                hfq_c = raw_a["close"] * raw_a["hfq_factor"]
                hfq_h = raw_a["high"] * raw_a["hfq_factor"]
                hfq_l = raw_a["low"] * raw_a["hfq_factor"]
                ref_ret1 = hfq_c.pct_change(1)
                ref_ret20 = hfq_c.pct_change(20)
                ref_ma20 = hfq_c.rolling(20).mean()
                ref_vol10 = ref_ret1.rolling(10).std(ddof=1)
                ref_prev_h20 = hfq_h.shift(1).rolling(20).max()
                ref_breakout20 = hfq_c > ref_prev_h20

                # On split day 25, hfq ret_1d must NOT show -50% crash!
                self.assertGreater(sf_a.loc[25, "ret_1d"], -0.05)
                np.testing.assert_allclose(sf_a["ret_1d"].to_numpy(dtype=float), ref_ret1.to_numpy(dtype=float), rtol=1e-9, atol=1e-9, equal_nan=True)
                np.testing.assert_allclose(sf_a["ret_20d"].to_numpy(dtype=float), ref_ret20.to_numpy(dtype=float), rtol=1e-9, atol=1e-9, equal_nan=True)
                np.testing.assert_allclose(sf_a["ma20"].to_numpy(dtype=float), ref_ma20.to_numpy(dtype=float), rtol=1e-9, atol=1e-9, equal_nan=True)
                np.testing.assert_allclose(sf_a["volatility_10d"].to_numpy(dtype=float), ref_vol10.to_numpy(dtype=float), rtol=1e-9, atol=1e-9, equal_nan=True)
                self.assertEqual(bool(sf_a.loc[38, "breakout_20d"]), bool(ref_breakout20.loc[38]))

                # Verify 3-board streak on days 38, 39, 40 and promotion rate on day 39
                self.assertEqual(int(sf_a.loc[38, "streak_limit_up"]), 1)
                self.assertEqual(int(sf_a.loc[39, "streak_limit_up"]), 2)
                self.assertEqual(int(sf_a.loc[40, "streak_limit_up"]), 3)
                self.assertEqual(int(sf_a.loc[41, "streak_limit_up"]), 0)

                # On day 38, both 600001.SH (10%) and 300001.SZ (20%) hit first-board; on day 39 only 600001.SH promoted -> 50%!
                mm39 = con.execute(
                    "SELECT first_to_second_rate, prev_limit_up_next_ret FROM market_metrics_daily WHERE trade_date=?",
                    [dates[39]],
                ).fetchone()
                self.assertAlmostEqual(mm39[0], 0.5, places=6)

                # 2. New IPO (000001.SZ with only 5 bars) MUST have NULL (not 0!) for ret_20d, ma20, breakout_20d, pos_20d
                ipo_row = con.execute(
                    "SELECT ret_20d, ma20, breakout_20d, pos_20d FROM stock_factors_daily WHERE ts_code='000001.SZ' AND trade_date=?",
                    [dates[-1]],
                ).fetchone()
                self.assertEqual(ipo_row, (None, None, None, None))

                # 3. stat board (880005.TDX) must be excluded from board_factors_daily
                stat_cnt = con.execute(
                    "SELECT COUNT(*) FROM board_factors_daily WHERE board_id='880005.TDX'"
                ).fetchone()[0]
                self.assertEqual(stat_cnt, 0)

                # 4. board_breadth_daily MUST ONLY have rows for dates[-1] (the only date with real board_member_snapshot)
                breadth_dates = [
                    r[0]
                    for r in con.execute("SELECT DISTINCT trade_date FROM board_breadth_daily ORDER BY trade_date").fetchall()
                ]
                self.assertEqual(breadth_dates, [dates[-1]])
            finally:
                con.close()

    def test_zero_future_data_leakage(self) -> None:
        dates = _make_trade_dates(45)
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "pit.duckdb"
            _seed_l0_l1_fixture(db, dates[:-1])  # Up to T = dates[-2]
            compute_l2_factors(db, mode="full", full_start_date=dates[0])

            con = duckdb.connect(str(db))
            try:
                before_t = con.execute(
                    "SELECT * FROM stock_factors_daily WHERE trade_date=? ORDER BY ts_code",
                    [dates[-2]],
                ).fetchdf()

                # Append future day T+1 with a huge 10x jump AND a new future corporate action (hfq_factor=10.0 on T+1)
                future_d = dates[-1]
                con.execute(
                    "INSERT INTO daily_bar VALUES ('600001.SH','600001','SH','SH_MAIN',?,50.0,60.0,45.0,55.0,9e9,90000000)",
                    [future_d],
                )
                con.execute("INSERT INTO adj_factor VALUES ('600001.SH', ?, 10.0, 1.0)", [future_d])
                con.execute(
                    "INSERT INTO index_daily VALUES ('000300.SH','000300','SH','INDEX',?,4200,4300,4100,4250,4e11,120000000)",
                    [future_d],
                )
                con.execute(
                    "INSERT INTO index_daily VALUES ('000001.SH','000001','SH','INDEX',?,3800,3900,3750,3850,6e11,220000000)",
                    [future_d],
                )
            finally:
                con.close()

            # Recompute full from scratch including future day T+1
            compute_l2_factors(db, mode="full", full_start_date=dates[0])

            con = duckdb.connect(str(db), read_only=True)
            try:
                after_t = con.execute(
                    "SELECT * FROM stock_factors_daily WHERE trade_date=? ORDER BY ts_code",
                    [dates[-2]],
                ).fetchdf()
            finally:
                con.close()

            # Every single factor at T MUST remain identical after adding T+1!
            for col in before_t.columns:
                s1, s2 = before_t[col], after_t[col]
                if pd.api.types.is_numeric_dtype(s1) and not pd.api.types.is_bool_dtype(s1):
                    np.testing.assert_allclose(
                        s1.to_numpy(dtype=float, na_value=np.nan),
                        s2.to_numpy(dtype=float, na_value=np.nan),
                        rtol=1e-12,
                        atol=1e-12,
                        equal_nan=True,
                        err_msg=f"Future data leaked into {col} at T!",
                    )
                else:
                    self.assertEqual(
                        s1.where(s1.notna(), None).tolist(),
                        s2.where(s2.notna(), None).tolist(),
                        f"Future data leaked into {col} at T!",
                    )

    def test_l2_cli_commands_and_json_contract(self) -> None:
        dates = _make_trade_dates(45)
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "cli.duckdb"
            _seed_l0_l1_fixture(db, dates)
            compute_l2_factors(db, mode="full", full_start_date=dates[0])

            for argv in [
                ["factors", "600001", "--days", "5", "--db", str(db), "--json"],
                ["scan", "--date", "latest", "--sort", "ret_20d", "--limit", "5", "--db", str(db), "--json"],
                ["sentiment", "--days", "10", "--db", str(db), "--json"],
                ["rotation", "--board-type", "industry", "--days", "5", "--db", str(db), "--json"],
                ["ladder", "--date", str(dates[40]), "--db", str(db), "--json"],
                ["review", "--date", "latest", "--db", str(db), "--json"],
            ]:
                rc = market_cli_main(argv)
                self.assertEqual(rc, 0, f"CLI failed for {argv}")


if __name__ == "__main__":
    unittest.main()
