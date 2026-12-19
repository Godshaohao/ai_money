from src.research.report_builder import render_research_markdown


def test_render_research_markdown_contains_evidence_and_sources() -> None:
    context = {
        "symbol": "603538",
        "identity": {"symbol": "603538", "name": "美诺华", "industry": "化学制药"},
        "summary": {
            "review_state": "风险优先复核",
            "headline": "美诺华存在价格历史缺口，需要先复核数据。",
            "data_quality_ok": False,
            "source_count": 2,
        },
        "source_log": {
            "ok": False,
            "sources": [
                {
                    "name": "limit_up_pool",
                    "source_type": "csv",
                    "path": "output/limit_up_pool.csv",
                    "as_of": "2026-07-10",
                    "fields": ["symbol", "name", "trade_date"],
                    "row_count": 2,
                    "is_cached": False,
                    "notes": [],
                }
            ],
            "errors": [{"name": "price_history", "message": "价格历史缺失"}],
        },
        "analysis": {
            "review_brief": {
                "evidence_metrics": [
                    {"label": "最新板位", "value": "1 连板", "note": "2026-07-10"},
                    {"label": "炸板情况", "value": "炸板 9 次", "note": "回封稳定性是主要复核点"},
                ],
                "risk_notes": ["数据质量待复核：no price data。"],
                "next_actions": ["核对价格历史。"],
            },
            "event_timeline": [
                {
                    "trade_date": "2026-07-10",
                    "event_profile": "分歧回封",
                    "streak_count": 1,
                    "break_count": 9,
                    "amount_text": "21.35 亿",
                    "seal_amount_text": "5593.85 万",
                }
            ],
            "sector_position": {
                "industry": "化学制药",
                "position_summary": "化学制药 当日涨停 2 只，炸板 1 只，最高 2 连板。",
                "leader_names": ["恒瑞医药", "美诺华"],
                "stock_is_leader": True,
            },
            "strategy": {
                "candidates": [
                    {
                        "module": "limit_up",
                        "label": "WATCH_REVIEW",
                        "score": 69,
                        "reason": "近期涨停复核",
                    }
                ]
            },
        },
        "research_sections": {
            "thesis_tracker": [
                {
                    "title": "题材带队假设",
                    "status": "active_review",
                    "thesis": "美诺华是题材代表股，但需要复核炸板分歧。",
                    "evidence": ["板块涨停 2 只"],
                    "counter_evidence": ["炸板 9 次"],
                    "invalidation_criteria": ["后续不再进入代表股列表"],
                }
            ],
            "catalyst_calendar": [
                {
                    "date": "2026-07-10",
                    "category": "涨停事件",
                    "title": "分歧回封",
                    "review_focus": "复核回封质量",
                    "source": "limit_up_pool",
                }
            ],
            "chart_registry": [
                {
                    "title": "价格复盘图",
                    "status": "available",
                    "chart_type": "line",
                    "source_names": ["prices.parquet"],
                    "purpose": "复核趋势证据",
                    "gap_reason": "",
                }
            ],
        },
    }

    markdown = render_research_markdown(context)

    assert "# 603538 美诺华 投研复核报告" in markdown
    assert "仅用于投研复核" in markdown
    assert "## 来源日志" in markdown
    assert "limit_up_pool" in markdown
    assert "价格历史缺失" in markdown
    assert "化学制药 当日涨停 2 只" in markdown
    assert "- 最新板位：1 连板（2026-07-10）\n- 炸板情况：炸板 9 次" in markdown
    assert "## 研究假设追踪" in markdown
    assert "美诺华是题材代表股" in markdown
    assert "状态：复核中" in markdown
    assert "## 催化日历" in markdown
    assert "2026-07-10：涨停事件" in markdown
    assert "## 图表注册表" in markdown
    assert "价格复盘图：可用" in markdown
    assert "WATCH_REVIEW" in markdown
