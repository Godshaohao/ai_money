from src.research.quality_check import check_research_report


def test_research_quality_check_accepts_sourced_report_with_disclosed_gap() -> None:
    context = {
        "source_log": {
            "sources": [{"name": "limit_up_pool"}],
            "errors": [{"name": "price_history", "message": "价格历史缺失"}],
        }
    }
    markdown = "## 来源日志\n- limit_up_pool\n### 数据缺口\n- price_history：价格历史缺失\n"

    result = check_research_report(markdown, context)

    assert result["ok"] is True
    assert result["errors"] == []


def test_research_quality_check_blocks_forbidden_output_terms() -> None:
    result = check_research_report(
        "## 复核结论\nBUY now\n## 来源日志\n- limit_up_pool\n",
        {"source_log": {"sources": [{"name": "limit_up_pool"}], "errors": []}},
    )

    assert result["ok"] is False
    assert result["errors"][0]["code"] == "FORBIDDEN_OUTPUT"


def test_research_quality_check_requires_sources_and_gap_disclosure() -> None:
    context = {
        "source_log": {
            "sources": [],
            "errors": [{"name": "price_history", "message": "价格历史缺失"}],
        }
    }

    result = check_research_report("## 复核结论\n仅用于投研复核\n", context)

    assert result["ok"] is False
    assert {error["code"] for error in result["errors"]} == {
        "MISSING_SOURCE",
        "UNDISCLOSED_DATA_GAP",
    }
