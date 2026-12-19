"""Parse Tongdaxin native board definitions and member snapshots from gbbq.zip & base.zip.

Produces:
- board_basic: TDX sector/industry/concept/style/region/stat index master data (aligned 1:1 with board_daily)
- board_member_snapshot: point-in-time constituent stock membership (strictly dated by snapshot_date;
  never backfilled into historical dates).
"""

from __future__ import annotations

import io
from pathlib import Path
import struct
import zipfile

TDX_TYPE_MAP: dict[str, str] = {
    "2": "industry",
    "3": "region",
    "4": "concept",
    "5": "style",
    "12": "sub_industry",
}

KNOWN_TDX_STAT_NAMES: dict[str, str] = {
    "880001": "全A等权指数",
    "880002": "全A流通加权指数",
    "880003": "平均股价指数",
    "880004": "通达信活跃度统计",
    "880005": "涨跌家数统计指数",
    "880006": "涨停家数统计指数",
    "880007": "通达信大盘统计7",
    "880008": "通达信大盘统计8",
}


def _symbol_to_ts_code(symbol: str, market_hint: str | None = None) -> str | None:
    code = symbol.strip()
    if len(code) != 6 or not code.isdigit():
        return None
    if market_hint == "1":
        return f"{code}.SH"
    if market_hint == "0":
        return f"{code}.SZ"
    if market_hint == "2":
        return f"{code}.BJ"
    if code.startswith(("6", "9")):
        return f"{code}.SH"
    if code.startswith(("0", "2", "3")):
        return f"{code}.SZ"
    if code.startswith(("4", "8")):
        return f"{code}.BJ"
    return None


def parse_block_dat_bytes(raw: bytes) -> dict[str, list[str]]:
    """Parse Tongdaxin binary block_*.dat (block_gn.dat, block_fg.dat, block_zs.dat)."""
    if len(raw) < 386:
        return {}
    pos = 384
    (num_blocks,) = struct.unpack_from("<H", raw, pos)
    pos += 2
    result: dict[str, list[str]] = {}
    for _ in range(num_blocks):
        if pos + 2813 > len(raw):
            break
        block_name_raw = raw[pos : pos + 9]
        pos += 9
        block_name = block_name_raw.split(b"\x00", 1)[0].decode("gbk", errors="ignore").strip()
        stock_count, _block_type = struct.unpack_from("<HH", raw, pos)
        pos += 4
        block_body = raw[pos : pos + 2800]
        pos += 2800
        members: list[str] = []
        for idx in range(min(stock_count, 400)):
            item = block_body[idx * 7 : (idx + 1) * 7]
            code = item.split(b"\x00", 1)[0].decode("ascii", errors="ignore").strip()
            if len(code) == 6 and code.isdigit():
                members.append(code)
        if block_name and members:
            result[block_name] = members
    return result


