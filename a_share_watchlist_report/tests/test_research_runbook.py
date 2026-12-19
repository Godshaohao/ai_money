from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_research_runbook_documents_local_smoke_flow() -> None:
    path = ROOT / "docs" / "research_runbook.md"

    assert path.exists()
    text = path.read_text(encoding="utf-8")
    assert "python -m src.cli.research build 603538 --json" in text
    assert "GET /api/research/stocks/603538" in text
    assert "npm run test -- --run" in text
    assert "npm run build" in text
    assert "仅用于投研复核" in text
    assert "目标价" not in text
    assert "自动交易" not in text
