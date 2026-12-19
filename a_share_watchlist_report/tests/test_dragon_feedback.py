from __future__ import annotations

import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import tempfile
import unittest

import duckdb

from src.cli.market import main as market_cli_main
from src.market_l3.dragon_feedback import compute_dragon_feedback
from src.market_l3.queries import query_dragon_feedback


def _create_dragon_fixture_db(db_path: Path, append_future_crash: bool = False) -> None:
    """Create a minimal L1+L2 fixture DB with:
    - Days 20261201..20261206: bull rally (002685.SZ climbs to 3-board high 12.00; 600001..600004 also strong)
    - Days 20261207..20261209: sharp A-kill crash on 002685.SZ (limit-down, one-word limit-down, limit-down)
      and 600001.SH, plus an ST stock 000999.SZ that crashes equally hard (must be excluded).
    - Optional day 20261210: catastrophic future crash (used to verify zero future leakage on 20261209).
    """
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
        con.execute("CREATE TABLE adj_factor (ts_code VARCHAR, trade_date INTEGER, hfq_factor DOUBLE, qfq_factor DOUBLE)")
        con.execute("CREATE TABLE stock_basic (ts_code VARCHAR, symbol VARCHAR, name VARCHAR, board VARCHAR, is_st BOOLEAN)")
        con.execute("CREATE TABLE stock_status_snapshot (snapshot_date INTEGER, ts_code VARCHAR, is_st BOOLEAN)")
        con.execute(
            """
            CREATE TABLE stock_factors_daily (
                trade_date INTEGER, ts_code VARCHAR, symbol VARCHAR, board VARCHAR,
                close DOUBLE, hfq_close DOUBLE, ret_1d DOUBLE, ret_20d DOUBLE,
                amount DOUBLE, turnover_rate DOUBLE, turnover_sum_5d DOUBLE,
                drawdown_from_20d_high DOUBLE, is_limit_down BOOLEAN,
                streak_limit_up INTEGER, prev_streak_limit_up INTEGER
            )
            """
        )
        con.execute(
            """
            CREATE TABLE market_metrics_daily (
                trade_date INTEGER,
                prev_limit_up_next_ret DOUBLE,
                first_to_second_rate DOUBLE,
                max_streak INTEGER,
                median_ret_1d DOUBLE
            )
            """
        )
        con.execute("CREATE TABLE index_daily (ts_code VARCHAR, trade_date INTEGER, close DOUBLE)")

        stocks = [
            ("002685.SZ", "002685", "华东重机", "SZ_MAIN", False),
            ("600001.SH", "600001", "龙头甲", "SH_MAIN", False),
            ("600002.SH", "600002", "龙头乙", "SH_MAIN", False),
            ("000999.SZ", "000999", "ST测试", "SZ_MAIN", True),
        ]
        for s in stocks:
            con.execute("INSERT INTO stock_basic VALUES (?, ?, ?, ?, ?)", list(s))

        # Per-day stock trajectories: (open, high, low, close, ret_1d, ret_20d, is_ld, streak, prev_streak)
        # 002685.SZ peaks at 12.00 on 20261206 (3-board), then:
        # 20261207: limit down 10.80 (open=11.50, high=11.60, low=10.80, close=10.80)
        # 20261208: one-word limit down 9.72 (open=high=low=close=9.72)
        # 20261209: limit down 8.75 (open=9.10, high=9.20, low=8.75, close=8.75) -> dd_from_5d_high = 8.75/12.00 - 1 = -27.0833%
        days_data: dict[int, dict] = {
            20261204: {
                "mm": (0.04, 0.35, 5, 0.015),
                "bars": {
                    "002685.SZ": (9.2, 9.92, 9.1, 9.92, 0.10, 0.25, False, 1, 0),
                    "600001.SH": (10.0, 11.0, 10.0, 11.0, 0.10, 0.22, False, 1, 0),
                    "600002.SH": (20.0, 22.0, 20.0, 22.0, 0.10, 0.20, False, 1, 0),
                    "000999.SZ": (5.0, 5.25, 5.0, 5.25, 0.05, 0.20, False, 1, 0),
                },
            },
            20261205: {
                "mm": (0.05, 0.40, 6, 0.020),
                "bars": {
                    "002685.SZ": (10.2, 10.91, 10.1, 10.91, 0.10, 0.36, False, 2, 1),
                    "600001.SH": (11.2, 12.10, 11.1, 12.10, 0.10, 0.35, False, 2, 1),
                    "600002.SH": (22.2, 24.20, 22.0, 24.20, 0.10, 0.33, False, 2, 1),
                    "000999.SZ": (5.3, 5.51, 5.3, 5.51, 0.05, 0.32, False, 2, 1),
                },
            },
            20261206: {
                "mm": (0.045, 0.38, 6, 0.018),
                "bars": {
                    "002685.SZ": (11.3, 12.00, 11.2, 12.00, 0.10, 0.48, False, 3, 2),
                    "600001.SH": (12.3, 13.31, 12.2, 13.31, 0.10, 0.45, False, 3, 2),
                    "600002.SH": (24.5, 25.50, 24.0, 25.00, 0.033, 0.38, False, 0, 2),
                    "000999.SZ": (5.6, 5.79, 5.6, 5.79, 0.05, 0.40, False, 3, 2),
                },
            },
            20261207: {
                "mm": (-0.015, 0.15, 3, -0.012),
                "bars": {
                    "002685.SZ": (11.50, 11.60, 10.80, 10.80, -0.10, 0.33, True, 0, 3),
                    "600001.SH": (12.80, 12.90, 11.98, 11.98, -0.10, 0.30, True, 0, 3),
                    "600002.SH": (24.80, 25.20, 24.20, 24.60, -0.016, 0.34, False, 0, 0),
                    "000999.SZ": (5.50, 5.50, 5.50, 5.50, -0.05, 0.32, True, 0, 3),
                },
            },
            20261208: {
                "mm": (-0.035, 0.08, 2, -0.025),
                "bars": {
                    "002685.SZ": (9.72, 9.72, 9.72, 9.72, -0.10, 0.20, True, 0, 0),
                    "600001.SH": (10.78, 10.78, 10.78, 10.78, -0.10, 0.17, True, 0, 0),
                    "600002.SH": (24.00, 24.10, 22.14, 22.14, -0.10, 0.21, True, 0, 0),
                    "000999.SZ": (5.23, 5.23, 5.23, 5.23, -0.05, 0.25, True, 0, 0),
                },
            },
            20261209: {
                "mm": (-0.045, 0.05, 2, -0.030),
                "bars": {
                    "002685.SZ": (9.10, 9.20, 8.75, 8.75, -0.0998, 0.08, True, 0, 0),
                    "600001.SH": (10.20, 10.30, 9.70, 9.70, -0.10, 0.05, True, 0, 0),
                    "600002.SH": (21.50, 21.60, 19.93, 19.93, -0.10, 0.09, True, 0, 0),
                    "000999.SZ": (4.97, 4.97, 4.97, 4.97, -0.05, 0.18, True, 0, 0),
                },
            },
        }
        if append_future_crash:
            days_data[20261210] = {
                "mm": (-0.08, 0.0, 1, -0.06),
                "bars": {
                    "002685.SZ": (7.88, 7.88, 7.88, 7.88, -0.10, -0.02, True, 0, 0),
                    "600001.SH": (8.73, 8.73, 8.73, 8.73, -0.10, -0.05, True, 0, 0),
                    "600002.SH": (17.94, 17.94, 17.94, 17.94, -0.10, -0.01, True, 0, 0),
                    "000999.SZ": (4.72, 4.72, 4.72, 4.72, -0.05, 0.12, True, 0, 0),
                },
            }

        stock_meta = {s[0]: s for s in stocks}
        for dt, payload in sorted(days_data.items()):
            plu, f2s, mstr, mret = payload["mm"]
            con.execute("INSERT INTO market_metrics_daily VALUES (?, ?, ?, ?, ?)", [dt, plu, f2s, mstr, mret])
            con.execute("INSERT INTO index_daily VALUES ('000300.SH', ?, ?)", [dt, 4000.0])
            for ts_code, vals in payload["bars"].items():
                o, h, l, c, r1, r20, is_ld, streak, prev_streak = vals
                _, sym, _, board, is_st = stock_meta[ts_code]
                mkt = "SZ" if ts_code.endswith(".SZ") else "SH"
                con.execute(
                    "INSERT INTO daily_bar VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [ts_code, sym, mkt, board, dt, o, h, l, c, 5e8, 50_000_000],
                )
                con.execute("INSERT INTO adj_factor VALUES (?, ?, 1.0, 1.0)", [ts_code, dt])
                con.execute("INSERT INTO stock_status_snapshot VALUES (?, ?, ?)", [dt, ts_code, is_st])
                dd20 = c / 12.0 - 1.0 if ts_code == "002685.SZ" else -0.15
                con.execute(
                    "INSERT INTO stock_factors_daily VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [dt, ts_code, sym, board, c, c, r1, r20, 5e8, 12.0, 45.0, dd20, is_ld, streak, prev_streak],
                )
    finally:
        con.close()


