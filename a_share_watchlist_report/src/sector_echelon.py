import pandas as pd


SECTOR_ECHELON_COLUMNS = [
    "trade_date",
    "industry",
    "limit_up_count",
    "first_board_count",
    "second_board_count",
    "high_board_count",
    "max_streak_count",
    "broken_count",
    "total_amount",
    "leader_symbols",
    "leader_names",
    "echelon_summary",
    "height_label",
    "breadth_label",
    "break_label",
    "ladder_gap_label",
    "leader_count",
    "diagnostic_summary",
]


def build_sector_echelons(limit_up_pool: pd.DataFrame) -> pd.DataFrame:
    if limit_up_pool.empty:
        return pd.DataFrame(columns=SECTOR_ECHELON_COLUMNS)

    frame = limit_up_pool.copy()
    frame["symbol"] = frame["symbol"].astype(str).str.zfill(6)
    frame["industry"] = frame["industry"].fillna("未分类").astype(str)
    frame["trade_date"] = frame["trade_date"].astype(str)
    frame["streak_count"] = pd.to_numeric(frame["streak_count"], errors="coerce").fillna(1).astype(int)
    frame["break_count"] = pd.to_numeric(frame["break_count"], errors="coerce").fillna(0).astype(int)
    frame["amount"] = pd.to_numeric(frame["amount"], errors="coerce").fillna(0.0)

    rows: list[dict] = []
    for (trade_date, industry), group in frame.groupby(["trade_date", "industry"], sort=True):
        leaders = group.sort_values(["streak_count", "amount"], ascending=[False, False]).head(5)
        first_count = int((group["streak_count"] == 1).sum())
        second_count = int((group["streak_count"] == 2).sum())
        high_count = int((group["streak_count"] >= 3).sum())
        broken_count = int((group["break_count"] > 0).sum())
        max_streak = int(group["streak_count"].max())
        limit_up_count = int(len(group))
        height_label = _height_label(max_streak, high_count)
        breadth_label = _breadth_label(limit_up_count)
        break_label = _break_label(limit_up_count, broken_count)
        ladder_gap_label = _ladder_gap_label(first_count, second_count, high_count, max_streak)
        rows.append(
            {
                "trade_date": trade_date,
                "industry": industry,
                "limit_up_count": limit_up_count,
                "first_board_count": first_count,
                "second_board_count": second_count,
                "high_board_count": high_count,
                "max_streak_count": max_streak,
                "broken_count": broken_count,
                "total_amount": float(group["amount"].sum()),
                "leader_symbols": ",".join(leaders["symbol"].astype(str).tolist()),
                "leader_names": ",".join(leaders["name"].astype(str).tolist()),
                "echelon_summary": (
                    f"涨停 {limit_up_count}；首板 {first_count}；二板 {second_count}；"
                    f"高标 {high_count}；最高 {max_streak} 连板；炸板 {broken_count}"
                ),
                "height_label": height_label,
                "breadth_label": breadth_label,
                "break_label": break_label,
                "ladder_gap_label": ladder_gap_label,
                "leader_count": int(len(leaders)),
                "diagnostic_summary": (
                    f"高度：{height_label}；宽度：{breadth_label}；"
                    f"断层：{ladder_gap_label}；炸板：{break_label}"
                ),
            }
        )

    return pd.DataFrame(rows, columns=SECTOR_ECHELON_COLUMNS).sort_values(
        ["trade_date", "limit_up_count", "max_streak_count", "total_amount"],
        ascending=[False, False, False, False],
    ).reset_index(drop=True)


def _height_label(max_streak: int, high_count: int) -> str:
    if high_count > 0 or max_streak >= 3:
        return "高标带队"
    if max_streak == 2:
        return "二板试高度"
    return "首板发酵"


def _breadth_label(limit_up_count: int) -> str:
    if limit_up_count >= 8:
        return "宽度强"
    if limit_up_count >= 4:
        return "宽度成型"
    if limit_up_count >= 2:
        return "小梯队"
    return "单点"


def _break_label(limit_up_count: int, broken_count: int) -> str:
    if limit_up_count <= 0 or broken_count <= 0:
        return "封板稳定"
    if broken_count / limit_up_count >= 0.5:
        return "分歧偏高"
    return "有分歧"


def _ladder_gap_label(first_count: int, second_count: int, high_count: int, max_streak: int) -> str:
    if high_count > 0 and second_count == 0:
        return "中位断层"
    if max_streak >= 2 and first_count == 0:
        return "首板缺位"
    if max_streak <= 1:
        return "高度不足"
    return "梯队连续"
