from src.strategy_lib.registry import build_stock_position_narrative, evaluate_playbooks


def test_evaluate_playbooks_marks_core_leader_and_reasonable_retreat() -> None:
    analysis = {
        "identity": {"symbol": "603538", "name": "美诺华", "industry": "化学制药"},
        "data_quality": {"ok": True, "flags": []},
        "data_availability": {
            "price_history_available": True,
            "limit_up_event_count": 1,
            "review_record_count": 1,
            "missing_notes": [],
        },
        "event_timeline": [
            {
                "trade_date": "2026-07-10",
                "break_count": 9,
                "streak_count": 1,
                "amount_text": "21.35 亿",
            }
        ],
        "sector_position": {
            "industry": "化学制药",
            "limit_up_count": 7,
            "max_streak_count": 2,
            "broken_ratio_pct": 85.7,
            "stock_is_leader": True,
            "leader_names": ["立方制药", "美诺华", "常山药业"],
        },
    }
    chart = {
        "points": [
            {"date": "2026-07-09", "close": 28.07, "ma5": 28.5, "ma20": 27.0, "amount": 2_200_000_000},
            {"date": "2026-07-10", "close": 30.88, "ma5": 29.1, "ma20": 27.2, "amount": 2_100_000_000},
        ]
    }

    results = evaluate_playbooks(analysis, chart)

    by_id = {item["id"]: item for item in results}
    assert by_id["theme_leader"]["label"] == "CORE_LEADER_REVIEW"
    assert by_id["theme_leader"]["verdict"] == "题材代表股"
    assert "涨停 7" in by_id["theme_leader"]["evidence"][0]
    assert by_id["retreat_review"]["label"] == "RETREAT_REASONABLE"
    assert "炸板 9" in "；".join(by_id["retreat_review"]["evidence"])
    assert by_id["data_confidence"]["label"] == "DATA_OK"


def test_evaluate_playbooks_marks_follow_repair_when_not_in_ladder_and_below_ma() -> None:
    analysis = {
        "identity": {"symbol": "605589", "name": "圣泉集团", "industry": "电子化学品"},
        "data_quality": {"ok": True, "flags": []},
        "data_availability": {
            "price_history_available": True,
            "limit_up_event_count": 0,
            "review_record_count": 0,
            "missing_notes": ["涨停池没有该股事件，无法复核板位、炸板和封单。"],
        },
        "event_timeline": [],
        "sector_position": {
            "industry": "电子化学品",
            "limit_up_count": 0,
            "broken_ratio_pct": 0.0,
            "stock_is_leader": False,
            "leader_names": [],
        },
    }
    chart = {"points": [{"date": "2026-07-14", "close": 51.95, "ma5": 53.88, "ma20": 62.11, "amount": 2_046_000_000}]}

    results = evaluate_playbooks(analysis, chart)

    by_id = {item["id"]: item for item in results}
    assert by_id["theme_leader"]["label"] == "NO_THEME_EVIDENCE"
    assert by_id["follow_repair"]["label"] == "FOLLOW_REPAIR_NOT_CONFIRMED"
    assert "未站上 MA5" in "；".join(by_id["follow_repair"]["evidence"])


def test_build_stock_position_narrative_explains_core_leader_with_raw_evidence() -> None:
    analysis = {
        "identity": {"symbol": "603538", "name": "美诺华", "industry": "化学制药"},
        "data_quality": {"ok": False, "flags": ["no price data", "HISTORY_GAP"]},
        "data_availability": {"limit_up_event_count": 2},
        "event_timeline": [
            {
                "trade_date": "2026-07-10",
                "break_count": 9,
                "streak_count": 1,
                "amount_text": "21.35 亿",
                "seal_amount_text": "5593.85 万",
            }
        ],
        "sector_position": {
            "industry": "化学制药",
            "limit_up_count": 2,
            "first_board_count": 1,
            "second_board_count": 1,
            "high_board_count": 0,
            "max_streak_count": 2,
            "broken_ratio_pct": 50.0,
            "stock_is_leader": True,
            "leader_names": ["恒瑞医药", "美诺华"],
        },
    }

    narrative = build_stock_position_narrative(analysis)

    assert narrative["category"] == "CORE_LEADER"
    assert narrative["label"] == "题材代表股"
    assert narrative["verdict"] == "代表股但分歧高，优先复核回封质量"
    assert narrative["summary"] == "美诺华 在 化学制药 梯队中属于题材代表股；板块最高 2 连板，个股最新 1 连板，炸板 9 次。"
    assert narrative["evidence_items"] == [
        {"label": "题材地位", "value": "板块代表股", "note": "代表股：恒瑞医药，美诺华"},
        {"label": "板块宽度", "value": "涨停 2 只", "note": "首板 1；二板 1；高标 0"},
        {"label": "梯队高度", "value": "最高 2 连板", "note": "个股最新 1 连板"},
        {"label": "个股分歧", "value": "炸板 9 次", "note": "板块炸板占比 50.0%"},
        {"label": "成交封单", "value": "成交额 21.35 亿", "note": "封单额 5593.85 万"},
        {"label": "数据质量", "value": "待复核", "note": "no price data；HISTORY_GAP"},
    ]
    assert "分歧高" in narrative["risk_notes"][0]
    assert "数据质量缺口" in narrative["risk_notes"][1]


def test_build_stock_position_narrative_marks_follow_repair_and_laggard() -> None:
    follow = build_stock_position_narrative(
        {
            "identity": {"symbol": "605589", "name": "圣泉集团", "industry": "电子化学品"},
            "data_quality": {"ok": True, "flags": []},
            "data_availability": {"limit_up_event_count": 1},
            "event_timeline": [{"trade_date": "2026-07-10", "break_count": 0, "streak_count": 1}],
            "sector_position": {
                "industry": "电子化学品",
                "limit_up_count": 6,
                "first_board_count": 4,
                "second_board_count": 2,
                "high_board_count": 0,
                "max_streak_count": 2,
                "broken_ratio_pct": 16.7,
                "stock_is_leader": False,
                "leader_names": ["强势样本"],
            },
        }
    )
    laggard = build_stock_position_narrative(
        {
            "identity": {"symbol": "000001", "name": "样本股", "industry": "低位题材"},
            "data_quality": {"ok": True, "flags": []},
            "data_availability": {"limit_up_event_count": 1},
            "event_timeline": [{"trade_date": "2026-07-10", "break_count": 4, "streak_count": 1}],
            "sector_position": {
                "industry": "低位题材",
                "limit_up_count": 1,
                "first_board_count": 1,
                "second_board_count": 0,
                "high_board_count": 0,
                "max_streak_count": 1,
                "broken_ratio_pct": 100.0,
                "stock_is_leader": False,
                "leader_names": ["样本股"],
            },
        }
    )

    assert follow["category"] == "FOLLOW_REPAIR"
    assert follow["label"] == "跟随修复股"
    assert any(item["label"] == "题材地位" and item["value"] == "板块跟随股" for item in follow["evidence_items"])
    assert laggard["category"] == "LAGGARD_REVIEW"
    assert laggard["label"] == "滞后观察股"
    assert "分歧高" in "；".join(laggard["risk_notes"])