class TestDragonFeedback(unittest.TestCase):
    def test_akill_math_st_exclusion_and_regime_monotonicity(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "dragon.duckdb"
            _create_dragon_fixture_db(db_path)

            res = compute_dragon_feedback(db_path)
            self.assertTrue(res["ok"])
            self.assertEqual(res["dragon_feedback_rows"], 6)

            con = duckdb.connect(str(db_path), read_only=True)
            try:
                # 1. Verify exact A-kill math for 002685.SZ on 20261209
                row = con.execute(
                    """
                    SELECT dd_from_5d_high, hist_max_streak_20d, limit_down_cnt_5d,
                           one_word_ld_cnt_5d, down_limit_streak, a_kill_severity
                    FROM a_kill_events_daily
                    WHERE trade_date = 20261209 AND ts_code = '002685.SZ'
                    """
                ).fetchone()
                self.assertIsNotNone(row)
                dd5, hstr, ld5, ow5, dstreak, sev = row
                self.assertAlmostEqual(dd5, 8.75 / 12.00 - 1.0, places=5)
                self.assertEqual(hstr, 3)
                self.assertEqual(ld5, 3)
                self.assertEqual(ow5, 1)
                self.assertEqual(dstreak, 3)
                self.assertEqual(sev, "EXTREME_A_KILL")

                # 2. Verify ST stock 000999.SZ is excluded from a_kill_events_daily
                st_cnt = con.execute(
                    "SELECT COUNT(*) FROM a_kill_events_daily WHERE ts_code = '000999.SZ'"
                ).fetchone()[0]
                self.assertEqual(st_cnt, 0)

                # 3. Verify score bounds, bull+bear=100, and bull vs crash monotonicity
                df_rows = con.execute(
                    """
                    SELECT trade_date, dragon_bearish_index, dragon_bull_index, dragon_regime,
                           score_akill_spread, score_akill_depth, score_nuclear_ld,
                           score_relay_loss, score_streak_freeze
                    FROM dragon_feedback_daily
                    ORDER BY trade_date
                    """
                ).fetchall()
                by_dt = {r[0]: r for r in df_rows}
                for r in df_rows:
                    bear, bull = r[1], r[2]
                    self.assertGreaterEqual(bear, 0.0)
                    self.assertLessEqual(bear, 100.0)
                    self.assertAlmostEqual(bear + bull, 100.0, places=2)
                    for sub in r[4:9]:
                        self.assertGreaterEqual(sub, 0.0)
                        self.assertLessEqual(sub, 20.0)

                self.assertEqual(by_dt[20261206][3], "BULL_DRAGON")
                self.assertLess(by_dt[20261206][1], 25.0)
                self.assertGreaterEqual(by_dt[20261209][1], 75.0)
                self.assertIn(by_dt[20261209][3], ("SEVERE_A_KILL", "EXTREME_FREEZE"))
            finally:
                con.close()

    def test_idempotency_and_zero_future_leakage(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_a = Path(td) / "a.duckdb"
            db_b = Path(td) / "b.duckdb"
            _create_dragon_fixture_db(db_a, append_future_crash=False)
            _create_dragon_fixture_db(db_b, append_future_crash=True)

            # Run twice on db_a -> idempotent, zero duplicates
            compute_dragon_feedback(db_a)
            compute_dragon_feedback(db_a)
            compute_dragon_feedback(db_b)

            con_a = duckdb.connect(str(db_a), read_only=True)
            con_b = duckdb.connect(str(db_b), read_only=True)
            try:
                dups_df = con_a.execute(
                    "SELECT COUNT(*) FROM (SELECT trade_date FROM dragon_feedback_daily GROUP BY trade_date HAVING COUNT(*) > 1)"
                ).fetchone()[0]
                dups_ak = con_a.execute(
                    "SELECT COUNT(*) FROM (SELECT trade_date, ts_code FROM a_kill_events_daily GROUP BY trade_date, ts_code HAVING COUNT(*) > 1)"
                ).fetchone()[0]
                self.assertEqual(dups_df, 0)
                self.assertEqual(dups_ak, 0)

                # Compare every column except updated_at on 20261209 across db_a and db_b
                row_a = con_a.execute(
                    "SELECT * EXCLUDE (updated_at) FROM dragon_feedback_daily WHERE trade_date = 20261209"
                ).fetchone()
                row_b = con_b.execute(
                    "SELECT * EXCLUDE (updated_at) FROM dragon_feedback_daily WHERE trade_date = 20261209"
                ).fetchone()
                self.assertEqual(row_a, row_b)

                ak_a = con_a.execute(
                    "SELECT * EXCLUDE (updated_at) FROM a_kill_events_daily WHERE trade_date = 20261209 ORDER BY ts_code"
                ).fetchall()
                ak_b = con_b.execute(
                    "SELECT * EXCLUDE (updated_at) FROM a_kill_events_daily WHERE trade_date = 20261209 ORDER BY ts_code"
                ).fetchall()
                self.assertEqual(ak_a, ak_b)
            finally:
                con_a.close()
                con_b.close()

    def test_cli_dragon_feedback_json_contract(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "cli.duckdb"
            _create_dragon_fixture_db(db_path)
            compute_dragon_feedback(db_path)

            q = query_dragon_feedback(db_path, days=5, target_date="latest", top_akill=5)
            self.assertEqual(q["as_of_date"], 20261209)
            self.assertGreaterEqual(len(q["top_a_kill_stocks"]), 2)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = market_cli_main(["dragon-feedback", "--db", str(db_path), "--days", "5", "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["command"], "market.dragon-feedback")
            self.assertTrue(payload["safety"]["analysis_only"])
            self.assertEqual(payload["data"]["as_of_date"], 20261209)
            self.assertGreaterEqual(payload["data"]["latest"]["dragon_bearish_index"], 75.0)


if __name__ == "__main__":
    unittest.main()
