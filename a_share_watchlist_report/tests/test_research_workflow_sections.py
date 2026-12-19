from src.research.catalyst_calendar import build_catalyst_calendar
from src.research.chart_registry import build_chart_registry
from src.research.thesis_tracker import build_thesis_tracker


def _analysis() -> dict:
    return {
        "identity": {"symbol": "603538", "name": "美诺华", "industry": "化学制药"},
        "data_quality": {"ok": True, "flags": []},
        "data_availability": {
            "price_history_available": True,
            "limit_up_event_count": 2,
            "sector_event_count": 9,
            "strategy_candidate_count": 3,
            "review_record_count": 2,
            "dragon_tiger_count": 0,
            "missing_notes": [],
        },
        "event_timeline": [
            {
                "trade_date": "2026-07-15",
                "event_profile": "分歧回封",
                "streak_count": 1,
                "break_count": 3,
                "amount_text": "38.66 亿",
                "seal_amount_text": "1.07 亿",
                "first_limit_time": "09:58:38",
                "last_limit_time": "14:43:53",
            },
            {
                "trade_date": "2026-07-10",
                "event_profile": "分歧回封",
                "streak_count": 1,
                "break_count": 9,
                "amount_text": "21.35 亿",
                "seal_amount_text": "5593.85 万",
                "first_limit_time": "10:07:58",
                "last_limit_time": "13:26:58",
            },
        ],
        "sector_position": {
            "trade_date": "2026-07-15",
            "industry": "化学制药",
            "position_summary": "化学制药 当日涨停 9 只，炸板 2 只，最高 4 连板。",
            "limit_up_count": 9,
            "first_board_count": 7,
            "second_board_count": 1,
            "high_board_count": 1,
            "max_streak_count": 4,
            "broken_count": 2,
            "broken_ratio_pct": 22.2,
            "leader_names": ["哈药股份", "迪哲医药-U", "美诺华"],
            "stock_is_leader": True,
        },
        "strategy": {
            "candidates": [
                {
                    "module": "watchlist",
                    "label": "WATCH_REVIEW",
                    "score": 85,
                    "reason": "价格在 MA200 上方，12M 动量 113.26%，6M 动量 123.93%，60 日回撤 -36.75%。",
                    "source_table": "watchlist",
                    "source_row": {"above_ma200": True, "momentum_12m": 1.1326, "max_drawdown_60d": -0.3675},
                },
                {
                    "module": "limit_up",
                    "label": "WATCH_REVIEW",
                    "score": 65,
                    "reason": "近期涨停复核：炸板 3，成交额 38.66 亿。",
                    "source_table": "limit_up_strategy_review",
                    "source_row": {
                        "data_confidence_score": 20,
                        "board_quality_score": 23,
                        "theme_position_score": 18,
                        "risk_penalty_score": 10,
                    },
                },
            ]
        },
    }


def test_thesis_tracker_outputs_assumption_evidence_counter_and_invalidation() -> None:
    tracker = build_thesis_tracker(_analysis())

    assert {item["id"] for item in tracker} >= {"topic_leadership", "price_confirmation", "risk_discipline"}
    topic = next(item for item in tracker if item["id"] == "topic_leadership")
    assert topic["status"] == "active_review"
    assert "题材代表股" in topic["thesis"]
    assert any("最高 4 连板" in item for item in topic["evidence"])
    assert any("炸板" in item for item in topic["counter_evidence"])
    assert any("代表股" in item for item in topic["invalidation_criteria"])


def test_catalyst_calendar_outputs_observed_events_without_predictions() -> None:
    calendar = build_catalyst_calendar(_analysis())

    assert calendar[0]["date"] == "2026-07-15"
    assert calendar[0]["category"] == "涨停事件"
    assert "分歧回封" in calendar[0]["title"]
    assert any(item["category"] == "题材梯队" for item in calendar)
    assert all(item["status"] == "observed" for item in calendar)


def test_chart_registry_declares_available_charts_and_data_gaps() -> None:
    registry = build_chart_registry(_analysis())

    assert {item["id"] for item in registry} >= {
        "price_review",
        "sector_ladder",
        "score_breakdown",
        "event_timeline",
    }
    price = next(item for item in registry if item["id"] == "price_review")
    assert price["status"] == "available"
    assert price["source_names"] == ["prices.parquet", "limit_up_pool"]
    score = next(item for item in registry if item["id"] == "score_breakdown")
    assert "data_confidence_score" in score["evidence_fields"]
