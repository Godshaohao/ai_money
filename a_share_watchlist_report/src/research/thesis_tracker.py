from typing import Any


def build_thesis_tracker(analysis: dict[str, Any]) -> list[dict[str, Any]]:
    identity = _record(analysis.get("identity"))
    sector = _record(analysis.get("sector_position"))
    data_quality = _record(analysis.get("data_quality"))
    availability = _record(analysis.get("data_availability"))
    events = _records(analysis.get("event_timeline"))
    candidates = _records(_record(analysis.get("strategy")).get("candidates"))

    return [
        _topic_leadership(identity, sector, events),
        _price_confirmation(identity, availability, candidates),
        _risk_discipline(identity, data_quality, sector, events, candidates),
    ]


def _topic_leadership(
    identity: dict[str, Any],
    sector: dict[str, Any],
    events: list[dict[str, Any]],
) -> dict[str, Any]:
    name = _name(identity)
    industry = _text(sector.get("industry")) or _text(identity.get("industry")) or "未分类题材"
    leader_names = [str(item) for item in sector.get("leader_names", []) if str(item)]
    is_leader = bool(sector.get("stock_is_leader"))
    max_streak = _int(sector.get("max_streak_count"))
    broken_count = _int(sector.get("broken_count"))
    broken_ratio = _float(sector.get("broken_ratio_pct"))
    latest_break_count = _int(events[0].get("break_count")) if events else 0

    evidence = [
        _text(sector.get("position_summary")) or f"{industry} 暂无完整题材梯队摘要。",
        f"最高 {max_streak} 连板。" if max_streak else "暂未形成明确连板高度。",
    ]
    if leader_names:
        evidence.append(f"代表股：{'，'.join(leader_names[:5])}。")
    if is_leader:
        evidence.append(f"{name} 已进入本地代表股列表。")

    counter_evidence: list[str] = []
    if latest_break_count:
        counter_evidence.append(f"{name} 最新涨停炸板 {latest_break_count} 次，核心带队质量需要复核。")
    if broken_count:
        counter_evidence.append(f"{industry} 当日炸板 {broken_count} 只，板块分歧约 {broken_ratio:.1f}%。")
    if not is_leader:
        counter_evidence.append(f"{name} 暂未进入本地代表股列表，可能只是跟随修复。")

    return {
        "id": "topic_leadership",
        "title": "题材带队假设",
        "status": "active_review" if is_leader else "watch_review",
        "thesis": (
            f"{name}是{industry}的题材代表股，但需要用回封质量和梯队延续确认。"
            if is_leader
            else f"{name}暂未确认是{industry}题材代表股，当前更适合按跟随修复复核。"
        ),
        "evidence": evidence,
        "counter_evidence": counter_evidence,
        "invalidation_criteria": [
            "后续涨停池不再进入代表股列表。",
            "板块涨停宽度明显收缩，最高板断裂且无补涨。",
            "个股继续高频炸板，无法形成稳定回封。",
        ],
        "review_questions": [
            "同题材最高板和首板数量是否继续扩散？",
            "代表股是否由该股带动，还是由其他个股带队？",
        ],
    }


