from typing import Any


def evaluate_playbooks(analysis: dict[str, Any], chart: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Run deterministic review playbooks for one stock analysis payload."""
    chart = chart or {}
    return [
        _theme_leader_playbook(analysis),
        _follow_repair_playbook(analysis, chart),
        _retreat_review_playbook(analysis),
        _data_confidence_playbook(analysis, chart),
    ]


def build_stock_position_narrative(analysis: dict[str, Any]) -> dict[str, Any]:
    """Classify stock position with deterministic, review-only evidence."""
    identity = analysis.get("identity", {}) or {}
    sector = analysis.get("sector_position", {}) or {}
    data_quality = analysis.get("data_quality", {}) or {}
    availability = analysis.get("data_availability", {}) or {}
    events = analysis.get("event_timeline", []) or []
    latest_event = events[0] if events else {}

    name = str(identity.get("name") or identity.get("symbol") or "该股")
    industry = str(sector.get("industry") or identity.get("industry") or "未分类板块")
    limit_up_count = int(_number(sector.get("limit_up_count")))
    first_count = int(_number(sector.get("first_board_count")))
    second_count = int(_number(sector.get("second_board_count")))
    high_count = int(_number(sector.get("high_board_count")))
    max_streak = int(_number(sector.get("max_streak_count")))
    stock_streak = int(_number(latest_event.get("streak_count")))
    break_count = int(_number(latest_event.get("break_count")))
    broken_ratio = _number(sector.get("broken_ratio_pct"))
    is_leader = bool(sector.get("stock_is_leader"))
    leader_names = [str(item) for item in sector.get("leader_names", []) if str(item)]
    category, label = _position_category(
        limit_up_count=limit_up_count,
        max_streak=max_streak,
        stock_streak=stock_streak,
        break_count=break_count,
        broken_ratio=broken_ratio,
        is_leader=is_leader,
        limit_up_event_count=int(_number(availability.get("limit_up_event_count"))),
    )
    verdict = _position_verdict(category, break_count, broken_ratio, bool(data_quality.get("ok", True)))
    flags = [str(item) for item in data_quality.get("flags", []) if str(item)]
    evidence_items = [
        {
            "label": "题材地位",
            "value": "板块代表股" if is_leader else "板块跟随股",
            "note": f"代表股：{'，'.join(leader_names) if leader_names else '暂无'}",
        },
        {
            "label": "板块宽度",
            "value": f"涨停 {limit_up_count} 只",
            "note": f"首板 {first_count}；二板 {second_count}；高标 {high_count}",
        },
        {
            "label": "梯队高度",
            "value": f"最高 {max_streak} 连板",
            "note": f"个股最新 {stock_streak} 连板",
        },
        {
            "label": "个股分歧",
            "value": f"炸板 {break_count} 次",
            "note": f"板块炸板占比 {broken_ratio:.1f}%",
        },
        {
            "label": "成交封单",
            "value": f"成交额 {latest_event.get('amount_text') or '-'}",
            "note": f"封单额 {latest_event.get('seal_amount_text') or '-'}",
        },
        {
            "label": "数据质量",
            "value": "通过" if data_quality.get("ok", True) else "待复核",
            "note": "；".join(flags) if flags else "本地数据质量未触发硬风险",
        },
    ]
    risk_notes = _position_risk_notes(break_count, broken_ratio, bool(data_quality.get("ok", True)), flags)
    return {
        "category": category,
        "label": label,
        "verdict": verdict,
        "summary": (
            f"{name} 在 {industry} 梯队中属于{label}；板块最高 {max_streak} 连板，"
            f"个股最新 {stock_streak} 连板，炸板 {break_count} 次。"
        ),
        "evidence_items": evidence_items,
        "risk_notes": risk_notes,
    }


def _theme_leader_playbook(analysis: dict[str, Any]) -> dict[str, Any]:
    sector = analysis.get("sector_position", {}) or {}
    limit_up_count = _number(sector.get("limit_up_count"))
    max_streak = _number(sector.get("max_streak_count"))
    is_leader = bool(sector.get("stock_is_leader"))
    leaders = "，".join(str(item) for item in sector.get("leader_names", [])[:5])
    evidence = [
        f"题材涨停 {int(limit_up_count)} 只",
        f"最高 {int(max_streak)} 连板",
        f"代表股：{leaders or '暂无'}",
    ]
    if limit_up_count >= 5 and is_leader:
        label = "CORE_LEADER_REVIEW"
        verdict = "题材代表股"
    elif limit_up_count > 0:
        label = "THEME_FOLLOW_REVIEW"
        verdict = "题材跟随股"
    else:
        label = "NO_THEME_EVIDENCE"
        verdict = "暂无题材梯队证据"
    return _result("theme_leader", "题材核心带队", label, verdict, evidence)


def _follow_repair_playbook(analysis: dict[str, Any], chart: dict[str, Any]) -> dict[str, Any]:
    latest = _latest_chart_point(chart)
    availability = analysis.get("data_availability", {}) or {}
    limit_up_events = _number(availability.get("limit_up_event_count"))
    if not latest:
        return _result(
            "follow_repair",
            "跟随修复",
            "DATA_PARTIAL",
            "缺少价格图表证据",
            ["缺少 close / MA5 / MA20 时间序列"],
            ["DATA_PARTIAL"],
        )

    close = _number(latest.get("close"))
    ma5 = _number(latest.get("ma5"))
    ma20 = _number(latest.get("ma20"))
    evidence = [f"收盘 {close:.2f}", f"MA5 {ma5:.2f}", f"MA20 {ma20:.2f}"]
    risk_flags: list[str] = []
    if ma5 and close < ma5:
        evidence.append("未站上 MA5")
        risk_flags.append("BELOW_MA5")
    if ma20 and close < ma20:
        evidence.append("未站上 MA20")
        risk_flags.append("BELOW_MA20")
    if limit_up_events == 0:
        evidence.append("未进入涨停池")
        risk_flags.append("NO_LIMIT_UP_EVENT")

    if risk_flags:
        return _result("follow_repair", "跟随修复", "FOLLOW_REPAIR_NOT_CONFIRMED", "修复未确认", evidence, risk_flags)
    return _result("follow_repair", "跟随修复", "REPAIR_CONFIRMED", "修复已站上关键均线", evidence)


def _retreat_review_playbook(analysis: dict[str, Any]) -> dict[str, Any]:
    events = analysis.get("event_timeline", []) or []
    latest_event = events[0] if events else {}
    sector = analysis.get("sector_position", {}) or {}
    break_count = _number(latest_event.get("break_count"))
    broken_ratio = _number(sector.get("broken_ratio_pct"))
    evidence = [f"炸板 {int(break_count)} 次", f"题材炸板占比 {broken_ratio:.1f}%"]
    if break_count >= 3 or broken_ratio >= 50:
        return _result(
            "retreat_review",
            "撤退合理性",
            "RETREAT_REASONABLE",
            "撤退符合风险纪律",
            evidence,
            ["BROKEN_BOARD_RISK"],
        )
    return _result("retreat_review", "撤退合理性", "RETREAT_NEEDS_REVIEW", "撤退理由需要复核", evidence)


def _data_confidence_playbook(analysis: dict[str, Any], chart: dict[str, Any]) -> dict[str, Any]:
    data_quality = analysis.get("data_quality", {}) or {}
    availability = analysis.get("data_availability", {}) or {}
    points = chart.get("points", []) if isinstance(chart, dict) else []
    missing_notes = list(availability.get("missing_notes", []) or [])
    flags = list(data_quality.get("flags", []) or [])
    evidence = [
        f"价格历史：{'已覆盖' if availability.get('price_history_available') else '缺失'}",
        f"图表点数：{len(points)}",
    ]
    evidence.extend(str(item) for item in missing_notes[:3])
    if data_quality.get("ok") and points:
        return _result("data_confidence", "数据置信", "DATA_OK", "证据链可复核", evidence)
    return _result("data_confidence", "数据置信", "DATA_PARTIAL", "证据链不完整", evidence, flags or ["DATA_PARTIAL"])


def _position_category(
    *,
    limit_up_count: int,
    max_streak: int,
    stock_streak: int,
    break_count: int,
    broken_ratio: float,
    is_leader: bool,
    limit_up_event_count: int,
) -> tuple[str, str]:
    if limit_up_count <= 0 or limit_up_event_count <= 0:
        return "NO_THEME_EVIDENCE", "证据不足"
    if is_leader:
        return "CORE_LEADER", "题材代表股"
    if break_count >= 3 or broken_ratio >= 50 or limit_up_count <= 1:
        return "LAGGARD_REVIEW", "滞后观察股"
    if max_streak >= 2 and stock_streak <= 1:
        return "FOLLOW_REPAIR", "跟随修复股"
    return "THEME_FOLLOWER", "题材跟随股"


def _position_verdict(category: str, break_count: int, broken_ratio: float, data_ok: bool) -> str:
    if category == "NO_THEME_EVIDENCE":
        return "缺少涨停或题材梯队证据"
    if break_count >= 3 or broken_ratio >= 50:
        if category == "CORE_LEADER":
            return "代表股但分歧高，优先复核回封质量"
        return "跟随地位偏弱，优先复核分歧来源"
    if not data_ok:
        return "定位可读但数据质量需先复核"
    if category == "CORE_LEADER":
        return "题材代表性较强，继续复核持续性证据"
    if category == "FOLLOW_REPAIR":
        return "跟随修复成立，继续复核能否进入前排"
    if category == "LAGGARD_REVIEW":
        return "梯队地位偏后，优先复核是否掉队"
    return "题材跟随，优先复核是否具备辨识度"


def _position_risk_notes(break_count: int, broken_ratio: float, data_ok: bool, flags: list[str]) -> list[str]:
    notes: list[str] = []
    if break_count >= 3 or broken_ratio >= 50:
        notes.append("个股或板块分歧高，必须复核炸板次数、回封时间和封单变化。")
    if not data_ok:
        notes.append("数据质量缺口会降低均线、动量和回撤结论可信度。")
    if flags:
        notes.append(f"硬风险标签：{'；'.join(flags)}。")
    if not notes:
        notes.append("当前定位未触发硬风险，但仍需对照原始涨停事件复核。")
    return notes


def _latest_chart_point(chart: dict[str, Any]) -> dict[str, Any]:
    points = chart.get("points", []) if isinstance(chart, dict) else []
    return points[-1] if points else {}


def _result(
    playbook_id: str,
    name: str,
    label: str,
    verdict: str,
    evidence: list[str],
    risk_flags: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "id": playbook_id,
        "name": name,
        "label": label,
        "verdict": verdict,
        "evidence": evidence,
        "risk_flags": risk_flags or [],
    }


def _number(value: Any) -> float:
    try:
        if value is None or value == "":
            return 0.0
        return float(value)
    except (TypeError, ValueError):
        return 0.0
