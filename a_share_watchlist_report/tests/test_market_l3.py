from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

import duckdb

from src.cli.market import main as market_cli_main
from src.data.market_audit import run_market_audit
from src.data.market_l2_factors import compute_l2_factors
from src.market_l3.backtest_engine import BacktestCosts, run_constrained_backtest
from src.market_l3.pipeline import sync_l3_research_layer
from tests.test_market_l2 import _make_trade_dates, _seed_l0_l1_fixture


class TestMarketL3(unittest.TestCase):
    def test_l3_pipeline_idempotent_and_cli_works(self) -> None:
        dates = _make_trade_dates(45)
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "l3.duckdb"
            _seed_l0_l1_fixture(db, dates)
            compute_l2_factors(db, mode="full", full_start_date=dates[0])

            r1 = sync_l3_research_layer(db, mode="full")
            r2 = sync_l3_research_layer(db, mode="incremental")
            self.assertTrue(r1["ok"])
            self.assertTrue(r2["ok"])

            audit = run_market_audit(db)
            self.assertTrue(audit["passed"], audit)
            for tbl, dups in audit["pk_duplicate_counts"].items():
                self.assertEqual(dups, 0, f"Duplicate PKs in {tbl}")

            # Verify BOARD_LEADER only appears on dates[-1] (the ONLY date with board_member_snapshot)
            con = duckdb.connect(str(db), read_only=True)
            try:
                bl_dates = [
                    r[0]
                    for r in con.execute(
                        "SELECT DISTINCT trade_date FROM leader_candidates_daily WHERE leader_role IN ('BOARD_LEADER', 'CATCHUP_LEADER')"
                    ).fetchall()
                ]
                for dt in bl_dates:
                    self.assertEqual(dt, dates[-1])
            finally:
                con.close()

            # CLI checks
            for argv in [
                ["cycle", "--days", "10", "--db", str(db), "--json"],
                ["board-states", "--board-type", "industry", "--db", str(db), "--json"],
                ["leaders", "--role", "all", "--db", str(db), "--json"],
                ["backtest", "--strategy", "first_to_second", "--start", str(dates[0]), "--hold-days", "1", "--db", str(db), "--json"],
            ]:
                self.assertEqual(market_cli_main(argv), 0, f"CLI failed for {argv}")

    def test_backtest_enforces_t_plus_1_limit_locks_suspension_and_costs(self) -> None:
        """Verify exact A-share constraints:
        1. Signal on day T -> T+1 one-word limit-up MUST be blocked (unbuyable).
        2. Signal on day T -> T+1 suspended MUST be blocked.
        3. Signal on day T -> T+1 normal open fills; if T+2 is one-word limit-down, exit MUST delay to T+3!
        4. Round-trip costs deducted accurately.
        5. hold_days < 1 rejected.
        """
        dates = [20260105, 20260106, 20260107, 20260108, 20260109]
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "bt.duckdb"
            con = duckdb.connect(str(db))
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
                con.execute("CREATE TABLE adj_factor (ts_code VARCHAR, trade_date INTEGER, hfq_factor DOUBLE, qfq_factor DOUBLE)")
                con.execute(
                    """
                    CREATE TABLE stock_basic (
                        ts_code VARCHAR, symbol VARCHAR, market VARCHAR, board VARCHAR,
                        name VARCHAR, is_st BOOLEAN, list_status VARCHAR
                    )
                    """
                )
                con.execute(
                    "CREATE TABLE stock_status_snapshot (snapshot_date INTEGER, ts_code VARCHAR, is_st BOOLEAN)"
                )
                con.execute(
                    """
                    CREATE TABLE stock_factors_daily (
                        trade_date INTEGER, ts_code VARCHAR, symbol VARCHAR, board VARCHAR,
                        close DOUBLE, hfq_close DOUBLE, amount DOUBLE,
                        streak_limit_up INTEGER, body_ratio DOUBLE,
                        ret_20d_pct_rank DOUBLE, above_ma60 BOOLEAN, ma20_slope_5d DOUBLE,
                        drawdown_from_20d_high DOUBLE, vol_ratio_5d DOUBLE, amount_ma5 DOUBLE,
                        is_limit_up BOOLEAN, is_limit_down BOOLEAN, breakout_20d BOOLEAN,
                        above_ma5 BOOLEAN, above_ma20 BOOLEAN
                    )
                    """
                )

                # Three stocks ALL trigger first_to_second signal on day 1 (20260106):
                # - 600001.SH: day 2 (20260107) is ONE-WORD LIMIT-UP (11.00 -> 12.10 all day) -> MUST BE BLOCKED!
                # - 600002.SH: day 2 (20260107) is SUSPENDED (no row) -> MUST BE BLOCKED!
                # - 600003.SH: day 2 opens at 11.20 (buyable!), day 3 (20260108) is ONE-WORD LIMIT-DOWN (9.90) -> MUST DELAY EXIT to day 4 (20260109) close 9.50!
                bars = [
                    # 600001.SH
                    ("600001.SH", "600001", "SH", "SH_MAIN", 20260105, 10.0, 10.0, 10.0, 10.0, 3e8, 30000000),
                    ("600001.SH", "600001", "SH", "SH_MAIN", 20260106, 10.2, 11.0, 10.1, 11.0, 5e8, 45000000),
                    ("600001.SH", "600001", "SH", "SH_MAIN", 20260107, 12.1, 12.1, 12.1, 12.1, 1e8, 8000000),
                    ("600001.SH", "600001", "SH", "SH_MAIN", 20260108, 13.0, 13.3, 12.8, 13.2, 5e8, 38000000),
                    # 600002.SH (suspended on 20260107)
                    ("600002.SH", "600002", "SH", "SH_MAIN", 20260105, 10.0, 10.0, 10.0, 10.0, 3e8, 30000000),
                    ("600002.SH", "600002", "SH", "SH_MAIN", 20260106, 10.2, 11.0, 10.1, 11.0, 5e8, 45000000),
                    ("600002.SH", "600002", "SH", "SH_MAIN", 20260108, 11.0, 11.5, 10.8, 11.2, 4e8, 35000000),
                    # 600003.SH (buyable on 20260107 open=11.20 close=11.00; one-word limit-down on 20260108 at 9.90; unlocked on 20260109 close=9.50)
                    ("600003.SH", "600003", "SH", "SH_MAIN", 20260105, 10.0, 10.0, 10.0, 10.0, 3e8, 30000000),
                    ("600003.SH", "600003", "SH", "SH_MAIN", 20260106, 10.2, 11.0, 10.1, 11.0, 5e8, 45000000),
                    ("600003.SH", "600003", "SH", "SH_MAIN", 20260107, 11.2, 11.6, 10.9, 11.0, 6e8, 53000000),
                    ("600003.SH", "600003", "SH", "SH_MAIN", 20260108, 9.9, 9.9, 9.9, 9.9, 5e7, 5000000),
                    ("600003.SH", "600003", "SH", "SH_MAIN", 20260109, 9.4, 9.8, 9.2, 9.5, 4e8, 42000000),
                ]
                con.executemany("INSERT INTO daily_bar VALUES (?,?,?,?,?,?,?,?,?,?,?)", bars)
                con.executemany(
                    "INSERT INTO adj_factor VALUES (?,?,1.0,1.0)",
                    [(b[0], b[4]) for b in bars],
                )
                con.executemany(
                    "INSERT INTO stock_basic VALUES (?,?,?,?,?,FALSE,'L')",
                    [
                        ("600001.SH", "600001", "SH", "SH_MAIN", "一字涨停股"),
                        ("600002.SH", "600002", "SH", "SH_MAIN", "停牌股"),
                        ("600003.SH", "600003", "SH", "SH_MAIN", "跌停延迟股"),
                    ],
                )
                # Signals on 20260106
                for code in ("600001.SH", "600002.SH", "600003.SH"):
                    con.execute(
                        """
                        INSERT INTO stock_factors_daily VALUES (
                            20260106, ?, ?, 'SH_MAIN', 11.0, 11.0, 5e8,
                            1, 0.89, 0.9, TRUE, 0.02, -0.05, 0.8, 4e8,
                            TRUE, FALSE, TRUE, TRUE, TRUE
                        )
                        """,
                        [code, code[:6]],
                    )
            finally:
                con.close()

            with self.assertRaises(ValueError):
                run_constrained_backtest(db, "first_to_second", start_date=20260105, hold_days=0)

            costs = BacktestCosts(commission_rate=0.00025, stamp_duty_rate=0.0005, slippage_rate=0.001)
            res = run_constrained_backtest(
                db,
                strategy="first_to_second",
                start_date=20260105,
                end_date=20260109,
                hold_days=1,
                costs=costs,
            )
            ea = res["execution_audit"]
            self.assertEqual(ea["total_signals"], 3)
            self.assertEqual(ea["blocked_limit_up_open"], 1)   # 600001.SH blocked!
            self.assertEqual(ea["blocked_suspended"], 1)       # 600002.SH blocked!
            self.assertEqual(ea["filled_trades"], 1)           # Only 600003.SH filled!
            self.assertEqual(ea["delayed_limit_down_exits"], 1) # Delayed past 20260108 one-word limit-down to 20260109!

            # Exact net return check: buy 11.20 on 01-07 open, sell 9.50 on 01-09 close (NOT 9.90!)
            expected_net = (9.50 * (1 - 0.00025 - 0.0005 - 0.001)) / (11.20 * (1 + 0.00025 + 0.001)) - 1.0
            self.assertAlmostEqual(res["overall"]["mean_net_ret_pct"], expected_net * 100.0, places=2)


if __name__ == "__main__":
    unittest.main()