def _price_confirmation(
    identity: dict[str, Any],
    availability: dict[str, Any],
    candidates: list[dict[str, Any]],
) -> dict[str, Any]:
    name = _name(identity)
    watch_candidate = _first_candidate(candidates, "watchlist")
    source_row = _record(watch_candidate.get("source_row"))
    price_available = bool(availability.get("price_history_available", False))
    reason = _text(watch_candidate.get("reason"))

    evidence: list[str] = []
    if reason:
        evidence.append(reason)
    if price_available:
        evidence.append("价格历史已覆盖，可复核 MA、动量和回撤。")
    if source_row:
        if "momentum_12m" in source_row:
            evidence.append(f"12M 动量 {_percent(source_row.get('momentum_12m'))}。")
        if "max_drawdown_60d" in source_row:
            evidence.append(f"60 日回撤 {_percent(source_row.get('max_drawdown_60d'))}。")

    counter_evidence = []
    if not price_available:
        counter_evidence.append("价格历史缺失，无法复核 MA、动量和回撤。")
    drawdown = _float(source_row.get("max_drawdown_60d"))
    if drawdown <= -0.3:
        counter_evidence.append(f"60 日回撤 {_percent(drawdown)}，趋势修复仍有反复风险。")

    return {
        "id": "price_confirmation",
        "title": "价格确认假设",
        "status": "active_review" if price_available else "data_review",
        "thesis": f"{name}的涨停复核需要价格历史确认，重点看是否站稳关键均线与回撤是否收敛。",
        "evidence": evidence or ["暂无可用价格证据。"],
        "counter_evidence": counter_evidence,
        "invalidation_criteria": [
            "价格跌回关键均线下方且无法收复。",
            "动量转弱并伴随成交额萎缩。",
            "回撤继续扩大，说明承接不足。",
        ],
        "review_questions": [
            "当前价格是否在 MA20 / MA60 / MA200 上方？",
            "放量来自主动修复还是高位分歧换手？",
        ],
    }


def _risk_discipline(
    identity: dict[str, Any],
    data_quality: dict[str, Any],
    sector: dict[str, Any],
    events: list[dict[str, Any]],
    candidates: list[dict[str, Any]],
) -> dict[str, Any]:
    name = _name(identity)
    latest = events[0] if events else {}
    latest_break_count = _int(latest.get("break_count"))
    broken_ratio = _float(sector.get("broken_ratio_pct"))
    limit_up_candidate = _first_candidate(candidates, "limit_up")
    flags = [str(flag) for flag in data_quality.get("flags", []) if str(flag)]
    risk_flags = _text(limit_up_candidate.get("risk_flags"))

    evidence: list[str] = []
    if latest:
        evidence.append(
            f"最新涨停 {latest.get('trade_date', '')}，{_int(latest.get('streak_count'))} 连板，"
            f"炸板 {latest_break_count} 次，成交额 {_text(latest.get('amount_text')) or '-'}。"
        )
    if risk_flags:
        evidence.append(f"策略风险标签：{risk_flags}。")
    if flags:
        evidence.append(f"数据质量标记：{'，'.join(flags)}。")

    counter_evidence: list[str] = []
    if latest_break_count >= 3:
        counter_evidence.append("高频炸板说明盘中分歧大，需优先复核回封质量。")
    if broken_ratio >= 30:
        counter_evidence.append(f"板块炸板占比 {broken_ratio:.1f}%，题材内部一致性不足。")
    if not data_quality.get("ok", True):
        counter_evidence.append("数据质量未通过，不能直接使用衍生指标下结论。")

    return {
        "id": "risk_discipline",
        "title": "风险纪律假设",
        "status": "risk_review" if counter_evidence else "active_review",
        "thesis": f"{name}的复核应先验证风险是否可解释，再讨论题材和价格证据。",
        "evidence": evidence or ["暂无风险证据记录。"],
        "counter_evidence": counter_evidence,
        "invalidation_criteria": [
            "数据质量缺口没有修复。",
            "炸板次数继续升高，且回封时间持续后移。",
            "同题材代表股转弱，个股无法独立走强。",
        ],
        "review_questions": [
            "炸板来自市场分歧、板块退潮，还是个股自身抛压？",
            "数据质量缺口修复后，策略标签是否仍然一致？",
        ],
    }


def _first_candidate(candidates: list[dict[str, Any]], module: str) -> dict[str, Any]:
    for candidate in candidates:
        if _text(candidate.get("module")) == module:
            return candidate
    return candidates[0] if candidates else {}


def _record(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _records(value: Any) -> list[dict[str, Any]]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _name(identity: dict[str, Any]) -> str:
    return _text(identity.get("name")) or _text(identity.get("symbol")) or "该股票"


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _int(value: Any) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def _float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _percent(value: Any) -> str:
    number = _float(value)
    if abs(number) <= 3:
        number *= 100
    return f"{number:.2f}%"
