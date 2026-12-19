import json
from pathlib import Path
from typing import Any


def load_stock_research(output_dir: Path, symbol: str) -> dict[str, Any]:
    normalized_symbol = str(symbol).zfill(6)
    research_dir = Path(output_dir) / "research"
    markdown_path = research_dir / f"{normalized_symbol}.md"
    context_path = research_dir / f"{normalized_symbol}.context.json"
    quality_path = research_dir / f"{normalized_symbol}.quality.json"
    exists = markdown_path.exists() and context_path.exists() and quality_path.exists()
    if not exists:
        return {
            "symbol": normalized_symbol,
            "exists": False,
            "markdown": "",
            "context": {},
            "quality": {
                "ok": False,
                "errors": [{"code": "MISSING_RESEARCH_ARTIFACT", "message": "投研报告 artifact 尚未生成。"}],
                "warnings": [],
            },
            "artifacts": _artifact_paths(markdown_path, context_path, quality_path),
            "updated_at": "",
        }

    return {
        "symbol": normalized_symbol,
        "exists": True,
        "markdown": markdown_path.read_text(encoding="utf-8"),
        "context": _read_json(context_path),
        "quality": _read_json(quality_path),
        "artifacts": _artifact_paths(markdown_path, context_path, quality_path),
        "updated_at": str(int(max(path.stat().st_mtime for path in [markdown_path, context_path, quality_path]))),
    }


def _artifact_paths(markdown_path: Path, context_path: Path, quality_path: Path) -> dict[str, str]:
    return {
        "markdown": str(markdown_path),
        "context": str(context_path),
        "quality": str(quality_path),
    }


def _read_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
