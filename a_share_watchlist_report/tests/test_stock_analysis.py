from pathlib import Path

import pandas as pd

from src.stock_analysis import build_stock_analysis


def test_build_stock_analysis_includes_sector_echelon_and_review_checklist(tmp_path: Path) -> None:
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    pd.DataFrame(
        [
            {
                "symbol": "603538",
                "name": "美诺华",
                "trade_date": "2026-07-10",
                "close": 30.88,
                "change_pct": 10.01,
                "amount": 2_134_658_736,
                "turnover_rate": 21.23,
                "seal_amount": 55_938_471,
                "first_limit_time": "100758",
                "last_limit_time": "132658",
                "break_count": 9,
                "limit_up_stats": "1/1",
                "streak_count": 1,
                "industry": "化学制药",
                "source": "fixture",
            },
            {
                "symbol": "600276",
                "name": "恒瑞医药",
                "trade_date": "2026-07-10",
                "close": 60,
                "change_pct": 10,
                "amount": 800_000_000,
                "turnover_rate": 4,
                "seal_amount": 200_000_000,
                "first_limit_time": "092500",
                "last_limit_time": "092500",
                "break_count": 0,
                "limit_up_stats": "2/2",
                "streak_count": 2,
                "industry": "化学制药",
                "source": "fixture",
            },
            {
                "symbol": "603538",
                "name": "美诺华",
                "trade_date": "2026-07-09",
                "close": 39.39,
                "change_pct": 10.01,
                "amount": 1_500_000_000,
                "turnover_rate": 18.23,
                "seal_amount": 30_000_000,
                "first_limit_time": "103000",
                "last_limit_time": "143000",
                "break_count": 2,
                "limit_up_stats": "1/1",
                "streak_count": 1,
                "industry": "化学制药",
                "source": "fixture",
            },
        ]
    ).to_csv(output_dir / "limit_up_pool.csv", index=False)
    pd.DataFrame(
        [
            {
                "symbol": "603538",
                "name": "美诺华",
                "trade_date": "2026-07-10",
                "review_score": 69,
                "review_label": "WATCH_REVIEW",
                "red_flags": "HISTORY_GAP,BROKEN_BOARD_RISK",
                "reason": "近期涨停复核",
            }
        ]
    ).to_csv(output_dir / "limit_up_strategy_review.csv", index=False)
    pd.DataFrame(
        [{"symbol": "603538", "name": "美诺华", "industry": "近期涨停", "exclude_reason": "no price data"}]
    ).to_csv(output_dir / "excluded_stocks.csv", index=False)
    pd.DataFrame(columns=["symbol", "name", "trade_date", "net_buy_amount"]).to_csv(
        output_dir / "dragon_tiger.csv", index=False
    )
    strategy_detail = {
        "symbol": "603538",
        "exists": True,
        "candidates": [
            {
                "id": 1,
                "run_id": 1,
                "module": "limit_up",
                "symbol": "603538",
                "name": "美诺华",
                "score": 69,
                "label": "WATCH_REVIEW",
                "risk_flags": "HISTORY_GAP,BROKEN_BOARD_RISK",
                "reason": "近期涨停复核",
                "source_table": "limit_up_strategy_review",
                "source_row": {},
            }
        ],
        "evidence": [],
    }

    analysis = build_stock_analysis("603538", output_dir=output_dir, strategy_detail=strategy_detail)

    assert analysis["identity"]["symbol"] == "603538"
    assert analysis["identity"]["name"] == "美诺华"
    assert analysis["identity"]["industry"] == "化学制药"
    assert analysis["data_quality"]["flags"] == ["no price data", "HISTORY_GAP"]
    assert analysis["limit_up_events"][0]["break_count"] == 9
    assert analysis["sector_echelon"][0]["industry"] == "化学制药"
    assert analysis["sector_echelon"][0]["second_board_count"] == 1
    assert analysis["review_brief"]["review_state"] == "风险优先复核"
    assert "美诺华属于化学制药" in analysis["review_brief"]["headline"]
    assert "炸板 9 次" in analysis["review_brief"]["headline"]
    assert "首封 10:07:58" in analysis["review_brief"]["headline"]
    assert "封单 5593.85 万" in analysis["review_brief"]["headline"]
    assert any(item["label"] == "板块梯队" for item in analysis["review_brief"]["evidence_metrics"])
    assert any("数据质量" in item for item in analysis["review_brief"]["risk_notes"])
    assert any("较上一条涨停收盘变化 -21.60%" in item for item in analysis["review_brief"]["risk_notes"])
    assert any("炸板占比 50.0%" in item for item in analysis["review_brief"]["risk_notes"])
    assert any("回封" in item for item in analysis["review_brief"]["next_actions"])
    assert analysis["data_availability"]["limit_up_event_count"] == 2
    assert analysis["data_availability"]["price_history_available"] is False
    assert "无法计算 MA、动量、回撤" in analysis["data_availability"]["missing_notes"][0]
    assert analysis["data_availability"]["sector_event_count"] == 2
    assert analysis["event_timeline"][0]["event_profile"] == "分歧回封"
    assert analysis["event_timeline"][0]["first_limit_time"] == "10:07:58"
    assert analysis["event_timeline"][0]["seal_amount_text"] == "5593.85 万"
    assert analysis["event_timeline"][0]["amount_text"] == "21.35 亿"
    assert analysis["event_timeline"][0]["close_change_from_previous_event_pct"] < 0
    assert analysis["sector_position"]["industry"] == "化学制药"
    assert analysis["sector_position"]["broken_ratio_pct"] == 50.0
    assert analysis["sector_position"]["stock_is_leader"] is True
    assert analysis["stock_position_narrative"]["label"] == "题材代表股"
    assert analysis["stock_position_narrative"]["verdict"] == "代表股但分歧高，优先复核回封质量"
    assert any(
        item["label"] == "个股分歧" and item["value"] == "炸板 9 次"
        for item in analysis["stock_position_narrative"]["evidence_items"]
    )
    assert any("数据质量缺口" in item for item in analysis["stock_position_narrative"]["risk_notes"])
    assert analysis["strategy"]["candidates"][0]["label"] == "WATCH_REVIEW"
    assert any("炸板" in item for item in analysis["review_checklist"])
    assert analysis["safety"]["analysis_only"] is True


