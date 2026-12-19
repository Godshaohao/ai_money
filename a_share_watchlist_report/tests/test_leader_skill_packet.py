from __future__ import annotations

from datetime import datetime
from pathlib import Path
import tempfile
import unittest

import duckdb

from src.cli.market import main as market_cli_main
from src.market_l3.leader_skill_packet import (
    CST,
    FIXED_NINE_DOMAINS,
    build_leader_skill_packet,
)


def _create_skill_regression_db(db_path: Path) -> None:
    """Fixture explicitly encoding a-share-leader V2.2 Section 9 regression tests:
    - 8 two-board stocks on T-1 (20261217): 1 promoted, 1 broke limit, 5 not touched, 1 suspended -> 1/8 = 12.5%
    - 1 stock overlapping 3 hot concepts -> raw_limit_up_sum=3 vs unique_limit_up_stocks=1
    - 2 old dragons rebounding on T: one with weak board (SINGLE_STOCK_BOUNCE_ONLY), one with strong board (BOARD_CONFIRMED_REFLOW)
    - Inverted pyramid condition: max_streak=5 while second_board_count=1 and up_ratio=0.30 -> INVERTED_PYRAMID_WARNING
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
            CREATE TABLE limit_pool (
                trade_date INTEGER, ts_code VARCHAR, first_limit_time VARCHAR,
                last_limit_time VARCHAR, break_count INTEGER, seal_amount DOUBLE
            )
            """
        )
        con.execute(
            """
            CREATE TABLE stock_factors_daily (
                trade_date INTEGER, ts_code VARCHAR, symbol VARCHAR, board VARCHAR,
                close DOUBLE, ret_1d DOUBLE, ret_5d DOUBLE, ret_20d DOUBLE,
                ret_20d_pct_rank DOUBLE, gap_pct DOUBLE, amount DOUBLE, vol_ratio_5d DOUBLE,
                turnover_rate DOUBLE, float_mv DOUBLE, above_ma20 BOOLEAN, breakout_20d BOOLEAN,
                drawdown_from_60d_high DOUBLE, is_limit_up BOOLEAN, limit_up_cnt_20d INTEGER,
                streak_limit_up INTEGER
            )
            """
        )
        con.execute("CREATE TABLE board_basic (board_id VARCHAR, name VARCHAR, board_type VARCHAR)")
        con.execute("CREATE TABLE board_member_snapshot (snapshot_date INTEGER, board_id VARCHAR, ts_code VARCHAR)")
        con.execute(
            """
            CREATE TABLE board_factors_daily (
                trade_date INTEGER, board_id VARCHAR, board_name VARCHAR, board_type VARCHAR,
                ret_1d DOUBLE, ret_5d DOUBLE, ret_20d DOUBLE, amount DOUBLE, amount_ratio_5d DOUBLE,
                strength_rank_5d INTEGER, rank_change_5d INTEGER, pct_rank_5d DOUBLE
            )
            """
        )
        con.execute(
            """
            CREATE TABLE board_state_daily (
                trade_date INTEGER, board_id VARCHAR, board_state VARCHAR, board_state_cn VARCHAR
            )
            """
        )
        con.execute(
            """
            CREATE TABLE board_breadth_daily (
                trade_date INTEGER, board_id VARCHAR, member_count INTEGER, active_member_count INTEGER,
                up_ratio DOUBLE, limit_up_count INTEGER, median_ret_1d DOUBLE,
                leader_ts_code VARCHAR, leader_ret_1d DOUBLE
            )
            """
        )
        con.execute(
            """
            CREATE TABLE market_metrics_daily (
                trade_date INTEGER, active_stocks INTEGER, up_count INTEGER, down_count INTEGER,
                up_ratio DOUBLE, total_amount DOUBLE, limit_up_count INTEGER, limit_down_count INTEGER,
                second_board_count INTEGER, max_streak INTEGER
            )
            """
        )
        con.execute(
            """
            CREATE TABLE market_cycle_daily (
                trade_date INTEGER, cycle_state VARCHAR, cycle_label_cn VARCHAR, rule_reason VARCHAR
            )
            """
        )
        con.execute(
            """
            CREATE TABLE leader_candidates_daily (
                trade_date INTEGER, ts_code VARCHAR, name VARCHAR, leader_role VARCHAR,
                role_label_cn VARCHAR, role_rank INTEGER, evidence VARCHAR, risk_flags VARCHAR
            )
            """
        )

        t_prev = 20261217
        t_curr = 20261218
        t_old = 20261201

        # 8 two-board stocks on T-1 (600001..600008):
        # 600001: PROMOTED (10 -> 11.00)
        # 600002: BROKE_LIMIT (high=11.00, close=10.30)
        # 600003..600007: NOT_TOUCHED (close=10.10)
        # 600008: SUSPENDED (no bar on t_curr)
        for i in range(1, 9):
            code = f"60000{i}.SH"
            con.execute("INSERT INTO stock_basic VALUES (?, ?, ?, 'SH_MAIN', FALSE)", [code, f"60000{i}", f"二板样本{i}"])
            con.execute("INSERT INTO stock_status_snapshot VALUES (?, ?, FALSE)", [t_prev, code])
            con.execute("INSERT INTO stock_status_snapshot VALUES (?, ?, FALSE)", [t_curr, code])
            con.execute(
                "INSERT INTO stock_factors_daily VALUES (?,?,?,'SH_MAIN',10.0,0.10,0.21,0.25,0.9,0.02,5e8,1.5,10.0,5e9,TRUE,TRUE,0.0,TRUE,2,2)",
                [t_prev, code, f"60000{i}"],
            )
            con.execute("INSERT INTO adj_factor VALUES (?, ?, 1.0, 1.0)", [code, t_prev])
            if i == 8:
                continue  # suspended on t_curr
            con.execute("INSERT INTO adj_factor VALUES (?, ?, 1.0, 1.0)", [code, t_curr])
            if i == 1:
                o, h, l, c, lu, stk = 10.5, 11.0, 10.4, 11.0, True, 3
            elif i == 2:
                o, h, l, c, lu, stk = 10.5, 11.0, 10.2, 10.3, False, 0
            else:
                o, h, l, c, lu, stk = 10.1, 10.4, 9.9, 10.1, False, 0
            con.execute(
                "INSERT INTO daily_bar VALUES (?,?,'SH','SH_MAIN',?,?,?,?,?,6e8,50000000)",
                [code, f"60000{i}", t_curr, o, h, l, c],
            )
            con.execute(
                "INSERT INTO stock_factors_daily VALUES (?,?,?,'SH_MAIN',?,?,?,?,0.9,0.02,6e8,1.5,12.0,5e9,TRUE,FALSE,-0.02,?,3,?)",
                [t_curr, code, f"60000{i}", c, c / 10.0 - 1.0, 0.15, 0.25, lu, stk],
            )

        # Two old dragons (had 4-board streak on t_old=20261201):
        # 600101.SH in strong board 880742.TDX (固态电池, ret_1d=+3%, up_ratio=70%) -> BOARD_CONFIRMED_REFLOW
        # 600102.SH in weak board 880406.TDX (商业连锁, ret_1d=-1%, up_ratio=25%) -> SINGLE_STOCK_BOUNCE_ONLY
        for code, sym, name in [("600101.SH", "600101", "电池老龙"), ("600102.SH", "600102", "孤立反抽老龙")]:
            con.execute("INSERT INTO stock_basic VALUES (?, ?, ?, 'SH_MAIN', FALSE)", [code, sym, name])
            con.execute(
                "INSERT INTO stock_factors_daily VALUES (?,?,?,'SH_MAIN',10.0,0.10,0.3,0.4,0.9,0.0,4e8,1.5,10.0,5e9,TRUE,TRUE,0.0,TRUE,4,4)",
                [t_old, code, sym],
            )
            con.execute(
                "INSERT INTO stock_factors_daily VALUES (?,?,?,'SH_MAIN',10.6,0.06,0.05,0.1,0.8,0.01,5e8,1.6,11.0,5e9,TRUE,FALSE,-0.1,FALSE,1,0)",
                [t_curr, code, sym],
            )

        # 3 overlapping concept boards all containing promoted stock 600001.SH!
        for idx, (cid, cname) in enumerate([("880742.TDX", "固态电池"), ("880730.TDX", "储能"), ("880534.TDX", "锂电池概念")], start=1):
            con.execute("INSERT INTO board_basic VALUES (?, ?, 'concept')", [cid, cname])
            con.execute(
                "INSERT INTO board_factors_daily VALUES (?,?,?,'concept',0.03,0.06,0.10,5e10,1.4,?,20,0.95)",
                [t_curr, cid, cname, idx],
            )
            con.execute("INSERT INTO board_state_daily VALUES (?, ?, 'LAUNCH', '启动加速')", [t_curr, cid])
            con.execute("INSERT INTO board_breadth_daily VALUES (?, ?, 10, 10, 0.70, 1, 0.02, '600001.SH', 0.10)", [t_curr, cid])
            con.execute("INSERT INTO board_member_snapshot VALUES (?, ?, '600001.SH')", [t_curr, cid])
        con.execute("INSERT INTO board_member_snapshot VALUES (?, '880742.TDX', '600101.SH')", [t_curr])

        # Weak board for 600102.SH (消费)
        con.execute("INSERT INTO board_basic VALUES ('880406.TDX', '商业连锁', 'industry')")
        con.execute("INSERT INTO board_factors_daily VALUES (?,'880406.TDX','商业连锁','industry',-0.01,-0.02,-0.03,2e10,0.9,100,-10,0.20)", [t_curr])
        con.execute("INSERT INTO board_state_daily VALUES (?,'880406.TDX','NEUTRAL','中性震荡')", [t_curr])
        con.execute("INSERT INTO board_breadth_daily VALUES (?,'880406.TDX',10,10,0.25,0,-0.01,'600102.SH',0.06)", [t_curr])
        con.execute("INSERT INTO board_member_snapshot VALUES (?,'880406.TDX','600102.SH')", [t_curr])

        # Market metrics with inverted pyramid (max_streak=5, second_board_count=1, up_ratio=0.30)
        con.execute(
            "INSERT INTO market_metrics_daily VALUES (?, 4600, 1380, 3100, 0.30, 1.2e12, 35, 28, 1, 5)",
            [t_curr],
        )
        con.execute("INSERT INTO market_cycle_daily VALUES (?, 'EBB', '退潮', 'up_ratio=30.0%')", [t_curr])
    finally:
        con.close()


