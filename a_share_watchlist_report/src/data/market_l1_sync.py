"""L1 Standard Data Layer synchronization for data/market.duckdb.

Reuses existing eastmoney_http.py (curl_cffi), limit_up_pool.py, and tdx_blocks.py.
Strictly preserves point-in-time semantics:
- Never backfills current board membership into historical dates.
- Never fabricates missing names, PE/PB, or historical ST flags with mock values.
- Idempotent per-date snapshot upserts guarantee zero duplicate keys on re-runs.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import time

import duckdb
import pandas as pd

from src.data.eastmoney_http import EastMoneyHTTPError, em_get_json
from src.data.limit_up_pool import fetch_limit_up_pool_eastmoney_direct
from src.data.tdx_blocks import parse_tdx_boards_and_members

try:
    import akshare as ak
except ImportError:  # pragma: no cover
    ak = None

EM_CLIST_URL = "https://push2.eastmoney.com/api/qt/clist/get"
# Main Board (SH + SZ) + ChiNext (excludes 688/689 STAR and BJ)
EM_MAIN_GEM_FS = "m:0+t:6,m:0+t:80,m:1+t:2"
EM_SNAPSHOT_FIELDS = "f12,f13,f14,f2,f3,f8,f9,f20,f21,f23,f38,f39,f115"


def _to_float_or_none(val) -> float | None:
    if val is None or val == "-" or val == "":
        return None
    try:
        f = float(val)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _is_st_name(name: str | None) -> bool:
    if not name:
        return False
    upper = name.upper()
    return "ST" in upper or "退" in name


def _board_from_ts_code(ts_code: str) -> str:
    sym, _, mkt = ts_code.partition(".")
    if mkt == "SH":
        if sym.startswith(("600", "601", "603", "605")):
            return "SH_MAIN"
        if sym.startswith(("688", "689")):
            return "STAR"
    elif mkt == "SZ":
        if sym.startswith(("000", "001", "002", "003")):
            return "SZ_MAIN"
        if sym.startswith(("300", "301")):
            return "CHINEXT"
    elif mkt == "BJ":
        return "BSE"
    return "OTHER"


def _statutory_limit_pct(board: str, is_st: bool, trade_date: int) -> float:
    if board == "CHINEXT":
        # ChiNext switched to 20% price limit on 2020-08-24 (both normal and ST).
        return 20.0 if trade_date >= 20200824 else (5.0 if is_st else 10.0)
    if board == "STAR":
        return 20.0
    if board == "BSE":
        return 30.0
    return 5.0 if is_st else 10.0


def fetch_em_main_gem_snapshot(page_size: int = 100) -> list[dict]:
    """Fetch full Main Board + ChiNext stock snapshot via existing curl_cffi EastMoney client."""
    rows: list[dict] = []
    seen: set[str] = set()
    page = 1
    total_expected: int | None = None

    while True:
        payload = em_get_json(
            EM_CLIST_URL,
            params={
                "pn": page,
                "pz": page_size,
                "po": 1,
                "np": 1,
                "fltt": 2,
                "invt": 2,
                "fid": "f12",
                "fs": EM_MAIN_GEM_FS,
                "fields": EM_SNAPSHOT_FIELDS,
            },
            timeout=15.0,
        )
        data = payload.get("data") or {}
        if total_expected is None:
            total_expected = int(data.get("total") or 0)
        diff = data.get("diff") or []
        if not diff:
            break

        for item in diff:
            sym = str(item.get("f12") or "").strip().zfill(6)
            if len(sym) != 6 or not sym.isdigit():
                continue
            mkt_code = item.get("f13")
            market = "SH" if str(mkt_code) == "1" else "SZ"
            ts_code = f"{sym}.{market}"
            if ts_code in seen:
                continue
            seen.add(ts_code)
            name = str(item.get("f14") or "").strip()
            close_val = _to_float_or_none(item.get("f2"))
            rows.append(
                {
                    "ts_code": ts_code,
                    "symbol": sym,
                    "market": market,
                    "board": _board_from_ts_code(ts_code),
                    "name": name or None,
                    "is_st": _is_st_name(name),
                    "is_suspended": close_val is None,
                    "close": close_val,
                    "change_pct": _to_float_or_none(item.get("f3")),
                    "turnover_rate": _to_float_or_none(item.get("f8")),
                    "pe_dynamic": _to_float_or_none(item.get("f9")),
                    "total_mv": _to_float_or_none(item.get("f20")),
                    "float_mv": _to_float_or_none(item.get("f21")),
                    "pb": _to_float_or_none(item.get("f23")),
                    "total_shares": _to_float_or_none(item.get("f38")),
                    "float_shares": _to_float_or_none(item.get("f39")),
                    "pe_ttm": _to_float_or_none(item.get("f115")),
                }
            )

        if len(diff) < page_size or (total_expected and len(rows) >= total_expected):
            break
        page += 1
        if page > 100:
            break

    return rows


def fetch_exchange_stock_names() -> dict[str, str]:
    """Fetch official SSE/SZSE/BSE code -> Chinese name mapping via AKShare."""
    if ak is None:
        return {}
    df = ak.stock_info_a_code_name()
    mapping: dict[str, str] = {}
    for code, name in zip(df["code"].astype(str), df["name"].astype(str)):
        sym = code.strip().zfill(6)
        nm = name.strip()
        if len(sym) == 6 and sym.isdigit() and nm:
            mapping[sym] = nm
    return mapping


def fetch_sina_trade_calendar() -> list[int]:
    """Fetch official China A-share trade calendar dates as YYYYMMDD integers."""
    if ak is None:
        return []
    df = ak.tool_trade_date_hist_sina()
    dates = (
        pd.to_datetime(df["trade_date"])
        .dt.strftime("%Y%m%d")
        .astype(int)
        .drop_duplicates()
        .sort_values()
        .tolist()
    )
    return dates


def _ensure_l1_tables(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS stock_basic (
            ts_code VARCHAR PRIMARY KEY,
            symbol VARCHAR NOT NULL,
            market VARCHAR NOT NULL,
            board VARCHAR NOT NULL,
            name VARCHAR,
            is_st BOOLEAN,
            list_status VARCHAR NOT NULL,
            first_trade_date INTEGER,
            last_trade_date INTEGER,
            bar_count INTEGER,
            source VARCHAR NOT NULL,
            updated_at VARCHAR NOT NULL
        )
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS stock_status_snapshot (
            snapshot_date INTEGER NOT NULL,
            ts_code VARCHAR NOT NULL,
            symbol VARCHAR NOT NULL,
            name VARCHAR,
            board VARCHAR NOT NULL,
            is_st BOOLEAN NOT NULL,
            is_suspended BOOLEAN NOT NULL,
            list_status VARCHAR NOT NULL,
            limit_pct DOUBLE NOT NULL,
            source VARCHAR NOT NULL
        )
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS daily_basic (
            trade_date INTEGER NOT NULL,
            ts_code VARCHAR NOT NULL,
            symbol VARCHAR NOT NULL,
            close DOUBLE,
            turnover_rate DOUBLE,
            total_mv DOUBLE,
            float_mv DOUBLE,
            pe_ttm DOUBLE,
            pb DOUBLE,
            total_shares DOUBLE,
            float_shares DOUBLE,
            source VARCHAR NOT NULL
        )
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS board_basic (
            board_id VARCHAR PRIMARY KEY,
            symbol VARCHAR NOT NULL,
            name VARCHAR NOT NULL,
            board_type VARCHAR NOT NULL,
            source VARCHAR NOT NULL,
            tdx_key VARCHAR,
            level INTEGER,
            updated_at VARCHAR NOT NULL
        )
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS board_member_snapshot (
            snapshot_date INTEGER NOT NULL,
            board_id VARCHAR NOT NULL,
            ts_code VARCHAR NOT NULL,
            symbol VARCHAR NOT NULL,
            source VARCHAR NOT NULL,
            relation_type VARCHAR NOT NULL
        )
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS limit_pool (
            trade_date INTEGER NOT NULL,
            ts_code VARCHAR NOT NULL,
            symbol VARCHAR NOT NULL,
            name VARCHAR,
            close DOUBLE,
            change_pct DOUBLE,
            amount DOUBLE,
            turnover_rate DOUBLE,
            seal_amount DOUBLE,
            first_limit_time VARCHAR,
            last_limit_time VARCHAR,
            break_count INTEGER,
            limit_up_stats VARCHAR,
            streak_count INTEGER,
            industry VARCHAR,
            source VARCHAR NOT NULL
        )
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS table_metadata (
            table_name VARCHAR PRIMARY KEY,
            layer VARCHAR NOT NULL,
            primary_key VARCHAR NOT NULL,
            source VARCHAR NOT NULL,
            unit_notes VARCHAR NOT NULL,
            history_policy VARCHAR NOT NULL,
            coverage_start_date INTEGER,
            coverage_end_date INTEGER,
            row_count BIGINT NOT NULL,
            updated_at VARCHAR NOT NULL
        )
        """
    )


