from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_research_reference_docs_define_reuse_boundary() -> None:
    docs = [
        ROOT / "references" / "equity_research_template.md",
        ROOT / "references" / "data_source_policy.md",
        ROOT / "references" / "valuation_policy.md",
        ROOT / "references" / "cn_hk_market_policy.md",
    ]

    for path in docs:
        assert path.exists(), f"missing {path.name}"
        text = path.read_text(encoding="utf-8")
        assert "仅用于投研复核" in text
        assert "来源" in text


def test_research_reference_docs_do_not_emit_trading_instructions() -> None:
    text = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (ROOT / "references").glob("*.md")
        if path.name in {
            "equity_research_template.md",
            "data_source_policy.md",
            "valuation_policy.md",
            "cn_hk_market_policy.md",
        }
    )

    forbidden_phrases = ["自动交易", "目标价", "买入", "卖出"]
    for phrase in forbidden_phrases:
        assert phrase not in text