class TestLeaderSkillPacket(unittest.TestCase):
    def test_section9_regression_rules_all_enforced(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "skill_reg.duckdb"
            _create_skill_regression_db(db)

            # 1. Data grade gating: same day after 15:00 -> CLOSE; next day -> HISTORICAL
            pkt_close = build_leader_skill_packet(
                db, target_date="20261218", now_cst=datetime(2026, 12, 18, 16, 0, tzinfo=CST)
            )
            self.assertEqual(pkt_close["data_gate"]["data_grade"], "CLOSE")

            pkt_hist = build_leader_skill_packet(
                db, target_date="20261218", now_cst=datetime(2026, 12, 19, 10, 0, tzinfo=CST)
            )
            self.assertEqual(pkt_hist["data_gate"]["data_grade"], "HISTORICAL")

            # 2. All 9 fixed coverage domains must be present (never omitted!)
            domains = [d["domain"] for d in pkt_close["fixed_nine_domains"]]
            self.assertEqual(domains, list(FIXED_NINE_DOMAINS.keys()))
            self.assertEqual(len(domains), 9)

            # 3. Exact 2->3 mother-set promotion: 1/8 = 12.5% (1 promoted, 1 broke, 5 not touched, 1 suspended)
            t23 = pkt_close["streak_promotion_audit"]["two_to_three"]["non_st_summary"]
            self.assertEqual(t23["mother_count"], 8)
            self.assertEqual(t23["promoted_count"], 1)
            self.assertEqual(t23["broke_limit_count"], 1)
            self.assertEqual(t23["not_touched_count"], 5)
            self.assertEqual(t23["suspended_count"], 1)
            self.assertEqual(t23["promotion_ratio_str"], "1/8")
            self.assertEqual(t23["promotion_rate_pct"], 12.5)

            # 4. Concept overlap deduplication: 600001.SH in 3 concepts -> raw=3, unique=1!
            dedup = pkt_close["concept_dedup_audit"]
            self.assertEqual(dedup["raw_limit_up_sum"], 3)
            self.assertEqual(dedup["unique_limit_up_stocks"], 1)
            self.assertEqual(dedup["overlap_inflation_ratio"], 3.0)

            # 5. Old dragon reflow distinguishes BOARD_CONFIRMED_REFLOW vs SINGLE_STOCK_BOUNCE_ONLY
            od_map = {r["ts_code"]: r["reflow_classification"] for r in pkt_close["old_dragon_reflow"]}
            self.assertEqual(od_map.get("600101.SH"), "BOARD_CONFIRMED_REFLOW")
            self.assertEqual(od_map.get("600102.SH"), "SINGLE_STOCK_BOUNCE_ONLY")

            # 6. Inverted pyramid warning triggered when high streak isolated + weak breadth
            warns = pkt_close["market_structure"]["structure_warnings"]
            self.assertTrue(any("INVERTED_PYRAMID_WARNING" in w for w in warns), warns)

            # 7. CLI integration test
            self.assertEqual(market_cli_main(["leader-packet", "--date", "20261218", "--db", str(db), "--json"]), 0)


if __name__ == "__main__":
    unittest.main()