def _create_standard_views(con: duckdb.DuckDBPyConnection) -> None:
    """Create deterministic analytical views combining raw bars, adj_factor, rules, and names."""
    con.execute(
        """
        CREATE OR REPLACE VIEW v_daily_enriched AS
        WITH bar_with_prev AS (
            SELECT
                d.ts_code,
                d.symbol,
                d.market,
                d.board,
                d.trade_date,
                d.open,
                d.high,
                d.low,
                d.close,
                d.amount,
                d.volume,
                LAG(d.close) OVER (PARTITION BY d.ts_code ORDER BY d.trade_date) AS prev_close,
                ROW_NUMBER() OVER (PARTITION BY d.ts_code ORDER BY d.trade_date) AS listing_bar_seq
            FROM daily_bar d
        ),
        latest_st AS (
            SELECT
                ts_code,
                name,
                COALESCE(is_st, FALSE) AS current_is_st,
                list_status
            FROM stock_basic
        )
        SELECT
            b.ts_code,
            b.symbol,
            s.name,
            b.market,
            b.board,
            b.trade_date,
            b.open,
            b.high,
            b.low,
            b.close,
            b.prev_close,
            CASE
                WHEN b.prev_close > 0 THEN ROUND((b.close / b.prev_close - 1.0) * 100.0, 4)
                ELSE NULL
            END AS pct_chg,
            b.amount,
            b.volume,
            a.hfq_factor,
            a.qfq_factor,
            ROUND(b.close * COALESCE(a.hfq_factor, 1.0), 4) AS hfq_close,
            ROUND(b.close * COALESCE(a.qfq_factor, 1.0), 4) AS qfq_close,
            COALESCE(ss.is_st, s.current_is_st, FALSE) AS is_st_observed,
            CASE
                WHEN b.board = 'CHINEXT' AND b.trade_date >= 20200824 THEN 20.0
                WHEN COALESCE(ss.is_st, s.current_is_st, FALSE) THEN 5.0
                ELSE 10.0
            END AS limit_pct,
            CASE
                WHEN b.prev_close > 0 THEN
                    ROUND(
                        b.prev_close * (
                            1.0 + (
                                CASE
                                    WHEN b.board = 'CHINEXT' AND b.trade_date >= 20200824 THEN 20.0
                                    WHEN COALESCE(ss.is_st, s.current_is_st, FALSE) THEN 5.0
                                    ELSE 10.0
                                END
                            ) / 100.0
                        ),
                        2
                    )
                ELSE NULL
            END AS limit_up_price,
            CASE
                WHEN b.prev_close > 0 THEN
                    ROUND(
                        b.prev_close * (
                            1.0 - (
                                CASE
                                    WHEN b.board = 'CHINEXT' AND b.trade_date >= 20200824 THEN 20.0
                                    WHEN COALESCE(ss.is_st, s.current_is_st, FALSE) THEN 5.0
                                    ELSE 10.0
                                END
                            ) / 100.0
                        ),
                        2
                    )
                ELSE NULL
            END AS limit_down_price,
            CASE
                WHEN b.prev_close > 0
                 AND b.listing_bar_seq > 5
                 AND b.close >= ROUND(
                        b.prev_close * (
                            1.0 + (
                                CASE
                                    WHEN b.board = 'CHINEXT' AND b.trade_date >= 20200824 THEN 20.0
                                    WHEN COALESCE(ss.is_st, s.current_is_st, FALSE) THEN 5.0
                                    ELSE 10.0
                                END
                            ) / 100.0
                        ),
                        2
                    ) - 0.005
                THEN TRUE
                ELSE FALSE
            END AS is_limit_up_close,
            db.turnover_rate AS snapshot_turnover_rate,
            db.float_mv AS snapshot_float_mv,
            db.total_mv AS snapshot_total_mv,
            db.pe_ttm AS snapshot_pe_ttm,
            db.pb AS snapshot_pb
        FROM bar_with_prev b
        LEFT JOIN adj_factor a
            ON a.ts_code = b.ts_code AND a.trade_date = b.trade_date
        LEFT JOIN latest_st s
            ON s.ts_code = b.ts_code
        LEFT JOIN stock_status_snapshot ss
            ON ss.ts_code = b.ts_code AND ss.snapshot_date = b.trade_date
        LEFT JOIN daily_basic db
            ON db.ts_code = b.ts_code AND db.trade_date = b.trade_date
        """
    )


