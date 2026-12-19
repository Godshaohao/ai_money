from typing import Any


def build_chart_registry(analysis: dict[str, Any]) -> list[dict[str, Any]]:
    availability = _record(analysis.get("data_availability"))
    events = _records(analysis.get("event_timeline"))
    sector = _record(analysis.get("sector_position"))
    candidates = _records(_record(analysis.get("strategy")).get("candidates"))

    price_available = bool(availability.get("price_history_available"))
    sector_available = _int(availability.get("sector_event_count")) > 0 or _int(sector.get("limit_up_count")) > 0
    score_available = bool(candidates)
    timeline_available = bool(events)

    return [
        {
            "id": "price_review",
            "title": "价格复盘图",
            "chart_type": "line_volume",
            "status": "available" if price_available else "missing",
            "source_names": ["prices.parquet", "limit_up_pool"],
            "evidence_fields": ["date", "close", "ma5", "ma20", "ma60", "ma200", "amount", "trade_date", "break_count"],
            "purpose": "复核趋势、关键均线、成交额和涨停事件位置。",
            "gap_reason": "" if price_available else "价格历史缺失，无法渲染 MA、动量和回撤证据。",
        },
        {
            "id": "sector_ladder",
            "title": "题材梯队图",
            "chart_type": "bar_ladder",
            "status": "available" if sector_available else "missing",
            "source_names": ["limit_up_pool", "sector_echelon"],
            "evidence_fields": [
                "industry",
                "limit_up_count",
                "first_board_count",
                "second_board_count",
                "high_board_count",
                "max_streak_count",
                "broken_count",
            ],
            "purpose": "复核题材宽度、高度、断层和分歧。",
            "gap_reason": "" if sector_available else "涨停池缺少该题材记录，无法渲染梯队。",
        },
        {
            "id": "score_breakdown",
            "title": "策略分拆图",
            "chart_type": "score_stack",
            "status": "available" if score_available else "missing",
            "source_names": ["limit_up_strategy_review", "strategy_candidates"],
            "evidence_fields": [
                "data_confidence_score",
                "board_quality_score",
                "theme_position_score",
                "risk_penalty_score",
                "review_score",
                "review_label",
            ],
            "purpose": "复核策略标签由哪些证据字段组成。",
            "gap_reason": "" if score_available else "策略候选为空，无法渲染分拆。",
        },
        {
            "id": "event_timeline",
            "title": "事件时间线",
            "chart_type": "timeline",
            "status": "available" if timeline_available else "missing",
            "source_names": ["limit_up_pool", "dragon_tiger"],
            "evidence_fields": [
                "trade_date",
                "event_profile",
                "streak_count",
                "break_count",
                "first_limit_time",
                "last_limit_time",
                "amount",
                "seal_amount",
            ],
            "purpose": "复核涨停、炸板、回封、龙虎榜等事件顺序。",
            "gap_reason": "" if timeline_available else "暂无涨停事件，无法渲染事件时间线。",
        },
    ]


def _record(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _records(value: Any) -> list[dict[str, Any]]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _int(value: Any) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0