def test_build_stock_analysis_uses_chart_evidence_for_playbooks(tmp_path: Path) -> None:
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    pd.DataFrame(
        [
            {
                "symbol": "603538",
                "name": "美诺华",
                "trade_date": "2026-07-15",
                "close": 39.0,
                "change_pct": 10.01,
                "amount": 3_865_780_272,
                "turnover_rate": 30.43,
                "seal_amount": 106_814_370,
                "first_limit_time": "095838",
                "last_limit_time": "144353",
                "break_count": 3,
                "limit_up_stats": "4/2",
                "streak_count": 1,
                "industry": "化学制药",
            }
        ]
    ).to_csv(output_dir / "limit_up_pool.csv", index=False)
    pd.DataFrame(
        [
            {
                "symbol": "603538",
                "name": "美诺华",
                "trade_date": "2026-07-15",
                "review_score": 65,
                "review_label": "WATCH_REVIEW",
                "red_flags": "BROKEN_BOARD_RISK",
                "reason": "近期涨停复核",
            }
        ]
    ).to_csv(output_dir / "limit_up_strategy_review.csv", index=False)
    pd.DataFrame(columns=["symbol", "name", "industry", "exclude_reason"]).to_csv(
        output_dir / "excluded_stocks.csv", index=False
    )
    pd.DataFrame(columns=["symbol", "name", "trade_date", "net_buy_amount"]).to_csv(
        output_dir / "dragon_tiger.csv", index=False
    )
    chart = {
        "points": [
            {"date": "2026-07-09", "close": 28.07, "ma5": 28.87, "ma20": 26.66, "amount": 2_213_647_919},
            {"date": "2026-07-10", "close": 30.88, "ma5": 29.52, "ma20": 26.89, "amount": 2_208_954_480},
        ]
    }

    analysis = build_stock_analysis("603538", output_dir=output_dir, chart=chart)
    by_id = {item["id"]: item for item in analysis["playbook_results"]}

    assert by_id["follow_repair"]["label"] == "REPAIR_CONFIRMED"
    assert by_id["data_confidence"]["label"] == "DATA_OK"
    assert "图表点数：2" in by_id["data_confidence"]["evidence"]