def _refresh_table_metadata(con: duckdb.DuckDBPyConnection, updated_at: str) -> None:
    specs = [
        (
            "daily_bar",
            "L0",
            "(ts_code, trade_date)",
            "tdx_vipdoc",
            "prices=CNY(unadjusted), amount=CNY, volume=SHARES(股)",
            "full_history",
            "SELECT MIN(trade_date), MAX(trade_date), COUNT(*) FROM daily_bar",
        ),
        (
            "index_daily",
            "L0",
            "(ts_code, trade_date)",
            "tdx_vipdoc",
            "points=index_pts, amount=CNY, volume=LOTS(手=100股)",
            "full_history",
            "SELECT MIN(trade_date), MAX(trade_date), COUNT(*) FROM index_daily",
        ),
        (
            "board_daily",
            "L0",
            "(ts_code, trade_date)",
            "tdx_vipdoc_zs",
            "points=index_pts, amount=CNY, volume=LOTS(手=100股); includes 8800xx stat indices",
            "full_history",
            "SELECT MIN(trade_date), MAX(trade_date), COUNT(*) FROM board_daily",
        ),
        (
            "corporate_action",
            "L1",
            "(ts_code, ex_date, category)",
            "tdx_gbbq",
            "cash_div_per_10=CNY/10sh, bonus_per_10=sh/10sh, rights_per_10=sh/10sh, rights_price=CNY",
            "full_history",
            "SELECT MIN(ex_date), MAX(ex_date), COUNT(*) FROM corporate_action",
        ),
        (
            "share_capital",
            "L1",
            "(ts_code, change_date, category)",
            "tdx_gbbq",
            "prev/post float_10k and total_10k in 10,000 shares (万股)",
            "full_history",
            "SELECT MIN(change_date), MAX(change_date), COUNT(*) FROM share_capital",
        ),
        (
            "adj_factor",
            "L1",
            "(ts_code, trade_date)",
            "rust_tdx_gbbq_derived",
            "hfq_factor starts at 1.0 on listing day; qfq_factor=1.0 on latest_trade_date",
            "full_history",
            "SELECT MIN(trade_date), MAX(trade_date), COUNT(*) FROM adj_factor",
        ),
        (
            "trade_calendar",
            "L1",
            "(trade_date)",
            "sina_and_tdx_index",
            "trade_date=YYYYMMDD integer",
            "full_history",
            "SELECT MIN(trade_date), MAX(trade_date), COUNT(*) FROM trade_calendar",
        ),
        (
            "stock_basic",
            "L1",
            "(ts_code)",
            "exchange_stock_list_and_tdx",
            "list_status: L=listed, D=delisted/inactive; unknown delisted names remain NULL",
            "current_master_with_delisted",
            "SELECT MIN(first_trade_date), MAX(last_trade_date), COUNT(*) FROM stock_basic",
        ),
        (
            "stock_status_snapshot",
            "L1",
            "(snapshot_date, ts_code)",
            "exchange_stock_list_and_tdx",
            "limit_pct in percent (5/10/20); never backfilled to past dates",
            "snapshot_from_start_date",
            "SELECT MIN(snapshot_date), MAX(snapshot_date), COUNT(*) FROM stock_status_snapshot",
        ),
        (
            "daily_basic",
            "L1",
            "(trade_date, ts_code)",
            "tdx_gbbq_derived_and_optional_eastmoney",
            "turnover_rate=%, total_mv/float_mv=CNY, total_shares/float_shares=shares(股)",
            "snapshot_from_start_date",
            "SELECT MIN(trade_date), MAX(trade_date), COUNT(*) FROM daily_basic",
        ),
        (
            "board_basic",
            "L1",
            "(board_id)",
            "tdx_gbbq_and_base",
            "board_type: industry/sub_industry/concept/style/region/stat/retired",
            "current_master",
            "SELECT NULL, NULL, COUNT(*) FROM board_basic",
        ),
        (
            "board_member_snapshot",
            "L1",
            "(snapshot_date, board_id, ts_code, source, relation_type)",
            "tdx_gbbq_and_base",
            "Point-in-time constituent snapshot; strictly never backfilled to history",
            "snapshot_from_start_date",
            "SELECT MIN(snapshot_date), MAX(snapshot_date), COUNT(*) FROM board_member_snapshot",
        ),
        (
            "limit_pool",
            "L1",
            "(trade_date, ts_code)",
            "eastmoney_zt_pool",
            "change_pct/turnover_rate=%, amount/seal_amount=CNY, times=HH:MM:SS",
            "snapshot_from_start_date",
            "SELECT MIN(trade_date), MAX(trade_date), COUNT(*) FROM limit_pool",
        ),
    ]
    rows = []
    for tname, layer, pk, src, units, policy, sql in specs:
        exists = con.execute(
            "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='main' AND table_name=?",
            [tname],
        ).fetchone()[0]
        if not exists:
            continue
        cmin, cmax, cnt = con.execute(sql).fetchone()
        rows.append((tname, layer, pk, src, units, policy, cmin, cmax, int(cnt), updated_at))

    con.execute("DELETE FROM table_metadata")
    con.executemany(
        """
        INSERT INTO table_metadata (
            table_name, layer, primary_key, source, unit_notes, history_policy,
            coverage_start_date, coverage_end_date, row_count, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )


def sync_l1_standard_layer(
    db_path: Path,
    tdx_raw_dir: Path,
    skip_network: bool = False,
    include_em_valuation: bool = False,
    limit_pool_backfill_days: int = 5,
) -> dict:
    """Populate/update all L1 Standard Data Layer tables idempotently in market.duckdb."""
    started = time.perf_counter()
    db_path = Path(db_path).resolve()
    tdx_raw_dir = Path(tdx_raw_dir).resolve()
    updated_at = datetime.now(timezone.utc).isoformat()
    warnings: list[str] = []

    con = duckdb.connect(str(db_path))
    try:
        _ensure_l1_tables(con)

        latest_trade_date = con.execute("SELECT MAX(trade_date) FROM daily_bar").fetchone()[0]
        if latest_trade_date is None:
            raise RuntimeError("daily_bar is empty; run L0 TDX ingest first.")
        latest_trade_date = int(latest_trade_date)

        # 1. Trade Calendar: union existing calendar dates (preserving future open dates on offline runs)
        #    with index_daily(000001.SH) and Sina official calendar.
        cal_dates: set[int] = {
            int(r[0])
            for r in con.execute(
                "SELECT DISTINCT trade_date FROM index_daily WHERE ts_code = '000001.SH'"
            ).fetchall()
        }
        has_cal_table = (
            con.execute(
                "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='main' AND table_name='trade_calendar'"
            ).fetchall()[0][0]
            > 0
        )
        if has_cal_table:
            existing_cal = {
                int(r[0]) for r in con.execute("SELECT DISTINCT trade_date FROM trade_calendar").fetchall()
            }
            cal_dates.update(existing_cal)
        cal_source = "sina_and_tdx_index" if any(d > latest_trade_date for d in cal_dates) else "tdx_index_daily"
        if not skip_network:
            try:
                sina_dates = fetch_sina_trade_calendar()
                if sina_dates:
                    cal_dates.update(sina_dates)
                    cal_source = "sina_and_tdx_index"
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"sina trade_calendar fallback to existing/tdx: {exc}")

        cal_df = pd.DataFrame({"trade_date": sorted(cal_dates)})
        cal_df["is_open"] = True
        cal_df["prev_trade_date"] = cal_df["trade_date"].shift(1).astype("Int64")
        cal_df["source"] = cal_source
        con.register("_tmp_cal_df", cal_df)
        con.execute("CREATE OR REPLACE TABLE trade_calendar AS SELECT * FROM _tmp_cal_df ORDER BY trade_date")
        con.unregister("_tmp_cal_df")

        # 2. TDX Board Basic + Point-in-time Board Member Snapshot (offline from gbbq.zip + base.zip)
        gbbq_zip = tdx_raw_dir / "zips" / "gbbq.zip"
        base_zip = tdx_raw_dir / "zips" / "base.zip"
        board_basic_count = 0
        board_member_count = 0
        if gbbq_zip.exists() and base_zip.exists():
            known_boards = {
                str(r[0])
                for r in con.execute(
                    "SELECT symbol FROM instrument_summary WHERE asset_type = 'sector_index'"
                ).fetchall()
            }
            boards, members = parse_tdx_boards_and_members(
                gbbq_zip_path=gbbq_zip,
                base_zip_path=base_zip,
                snapshot_date=latest_trade_date,
                known_board_daily_symbols=known_boards,
            )
            bb_df = pd.DataFrame(boards)
            bb_df["updated_at"] = updated_at
            con.register("_tmp_bb", bb_df)
            con.execute("DELETE FROM board_basic WHERE source = 'tdx'")
            con.execute(
                """
                INSERT INTO board_basic (board_id, symbol, name, board_type, source, tdx_key, level, updated_at)
                SELECT board_id, symbol, name, board_type, source, tdx_key, level, updated_at FROM _tmp_bb
                """
            )
            con.unregister("_tmp_bb")
            board_basic_count = len(boards)

            bm_df = pd.DataFrame(members)
            con.register("_tmp_bm", bm_df)
            # Idempotent overwrite ONLY for latest_trade_date & source='tdx'; preserves past dates!
            con.execute(
                "DELETE FROM board_member_snapshot WHERE snapshot_date = ? AND source = 'tdx'",
                [latest_trade_date],
            )
            con.execute(
                """
                INSERT INTO board_member_snapshot (snapshot_date, board_id, ts_code, symbol, source, relation_type)
                SELECT snapshot_date, board_id, ts_code, symbol, source, relation_type FROM _tmp_bm
                """
            )
            con.unregister("_tmp_bm")
            board_member_count = len(members)
        else:
            warnings.append(f"Missing gbbq.zip or base.zip in {tdx_raw_dir / 'zips'}; skipped TDX boards.")

        # 3. Stock Basic + Stock Status Snapshot + Daily Basic
        # Primary stock names: official exchange list (ak.stock_info_a_code_name).
        # Primary turnover/float_mv/total_mv: offline TDX gbbq share_capital (100% coverage, zero rate limit).
        # Optional enrichment: EastMoney curl_cffi snapshot for PE_TTM/PB when available.
        exchange_names: dict[str, str] = {}
        em_rows: list[dict] = []
        if not skip_network:
            try:
                exchange_names = fetch_exchange_stock_names()
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"exchange stock_info_a_code_name unavailable: {exc}")
            if include_em_valuation:
                try:
                    em_rows = fetch_em_main_gem_snapshot()
                except (EastMoneyHTTPError, Exception) as exc:  # noqa: BLE001
                    warnings.append(
                        f"eastmoney PE/PB enrichment skipped (using offline gbbq share_capital): {exc}"
                    )

        em_by_code = {r["ts_code"]: r for r in em_rows}

        # Pull latest-day bar + offline gbbq share_capital for deterministic turnover/float_mv/total_mv
        has_share_cap = (
            con.execute(
                "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='main' AND table_name='share_capital'"
            ).fetchone()[0]
            > 0
        )
        gbbq_daily_by_code: dict[str, dict] = {}
        if has_share_cap:
            for row in con.execute(
                """
                WITH latest_cap AS (
                    SELECT ts_code, post_float_10k, post_total_10k,
                           ROW_NUMBER() OVER (PARTITION BY ts_code ORDER BY change_date DESC) AS rn
                    FROM share_capital
                    WHERE change_date <= ? AND (post_float_10k > 0 OR post_total_10k > 0)
                )
                SELECT d.ts_code, d.close, d.volume, c.post_float_10k, c.post_total_10k
                FROM daily_bar d
                LEFT JOIN latest_cap c ON c.ts_code = d.ts_code AND c.rn = 1
                WHERE d.trade_date = ?
                """,
                [latest_trade_date, latest_trade_date],
            ).fetchall():
                ts_c, cls_v, vol_v, flt_10k, tot_10k = row
                flt_sh = float(flt_10k) * 10000.0 if flt_10k and flt_10k > 0 else None
                tot_sh = float(tot_10k) * 10000.0 if tot_10k and tot_10k > 0 else None
                gbbq_daily_by_code[ts_c] = {
                    "close": float(cls_v) if cls_v is not None else None,
                    "float_shares": flt_sh,
                    "total_shares": tot_sh,
                    "turnover_rate": round(float(vol_v) / flt_sh * 100.0, 4) if flt_sh and vol_v is not None else None,
                    "float_mv": round(float(cls_v) * flt_sh, 2) if flt_sh and cls_v is not None else None,
                    "total_mv": round(float(cls_v) * tot_sh, 2) if tot_sh and cls_v is not None else None,
                }
        else:
            for ts_c, cls_v in con.execute(
                "SELECT ts_code, close FROM daily_bar WHERE trade_date = ?", [latest_trade_date]
            ).fetchall():
                gbbq_daily_by_code[ts_c] = {
                    "close": float(cls_v) if cls_v is not None else None,
                    "float_shares": None,
                    "total_shares": None,
                    "turnover_rate": None,
                    "float_mv": None,
                    "total_mv": None,
                }

        # Load all stocks from instrument_summary (includes historical delisted stocks)
        inst_rows = con.execute(
            """
            SELECT ts_code, symbol, market, board, first_date, last_date, bar_count
            FROM instrument_summary
            WHERE asset_type = 'stock'
            ORDER BY ts_code
            """
        ).fetchall()

        prev_names = {
            r[0]: (r[1], r[2])
            for r in con.execute("SELECT ts_code, name, is_st FROM stock_basic WHERE name IS NOT NULL").fetchall()
        }

        stock_basic_records: list[dict] = []
        status_snapshot_records: list[dict] = []
        daily_basic_records: list[dict] = []

        for ts_code, sym, mkt, board, first_d, last_d, bar_cnt in inst_rows:
            em = em_by_code.get(ts_code)
            exch_name = exchange_names.get(sym)
            gbbq_day = gbbq_daily_by_code.get(ts_code)

            name = (em["name"] if em and em.get("name") else None) or exch_name
            if name is None and ts_code in prev_names:
                name = prev_names[ts_code][0]

            is_active_listed = (em is not None) or (exch_name is not None) or (int(last_d) == latest_trade_date)
            list_status = "L" if is_active_listed else "D"
            is_st = _is_st_name(name) if name is not None else (prev_names[ts_code][1] if ts_code in prev_names else None)

            if em is not None:
                src = "eastmoney_curl_cffi"
            elif exch_name is not None:
                src = "exchange_stock_list_and_tdx"
            else:
                src = "tdx_instrument_summary"

            if is_active_listed:
                is_susp = (em["is_suspended"] if em is not None else (gbbq_day is None))
                status_snapshot_records.append(
                    {
                        "snapshot_date": latest_trade_date,
                        "ts_code": ts_code,
                        "symbol": sym,
                        "name": name,
                        "board": board,
                        "is_st": bool(is_st) if is_st is not None else False,
                        "is_suspended": bool(is_susp),
                        "list_status": list_status,
                        "limit_pct": _statutory_limit_pct(board, bool(is_st), latest_trade_date),
                        "source": src,
                    }
                )
                if em is not None or gbbq_day is not None:
                    db_src = (
                        "tdx_gbbq_and_eastmoney"
                        if (em is not None and gbbq_day is not None)
                        else ("eastmoney_curl_cffi" if em is not None else "tdx_gbbq_derived")
                    )
                    daily_basic_records.append(
                        {
                            "trade_date": latest_trade_date,
                            "ts_code": ts_code,
                            "symbol": sym,
                            "close": (em["close"] if em and em["close"] is not None else (gbbq_day["close"] if gbbq_day else None)),
                            "turnover_rate": (
                                em["turnover_rate"]
                                if em and em["turnover_rate"] is not None
                                else (gbbq_day["turnover_rate"] if gbbq_day else None)
                            ),
                            "total_mv": (
                                em["total_mv"]
                                if em and em["total_mv"] is not None
                                else (gbbq_day["total_mv"] if gbbq_day else None)
                            ),
                            "float_mv": (
                                em["float_mv"]
                                if em and em["float_mv"] is not None
                                else (gbbq_day["float_mv"] if gbbq_day else None)
                            ),
                            "pe_ttm": em["pe_ttm"] if em else None,
                            "pb": em["pb"] if em else None,
                            "total_shares": (
                                em["total_shares"]
                                if em and em["total_shares"] is not None
                                else (gbbq_day["total_shares"] if gbbq_day else None)
                            ),
                            "float_shares": (
                                em["float_shares"]
                                if em and em["float_shares"] is not None
                                else (gbbq_day["float_shares"] if gbbq_day else None)
                            ),
                            "source": db_src,
                        }
                    )

            stock_basic_records.append(
                {
                    "ts_code": ts_code,
                    "symbol": sym,
                    "market": mkt,
                    "board": board,
                    "name": name,
                    "is_st": is_st,
                    "list_status": list_status,
                    "first_trade_date": int(first_d),
                    "last_trade_date": int(last_d),
                    "bar_count": int(bar_cnt),
                    "source": src,
                    "updated_at": updated_at,
                }
            )

        sb_df = pd.DataFrame(stock_basic_records)
        con.register("_tmp_sb", sb_df)
        con.execute("DELETE FROM stock_basic")
        con.execute(
            """
            INSERT INTO stock_basic (
                ts_code, symbol, market, board, name, is_st, list_status,
                first_trade_date, last_trade_date, bar_count, source, updated_at
            )
            SELECT
                ts_code, symbol, market, board, name, is_st, list_status,
                first_trade_date, last_trade_date, bar_count, source, updated_at
            FROM _tmp_sb
            """
        )
        con.unregister("_tmp_sb")

        if status_snapshot_records:
            ss_df = pd.DataFrame(status_snapshot_records)
            con.register("_tmp_ss", ss_df)
            con.execute(
                "DELETE FROM stock_status_snapshot WHERE snapshot_date = ?",
                [latest_trade_date],
            )
            con.execute(
                """
                INSERT INTO stock_status_snapshot (
                    snapshot_date, ts_code, symbol, name, board, is_st, is_suspended,
                    list_status, limit_pct, source
                )
                SELECT
                    snapshot_date, ts_code, symbol, name, board, is_st, is_suspended,
                    list_status, limit_pct, source
                FROM _tmp_ss
                """
            )
            con.unregister("_tmp_ss")

        if daily_basic_records:
            db_df = pd.DataFrame(daily_basic_records)
            con.register("_tmp_db", db_df)
            con.execute(
                "DELETE FROM daily_basic WHERE trade_date = ?",
                [latest_trade_date],
            )
            con.execute(
                """
                INSERT INTO daily_basic (
                    trade_date, ts_code, symbol, close, turnover_rate, total_mv, float_mv,
                    pe_ttm, pb, total_shares, float_shares, source
                )
                SELECT
                    trade_date, ts_code, symbol, close, turnover_rate, total_mv, float_mv,
                    pe_ttm, pb, total_shares, float_shares, source
                FROM _tmp_db
                """
            )
            con.unregister("_tmp_db")

        # 4. Limit-up pool snapshot with missed-day catchup (reusing existing src/data/limit_up_pool.py)
        limit_pool_count = 0
        limit_pool_dates_synced: list[int] = []
        if not skip_network:
            recent_open_dates = [
                int(r[0])
                for r in con.execute(
                    """
                    SELECT trade_date FROM trade_calendar
                    WHERE trade_date <= ?
                    ORDER BY trade_date DESC
                    LIMIT ?
                    """,
                    [latest_trade_date, max(1, int(limit_pool_backfill_days))],
                ).fetchall()
            ]
            existing_lp_dates = {
                int(r[0])
                for r in con.execute("SELECT DISTINCT trade_date FROM limit_pool").fetchall()
            }
            target_lp_dates = sorted(
                d for d in recent_open_dates if d == latest_trade_date or d not in existing_lp_dates
            )
            for target_dt in target_lp_dates:
                try:
                    zt_df = fetch_limit_up_pool_eastmoney_direct(str(target_dt))
                    if zt_df.empty:
                        continue
                    lp_records = []
                    seen_lp: set[str] = set()
                    for row in zt_df.to_dict(orient="records"):
                        sym = str(row.get("symbol") or "").strip().zfill(6)
                        if len(sym) != 6 or not sym.isdigit():
                            continue
                        if not sym.startswith(("600", "601", "603", "605", "000", "001", "002", "003", "300", "301")):
                            continue
                        mkt = "SH" if sym.startswith("6") else "SZ"
                        ts_code = f"{sym}.{mkt}"
                        if ts_code in seen_lp:
                            continue
                        seen_lp.add(ts_code)
                        lp_records.append(
                            {
                                "trade_date": target_dt,
                                "ts_code": ts_code,
                                "symbol": sym,
                                "name": str(row.get("name") or "").strip() or None,
                                "close": _to_float_or_none(row.get("close")),
                                "change_pct": _to_float_or_none(row.get("change_pct")),
                                "amount": _to_float_or_none(row.get("amount")),
                                "turnover_rate": _to_float_or_none(row.get("turnover_rate")),
                                "seal_amount": _to_float_or_none(row.get("seal_amount")),
                                "first_limit_time": str(row.get("first_limit_time") or "").strip() or None,
                                "last_limit_time": str(row.get("last_limit_time") or "").strip() or None,
                                "break_count": int(row.get("break_count") or 0),
                                "limit_up_stats": str(row.get("limit_up_stats") or "").strip() or None,
                                "streak_count": int(row.get("streak_count") or 1),
                                "industry": str(row.get("industry") or "").strip() or None,
                                "source": str(row.get("source") or "eastmoney_direct"),
                            }
                        )
                    if lp_records:
                        lp_df = pd.DataFrame(lp_records)
                        con.register("_tmp_lp", lp_df)
                        con.execute("BEGIN TRANSACTION")
                        try:
                            con.execute("DELETE FROM limit_pool WHERE trade_date = ?", [target_dt])
                            con.execute(
                                """
                                INSERT INTO limit_pool (
                                    trade_date, ts_code, symbol, name, close, change_pct, amount,
                                    turnover_rate, seal_amount, first_limit_time, last_limit_time,
                                    break_count, limit_up_stats, streak_count, industry, source
                                )
                                SELECT
                                    trade_date, ts_code, symbol, name, close, change_pct, amount,
                                    turnover_rate, seal_amount, first_limit_time, last_limit_time,
                                    break_count, limit_up_stats, streak_count, industry, source
                                FROM _tmp_lp
                                """
                            )
                            con.execute("COMMIT")
                        except Exception:
                            con.execute("ROLLBACK")
                            raise
                        finally:
                            con.unregister("_tmp_lp")
                        limit_pool_count += len(lp_records)
                        limit_pool_dates_synced.append(target_dt)
                except Exception as exc:  # noqa: BLE001
                    warnings.append(f"limit_pool fetch skipped for {target_dt}: {exc}")

        # 5. Standard analytical view + table metadata catalog
        _create_standard_views(con)
        _refresh_table_metadata(con, updated_at=updated_at)

        named_stocks = int(
            con.execute("SELECT COUNT(*) FROM stock_basic WHERE name IS NOT NULL").fetchone()[0]
        )
        total_stocks = int(con.execute("SELECT COUNT(*) FROM stock_basic").fetchone()[0])
    finally:
        con.close()

    elapsed_ms = int((time.perf_counter() - started) * 1000)
    return {
        "ok": True,
        "elapsed_ms": elapsed_ms,
        "db_path": str(db_path),
        "latest_trade_date": latest_trade_date,
        "calendar_days": len(cal_dates),
        "stock_basic_total": total_stocks,
        "stock_basic_named": named_stocks,
        "status_snapshot_rows": len(status_snapshot_records),
        "daily_basic_rows": len(daily_basic_records),
        "board_basic_rows": board_basic_count,
        "board_member_snapshot_rows": board_member_count,
        "limit_pool_rows": limit_pool_count,
        "limit_pool_dates_synced": limit_pool_dates_synced,
        "warnings": warnings,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description="Sync L1 Standard Data Layer into data/market.duckdb.")
    parser.add_argument("--db", default=str(root / "data" / "market.duckdb"))
    parser.add_argument("--tdx-raw-dir", default=str(root / "data" / "raw" / "tdx"))
    parser.add_argument("--skip-network", action="store_true", help="Only sync offline TDX metadata.")
    parser.add_argument(
        "--with-em-valuation",
        action="store_true",
        help="Optionally paginate EastMoney clist for PE_TTM/PB enrichment.",
    )
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    summary = sync_l1_standard_layer(
        db_path=Path(args.db),
        tdx_raw_dir=Path(args.tdx_raw_dir),
        skip_network=args.skip_network,
        include_em_valuation=args.with_em_valuation,
    )
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(
            f"L1 sync OK in {summary['elapsed_ms']} ms | latest_date={summary['latest_trade_date']} | "
            f"stocks={summary['stock_basic_named']}/{summary['stock_basic_total']} named, "
            f"boards={summary['board_basic_rows']}, members={summary['board_member_snapshot_rows']}, "
            f"daily_basic={summary['daily_basic_rows']}, limit_pool={summary['limit_pool_rows']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
