from pathlib import Path

import pandas as pd

from src.research.context import build_research_context


def test_build_research_context_from_local_artifacts(tmp_path: Path) -> None:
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
        [{"symbol": "603538", "name": "美诺华", "industry": "化学制药", "exclude_reason": "no price data"}]
    ).to_csv(output_dir / "excluded_stocks.csv", index=False)
    pd.DataFrame([{"symbol": "603538", "name": "美诺华", "reason": "人工观察"}]).to_csv(
        output_dir / "watchlist.csv", index=False
    )
    pd.DataFrame(columns=["symbol", "name", "trade_date", "net_buy_amount"]).to_csv(
        output_dir / "dragon_tiger.csv", index=False
    )

    context = build_research_context("603538", output_dir=output_dir, db_path=tmp_path / "missing.sqlite")

    assert context["symbol"] == "603538"
    assert context["identity"]["name"] == "美诺华"
    assert context["summary"]["review_state"] == "风险优先复核"
    assert context["summary"]["data_quality_ok"] is False
    assert context["source_log"]["ok"] is False
    assert {source["name"] for source in context["source_log"]["sources"]} >= {
        "limit_up_pool",
        "limit_up_strategy_review",
        "excluded_stocks",
        "watchlist",
    }
    assert any(error["name"] == "price_history" for error in context["source_log"]["errors"])
    assert context["analysis"]["event_timeline"][0]["break_count"] == 9
    assert context["research_sections"]["topic_ladder"]["industry"] == "化学制药"
    assert context["research_sections"]["risk_review"]["flags"] == ["no price data"]
    assert context["research_sections"]["thesis_tracker"]
    assert context["research_sections"]["catalyst_calendar"]
    assert context["research_sections"]["chart_registry"]
