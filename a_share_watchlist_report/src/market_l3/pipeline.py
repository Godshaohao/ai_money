"""L3 Pipeline Orchestrator: build/refresh market_cycle_daily, board_state_daily, leader_candidates_daily."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import time

import duckdb

from src.market_l3 import L3_VERSION
from src.market_l3.board_rotation import compute_board_states
from src.market_l3.dragon_feedback import compute_dragon_feedback
from src.market_l3.leader_candidates import compute_leader_candidates
from src.market_l3.market_cycle import compute_market_cycles


def _refresh_l3_table_metadata(db_path: Path) -> None:
    con = duckdb.connect(str(db_path))
    try:
        has_tm = (
            con.execute(
                "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='main' AND table_name='table_metadata'"
            ).fetchall()[0][0]
            > 0
        )
        if not has_tm:
            return
        now = datetime.now(timezone.utc).isoformat()
        specs = [
            (
                "market_cycle_daily",
                "L3",
                "(trade_date)",
                f"l3_market_cycle_v{L3_VERSION}",
                "cycle_state: ICE_POINT/RECOVERY/FERMENTATION/CLIMAX/DIVERGENCE/EBB; explicit trigger metrics preserved",
                "full_history_from_l2",
                "SELECT MIN(trade_date), MAX(trade_date), COUNT(*) FROM market_cycle_daily",
            ),
            (
                "board_state_daily",
                "L3",
                "(trade_date, board_id)",
                f"l3_board_rotation_v{L3_VERSION}",
                "board_state: MAIN_LINE/LAUNCH/REFLOW/FADING/NEUTRAL across 5 orthogonal dimensions",
                "full_history_from_l2",
                "SELECT MIN(trade_date), MAX(trade_date), COUNT(*) FROM board_state_daily",
            ),
            (
                "leader_candidates_daily",
                "L3",
                "(trade_date, ts_code, leader_role)",
                f"l3_leader_candidates_v{L3_VERSION}",
                "6 objective review roles + risk_flags (analysis-only, never BUY/SELL); BOARD/CATCHUP strictly PIT",
                "rolling_or_full_from_l2",
                "SELECT MIN(trade_date), MAX(trade_date), COUNT(*) FROM leader_candidates_daily",
            ),
            (
                "dragon_feedback_daily",
                "L3",
                "(trade_date)",
                f"l3_dragon_feedback_v{L3_VERSION}",
                "dragon_bearish_index (0-100 亏钱效应指数), dragon_bull_index (赚钱效应指数), 5 sub-scores (0-20), A-kill avg/median/worst 5d drawdown",
                "full_history_from_l2",
                "SELECT MIN(trade_date), MAX(trade_date), COUNT(*) FROM dragon_feedback_daily",
            ),
            (
                "a_kill_events_daily",
                "L3",
                "(trade_date, ts_code)",
                f"l3_dragon_feedback_v{L3_VERSION}",
                "recent high-flyer A-kill events: 5d/10d/20d hfq drawdown, limit-down streaks, one-word nuclear locks, severity",
                "full_history_from_l2",
                "SELECT MIN(trade_date), MAX(trade_date), COUNT(*) FROM a_kill_events_daily",
            ),
        ]
        existing = {
            r[0]
            for r in con.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema='main'"
            ).fetchall()
        }
        for tname, layer, pk, src, units, policy, sql in specs:
            if tname not in existing:
                continue
            cmin, cmax, cnt = con.execute(sql).fetchone()
            con.execute("DELETE FROM table_metadata WHERE table_name = ?", [tname])
            con.execute(
                """
                INSERT INTO table_metadata (
                    table_name, layer, primary_key, source, unit_notes, history_policy,
                    coverage_start_date, coverage_end_date, row_count, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [tname, layer, pk, src, units, policy, cmin, cmax, int(cnt), now],
            )
    finally:
        con.close()


def sync_l3_research_layer(
    db_path: Path,
    mode: str = "incremental",
    from_date: int | None = None,
    to_date: int | None = None,
) -> dict:
    """Build or incrementally refresh all 3 L3 analytical tables."""
    t0 = time.perf_counter()
    db_path = Path(db_path).resolve()

    eff_from = from_date
    eff_to = to_date
    if mode == "incremental" and eff_from is None:
        con = duckdb.connect(str(db_path), read_only=True)
        try:
            has_cycle = (
                con.execute(
                    "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='main' AND table_name='market_cycle_daily'"
                ).fetchall()[0][0]
                > 0
            )
            if has_cycle:
                mx = con.execute("SELECT MAX(trade_date) FROM market_cycle_daily").fetchone()[0]
                if mx is not None:
                    eff_from = int(mx)
        finally:
            con.close()

    cycle_res = compute_market_cycles(db_path, from_date=eff_from, to_date=eff_to)
    board_res = compute_board_states(db_path, from_date=eff_from, to_date=eff_to)
    # For full mode, build last 120 trading days of leader_candidates by default (or explicit range)
    leader_from = eff_from
    if mode == "full" and from_date is None:
        con = duckdb.connect(str(db_path), read_only=True)
        try:
            d120 = con.execute(
                "SELECT MIN(trade_date) FROM (SELECT DISTINCT trade_date FROM stock_factors_daily ORDER BY trade_date DESC LIMIT 120)"
            ).fetchone()
            leader_from = int(d120[0]) if d120 and d120[0] is not None else eff_from
        finally:
            con.close()
    leader_res = compute_leader_candidates(db_path, from_date=leader_from, to_date=eff_to)

    dragon_from = eff_from
    if mode == "incremental" and from_date is None:
        con = duckdb.connect(str(db_path), read_only=True)
        try:
            has_df = (
                con.execute(
                    "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='main' AND table_name='dragon_feedback_daily'"
                ).fetchall()[0][0]
                > 0
            )
            if has_df:
                mx_df = con.execute("SELECT MAX(trade_date) FROM dragon_feedback_daily").fetchone()[0]
                dragon_from = int(mx_df) if mx_df is not None else None
            else:
                dragon_from = None
        finally:
            con.close()
    dragon_res = compute_dragon_feedback(db_path, from_date=dragon_from, to_date=eff_to)
    _refresh_l3_table_metadata(db_path)

    return {
        "ok": True,
        "mode": mode,
        "l3_version": L3_VERSION,
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
        "market_cycle_daily": cycle_res,
        "board_state_daily": board_res,
        "leader_candidates_daily": leader_res,
        "dragon_feedback_daily": dragon_res,
    }


def main(argv: list[str] | None = None) -> int:
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description="Build or incrementally update L3 research tables.")
    parser.add_argument("--db", default=str(root / "data" / "market.duckdb"))
    parser.add_argument("--mode", choices=["incremental", "full"], default="incremental")
    parser.add_argument("--from-date", type=int, default=None)
    parser.add_argument("--to-date", type=int, default=None)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    summary = sync_l3_research_layer(
        db_path=Path(args.db),
        mode=args.mode,
        from_date=args.from_date,
        to_date=args.to_date,
    )
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(
            f"L3 [{summary['mode']}] OK in {summary['elapsed_ms']} ms | "
            f"cycle={summary['market_cycle_daily']['rows_written']}, "
            f"board_state={summary['board_state_daily']['rows_written']}, "
            f"leaders={summary['leader_candidates_daily']['rows_written']}, "
            f"dragon_feedback={summary['dragon_feedback_daily']['dragon_feedback_rows']} "
            f"(a_kill={summary['dragon_feedback_daily']['a_kill_event_rows']})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
