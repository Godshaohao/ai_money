from pathlib import Path
from typing import Any

import pandas as pd

from src.research.catalyst_calendar import build_catalyst_calendar
from src.research.chart_registry import build_chart_registry
from src.research.source_log import SourceEntry, SourceLog
from src.research.thesis_tracker import build_thesis_tracker
from src.stock_analysis import build_stock_analysis
from src.stock_chart import build_stock_chart


TRACKED_ARTIFACTS = {
    "limit_up_pool": "limit_up_pool.csv",
    "limit_up_strategy_review": "limit_up_strategy_review.csv",
    "excluded_stocks": "excluded_stocks.csv",
    "watchlist": "watchlist.csv",
    "dragon_tiger": "dragon_tiger.csv",
}


def build_research_context(
    symbol: str,
    output_dir: Path,
    db_path: Path | None = None,
    strategy_detail: dict[str, Any] | None = None,
) -> dict[str, Any]:
    normalized_symbol = str(symbol).zfill(6)
    output_path = Path(output_dir)
    chart = build_stock_chart(output_path.parent, output_path, normalized_symbol)
    analysis = build_stock_analysis(normalized_symbol, output_path, strategy_detail=strategy_detail, chart=chart)
    artifact_frames = _read_artifact_frames(output_path)
    source_log = _build_source_log(artifact_frames, output_path, analysis)
    identity = _merge_identity(normalized_symbol, analysis.get("identity", {}), artifact_frames)

    analysis["identity"] = identity
    thesis_tracker = build_thesis_tracker(analysis)
    catalyst_calendar = build_catalyst_calendar(analysis)
    chart_registry = build_chart_registry(analysis)
    return {
        "symbol": normalized_symbol,
        "identity": identity,
        "summary": {
            "review_state": analysis.get("review_brief", {}).get("review_state", "待复核"),
            "headline": analysis.get("review_brief", {}).get("headline", ""),
            "data_quality_ok": bool(analysis.get("data_quality", {}).get("ok", False)),
            "source_count": len(source_log.to_dict()["sources"]),
        },
        "source_log": source_log.to_dict(),
        "analysis": analysis,
        "research_sections": {
            "topic_ladder": analysis.get("sector_position", {}),
            "latest_event": (analysis.get("event_timeline") or [{}])[0],
            "risk_review": analysis.get("data_quality", {}),
            "strategy_evidence": analysis.get("strategy", {}),
            "thesis_tracker": thesis_tracker,
            "catalyst_calendar": catalyst_calendar,
            "chart_registry": chart_registry,
            "chart": chart,
        },
    }


def _read_artifact_frames(output_dir: Path) -> dict[str, pd.DataFrame]:
    frames: dict[str, pd.DataFrame] = {}
    for name, filename in TRACKED_ARTIFACTS.items():
        path = output_dir / filename
        if path.exists():
            frames[name] = pd.read_csv(path)
        else:
            frames[name] = pd.DataFrame()
    return frames


def _build_source_log(
    artifact_frames: dict[str, pd.DataFrame],
    output_dir: Path,
    analysis: dict[str, Any],
) -> SourceLog:
    log = SourceLog()
    for name, frame in artifact_frames.items():
        if frame.empty:
            continue
        log.add(
            SourceEntry(
                name=name,
                source_type="csv",
                path=str(output_dir / TRACKED_ARTIFACTS[name]),
                as_of=_as_of(frame),
                fields=[str(column) for column in frame.columns],
                row_count=int(len(frame)),
                is_cached=False,
            )
        )

    data_availability = analysis.get("data_availability", {})
    if not data_availability.get("price_history_available", True):
        notes = data_availability.get("missing_notes", [])
        message = next((str(note) for note in notes if "价格历史" in str(note)), "价格历史缺失")
        log.add_error("price_history", message)
    for flag in analysis.get("data_quality", {}).get("flags", []):
        if "no price data" in str(flag).lower():
            continue
        log.add_error("data_quality", str(flag))
    return log


def _merge_identity(
    symbol: str,
    identity: dict[str, Any],
    artifact_frames: dict[str, pd.DataFrame],
) -> dict[str, str]:
    name = str(identity.get("name") or "")
    industry = str(identity.get("industry") or "")
    if name and industry:
        return {"symbol": symbol, "name": name, "industry": industry}

    for frame in artifact_frames.values():
        if frame.empty or "symbol" not in frame.columns:
            continue
        matched = frame.loc[frame["symbol"].astype(str).str.zfill(6) == symbol]
        if matched.empty:
            continue
        row = matched.iloc[0]
        name = name or str(row.get("name") or "")
        industry = industry or str(row.get("industry") or "")
        if name and industry:
            break
    return {"symbol": symbol, "name": name, "industry": industry}


def _as_of(frame: pd.DataFrame) -> str:
    if "trade_date" in frame.columns and not frame["trade_date"].dropna().empty:
        return str(frame["trade_date"].dropna().astype(str).max())
    if "date" in frame.columns and not frame["date"].dropna().empty:
        return str(frame["date"].dropna().astype(str).max())
    return ""
