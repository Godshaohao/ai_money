import json
from pathlib import Path

import pandas as pd

from backend.repositories.sqlite_repo import CliAuditRepository
from src.cli.research import main


def test_research_cli_builds_markdown_context_and_quality_artifacts(tmp_path: Path, capsys) -> None:
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    db_path = tmp_path / "workbench.sqlite"
    pd.DataFrame(
        [
            {
                "symbol": "603538",
                "name": "美诺华",
                "trade_date": "2026-07-10",
                "amount": 2_134_658_736,
                "break_count": 9,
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
                "trade_date": "2026-07-10",
                "review_score": 69,
                "review_label": "WATCH_REVIEW",
                "red_flags": "HISTORY_GAP",
                "reason": "近期涨停复核",
            }
        ]
    ).to_csv(output_dir / "limit_up_strategy_review.csv", index=False)
    pd.DataFrame(
        [{"symbol": "603538", "name": "美诺华", "industry": "化学制药", "exclude_reason": "no price data"}]
    ).to_csv(output_dir / "excluded_stocks.csv", index=False)

    assert main(["build", "603538", "--output-dir", str(output_dir), "--db", str(db_path), "--json"]) == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["command"] == "research.build"
    assert payload["data"]["symbol"] == "603538"
    assert payload["data"]["quality"]["ok"] is True
    markdown_path = Path(payload["data"]["artifacts"]["markdown"])
    context_path = Path(payload["data"]["artifacts"]["context"])
    quality_path = Path(payload["data"]["artifacts"]["quality"])
    assert markdown_path.exists()
    assert context_path.exists()
    assert quality_path.exists()
    assert "603538 美诺华 投研复核报告" in markdown_path.read_text(encoding="utf-8")
    assert "价格历史缺失" in markdown_path.read_text(encoding="utf-8")
    assert json.loads(context_path.read_text(encoding="utf-8"))["identity"]["name"] == "美诺华"
    assert json.loads(quality_path.read_text(encoding="utf-8"))["ok"] is True
    assert CliAuditRepository(db_path).list_calls(limit=1)[0]["tool_name"] == "research.build"