def parse_tdx_boards_and_members(
    gbbq_zip_path: Path,
    base_zip_path: Path,
    snapshot_date: int,
    known_board_daily_symbols: set[str] | None = None,
) -> tuple[list[dict], list[dict]]:
    """Parse TDX board_basic and point-in-time board_member_snapshot records."""
    gbbq_zip_path = Path(gbbq_zip_path)
    base_zip_path = Path(base_zip_path)

    # 1. Read tdxzs.cfg and tdxzs3.cfg from gbbq.zip -> zhb.zip
    boards_by_code: dict[str, dict] = {}
    name_to_codes: dict[str, list[str]] = {}
    tdx_key_to_code: dict[str, str] = {}

    with zipfile.ZipFile(gbbq_zip_path, "r") as gzf:
        with zipfile.ZipFile(io.BytesIO(gzf.read("zhb.zip")), "r") as zhb:
            for cfg_name in ("tdxzs.cfg", "tdxzs3.cfg"):
                if cfg_name not in zhb.namelist():
                    continue
                text = zhb.read(cfg_name).decode("gbk", errors="ignore")
                for line in text.splitlines():
                    parts = line.strip().split("|")
                    if len(parts) < 6:
                        continue
                    name, code, type_code, level_str, _flag, tdx_key = parts[:6]
                    code = code.strip()
                    name = name.strip()
                    tdx_key = tdx_key.strip()
                    if not code:
                        continue
                    board_type = TDX_TYPE_MAP.get(type_code.strip(), "other")
                    level = int(level_str) if level_str.strip().isdigit() else 0
                    boards_by_code[code] = {
                        "board_id": f"{code}.TDX",
                        "symbol": code,
                        "name": name,
                        "board_type": board_type,
                        "source": "tdx",
                        "tdx_key": tdx_key,
                        "level": level,
                    }
                    if tdx_key and board_type in ("industry", "sub_industry"):
                        tdx_key_to_code[tdx_key] = code

        # 2. Parse infoharbor_block.dat (#GN_ and #FG_ blocks with 880xxx codes & members)
        infoharbor_members: dict[str, set[str]] = {}
        if "infoharbor_block.dat" in gzf.namelist():
            blk_text = gzf.read("infoharbor_block.dat").decode("gbk", errors="ignore")
            current_board_code: str | None = None
            for raw_line in blk_text.splitlines():
                line = raw_line.strip()
                if not line:
                    continue
                if line.startswith("#"):
                    current_board_code = None
                    header_parts = line.split(",")
                    if len(header_parts) >= 3:
                        raw_tag = header_parts[0]
                        code = header_parts[2].strip()
                        if code and code.isdigit():
                            current_board_code = code
                            if code not in boards_by_code:
                                prefix = raw_tag.split("_", 1)[0]
                                bname = raw_tag.split("_", 1)[1] if "_" in raw_tag else raw_tag
                                btype = "concept" if prefix == "#GN" else ("style" if prefix == "#FG" else "index_basket")
                                boards_by_code[code] = {
                                    "board_id": f"{code}.TDX",
                                    "symbol": code,
                                    "name": bname.strip(),
                                    "board_type": btype,
                                    "source": "tdx",
                                    "tdx_key": bname.strip(),
                                    "level": 0,
                                }
                elif current_board_code is not None:
                    for token in line.split(","):
                        token = token.strip()
                        if "#" not in token:
                            continue
                        mkt_hint, sym = token.split("#", 1)
                        ts_code = _symbol_to_ts_code(sym, market_hint=mkt_hint.strip())
                        if ts_code:
                            infoharbor_members.setdefault(current_board_code, set()).add(ts_code)

    # Build lookup by board name for supplementing block_gn.dat / block_fg.dat
    for code, info in boards_by_code.items():
        name_to_codes.setdefault(info["name"], []).append(code)

    # 3. Parse base.zip: tdxhy.cfg (stock -> industry/sub_industry) & block_gn.dat / block_fg.dat
    member_pairs: set[tuple[str, str, str]] = set()  # (board_code, ts_code, relation_type)

    # Add infoharbor_block.dat members first
    for bcode, ts_set in infoharbor_members.items():
        rel_type = boards_by_code.get(bcode, {}).get("board_type", "concept")
        for ts_code in ts_set:
            member_pairs.add((bcode, ts_code, rel_type))

    with zipfile.ZipFile(base_zip_path, "r") as bzf:
        # Industry / sub-industry hierarchy from tdxhy.cfg: mkt|symbol|T_code|||X_code
        if "tdxhy.cfg" in bzf.namelist():
            hy_text = bzf.read("tdxhy.cfg").decode("gbk", errors="ignore")
            for line in hy_text.splitlines():
                parts = line.strip().split("|")
                if len(parts) < 3:
                    continue
                mkt_hint = parts[0].strip()
                sym = parts[1].strip()
                ts_code = _symbol_to_ts_code(sym, market_hint=mkt_hint)
                if not ts_code:
                    continue
                t_code = parts[2].strip() if len(parts) > 2 else ""
                x_code = parts[5].strip() if len(parts) > 5 else ""

                # Attach stock to its exact industry and parent industry codes (e.g., T030501 -> T0305)
                if t_code:
                    candidates = [t_code]
                    if len(t_code) >= 5:
                        candidates.append(t_code[:5])
                    if len(t_code) >= 3:
                        candidates.append(t_code[:3])
                    for cand in candidates:
                        bcode = tdx_key_to_code.get(cand)
                        if bcode:
                            member_pairs.add((bcode, ts_code, "industry"))

                if x_code:
                    candidates = [x_code]
                    if len(x_code) >= 5:
                        candidates.append(x_code[:5])
                    if len(x_code) >= 3:
                        candidates.append(x_code[:3])
                    for cand in candidates:
                        bcode = tdx_key_to_code.get(cand)
                        if bcode:
                            member_pairs.add((bcode, ts_code, "sub_industry"))

        # Supplement concept/style members from block_gn.dat & block_fg.dat
        for dat_name, expected_type in (("block_gn.dat", "concept"), ("block_fg.dat", "style")):
            if dat_name not in bzf.namelist():
                continue
            parsed_blocks = parse_block_dat_bytes(bzf.read(dat_name))
            for bname, sym_list in parsed_blocks.items():
                matched_codes = [
                    c for c in name_to_codes.get(bname, [])
                    if boards_by_code[c]["board_type"] == expected_type
                ] or name_to_codes.get(bname, [])
                if not matched_codes:
                    continue
                bcode = matched_codes[0]
                for sym in sym_list:
                    ts_code = _symbol_to_ts_code(sym)
                    if ts_code:
                        member_pairs.add((bcode, ts_code, expected_type))

    # 4. Ensure every board_daily symbol is represented in board_basic (labeling 8800xx stats & retired explicitly)
    if known_board_daily_symbols:
        for sym in sorted(known_board_daily_symbols):
            if sym not in boards_by_code:
                is_stat = sym.startswith("8800")
                boards_by_code[sym] = {
                    "board_id": f"{sym}.TDX",
                    "symbol": sym,
                    "name": KNOWN_TDX_STAT_NAMES.get(sym, f"通达信统计指数{sym}" if is_stat else f"通达信历史停更指数{sym}"),
                    "board_type": "stat" if is_stat else "retired",
                    "source": "tdx",
                    "tdx_key": "",
                    "level": 0,
                }

    board_basic_rows = sorted(boards_by_code.values(), key=lambda r: r["board_id"])
    board_member_rows = sorted(
        (
            {
                "snapshot_date": int(snapshot_date),
                "board_id": f"{bcode}.TDX",
                "ts_code": ts_code,
                "symbol": ts_code.split(".", 1)[0],
                "source": "tdx",
                "relation_type": rel_type,
            }
            for bcode, ts_code, rel_type in member_pairs
        ),
        key=lambda r: (r["board_id"], r["ts_code"], r["relation_type"]),
    )
    return board_basic_rows, board_member_rows
