import argparse
import json
from pathlib import Path
from typing import Any, Sequence

from src.cli.json_contract import build_cli_response, emit_cli_response
from src.research.context import build_research_context
from src.research.quality_check import check_research_report
from src.research.report_builder import render_research_markdown
from src.storage.schema import initialize_database
from src.storage.sqlite_repo import CliAuditRepository, StrategyRepository


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="个股投研复核报告 CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)
    build_parser = subparsers.add_parser("build", help="生成单股投研复核报告")
    build_parser.add_argument("symbol")
    build_parser.add_argument("--output-dir", default="output")
    build_parser.add_argument("--db", default="data/workbench.sqlite")
    build_parser.add_argument("--artifact-dir", default="")
    build_parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)

    if args.command == "build":
        return _build(args)
    return 1


def _build(args: argparse.Namespace) -> int:
    output_dir = Path(args.output_dir)
    db_path = Path(args.db)
    artifact_dir = Path(args.artifact_dir) if args.artifact_dir else output_dir / "research"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    initialize_database(db_path)

    context = build_research_context(
        args.symbol,
        output_dir=output_dir,
        db_path=db_path,
        strategy_detail=StrategyRepository(db_path).inspect_symbol(args.symbol),
    )
    markdown = render_research_markdown(context)
    quality = check_research_report(markdown, context)
    symbol = context["symbol"]
    markdown_path = artifact_dir / f"{symbol}.md"
    context_path = artifact_dir / f"{symbol}.context.json"
    quality_path = artifact_dir / f"{symbol}.quality.json"
    markdown_path.write_text(markdown, encoding="utf-8")
    context_path.write_text(json.dumps(context, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    quality_path.write_text(json.dumps(quality, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")

    response = build_cli_response(
        command="research.build",
        ok=bool(quality["ok"]),
        data={
            "message": f"{symbol} 投研复核报告已生成",
            "symbol": symbol,
            "identity": context["identity"],
            "summary": context["summary"],
            "quality": quality,
            "artifacts": _artifact_payload(markdown_path, context_path, quality_path),
        },
        warnings=[item["message"] for item in quality.get("warnings", [])],
        errors=[item["message"] for item in quality.get("errors", [])],
    )
    CliAuditRepository(db_path).record_call(
        tool_name="research.build",
        status="SUCCESS" if response["ok"] else "FAILED",
        started_at="",
        finished_at="",
        args={"symbol": args.symbol, "output_dir": str(output_dir)},
        result=response,
    )
    emit_cli_response(response, as_json=args.as_json)
    return 0 if response["ok"] else 2


def _artifact_payload(*paths: Path) -> dict[str, str]:
    names = ["markdown", "context", "quality"]
    return {name: str(path) for name, path in zip(names, paths, strict=True)}


if __name__ == "__main__":
    raise SystemExit(main())
