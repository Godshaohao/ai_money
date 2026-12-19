from typing import Any


def build_catalyst_calendar(analysis: dict[str, Any]) -> list[dict[str, Any]]:
    calendar: list[dict[str, Any]] = []
    for event in _records(analysis.get("event_timeline"))[:10]:
        date = _text(event.get("trade_date"))
        calendar.append(
            {
                "date": date,
                "category": "涨停事件",
                "title": (
                    f"{_text(event.get('event_profile')) or '涨停'}："
                    f"{_int(event.get('streak_count'))} 连板，炸板 {_int(event.get('break_count'))} 次"
                ),
                "evidence": (
                    f"成交额 {_text(event.get('amount_text')) or '-'}，"
                    f"封单 {_text(event.get('seal_amount_text')) or '-'}，"
                    f"首封 {_text(event.get('first_limit_time')) or '-'}，"
                    f"末封 {_text(event.get('last_limit_time')) or '-'}"
                ),
                "review_focus": "复核回封质量、封单变化和次日承接。",
                "source": "limit_up_pool",
                "status": "observed",
            }
        )

    sector = _record(analysis.get("sector_position"))
    if sector:
        calendar.append(
            {
                "date": _text(sector.get("trade_date")),
                "category": "题材梯队",
                "title": (
                    f"{_text(sector.get('industry')) or '未分类题材'} 梯队："
                    f"涨停 {_int(sector.get('limit_up_count'))} 只，"
                    f"最高 {_int(sector.get('max_streak_count'))} 连板"
                ),
                "evidence": _text(sector.get("position_summary")) or "暂无题材梯队摘要。",
                "review_focus": "复核题材宽度、最高板、首板扩散和代表股是否一致。",
                "source": "sector_echelon",
                "status": "observed",
            }
        )

    for candidate in _records(_record(analysis.get("strategy")).get("candidates"))[:3]:
        calendar.append(
            {
                "date": _text(candidate.get("trade_date")),
                "category": "策略复核",
                "title": f"{_text(candidate.get('module')) or 'strategy'}：{_text(candidate.get('label'))}",
                "evidence": _text(candidate.get("reason")) or f"复核分 {_text(candidate.get('score')) or '-'}。",
                "review_focus": "核对策略标签对应的原始字段，不把标签当结论。",
                "source": _text(candidate.get("source_table")) or "strategy_repository",
                "status": "observed",
            }
        )

    availability = _record(analysis.get("data_availability"))
    for note in availability.get("missing_notes", []) if isinstance(availability.get("missing_notes"), list) else []:
        calendar.append(
            {
                "date": "",
                "category": "数据质量",
                "title": "数据缺口待复核",
                "evidence": str(note),
                "review_focus": "先补齐数据契约，再读取衍生指标。",
                "source": "data_quality_status",
                "status": "observed",
            }
        )

    return sorted(calendar, key=lambda item: _text(item.get("date")), reverse=True)


def _record(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _records(value: Any) -> list[dict[str, Any]]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _int(value: Any) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0
