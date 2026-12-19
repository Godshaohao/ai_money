import json
from pathlib import Path
from typing import Any

import pandas as pd
from pandas.errors import EmptyDataError, ParserError


REQUIRED_ARTIFACTS = {
    "report_html": "report.html",
    "watchlist_csv": "watchlist.csv",
    "excluded_stocks_csv": "excluded_stocks.csv",
    "holding_risk_csv": "holding_risk.csv",
    "portfolio_review_csv": "portfolio_review.csv",
    "market_regime_csv": "market_regime.csv",
    "dragon_tiger_csv": "dragon_tiger.csv",
    "limit_up_pool_csv": "limit_up_pool.csv",
    "limit_up_strategy_review_csv": "limit_up_strategy_review.csv",
    "operations_check_csv": "operations_check.csv",
    "run_manifest_json": "run_manifest.json",
    "artifact_catalog_csv": "artifact_catalog.csv",
    "run_metrics_json": "run_metrics.json",
    "data_quality_status_json": "data_quality_status.json",
}

CSV_ROW_COUNT_KEYS = {
    "watchlist": "watchlist.csv",
    "excluded_stocks": "excluded_stocks.csv",
    "holding_risk": "holding_risk.csv",
    "portfolio_review": "portfolio_review.csv",
    "market_regime": "market_regime.csv",
    "dragon_tiger": "dragon_tiger.csv",
    "limit_up_pool": "limit_up_pool.csv",
    "limit_up_strategy_review": "limit_up_strategy_review.csv",
    "operations_check": "operations_check.csv",
    "artifact_catalog": "artifact_catalog.csv",
}


def build_report_summary(output_dir: Path) -> dict[str, Any]:
    output_dir = Path(output_dir)
    missing_files = [
        filename
        for filename in REQUIRED_ARTIFACTS.values()
        if not (output_dir / filename).exists()
    ]
    row_counts, read_errors = _count_csv_rows(output_dir)
    data_quality = _read_data_quality(output_dir / "data_quality_status.json")
    run_metrics = _read_json_object(output_dir / "run_metrics.json", "run_metrics.json")
    if read_errors:
        data_quality = dict(data_quality)
        data_quality["ok"] = False
        data_quality.setdefault("errors", [])
        data_quality["errors"].extend(read_errors)

    return {
        "exists": not missing_files and not read_errors,
        "missing_files": missing_files,
        "data_quality": data_quality,
        "run_metrics": run_metrics,
        "row_counts": row_counts,
        "artifacts": {
            name: str(output_dir / filename)
            for name, filename in REQUIRED_ARTIFACTS.items()
        },
    }


def _read_data_quality(path: Path) -> dict[str, Any]:
    return _read_json_object(path, path.name, default={"ok": False, "errors": [f"Missing {path.name}"]})


def _read_json_object(path: Path, label: str, default: dict[str, Any] | None = None) -> dict[str, Any]:
    if not path.exists():
        return default or {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"ok": False, "errors": [f"Malformed {label}: {exc.msg}"]}

    if not isinstance(data, dict):
        return {"ok": False, "errors": [f"Malformed {label}: expected object"]}

    return data


def _count_csv_rows(output_dir: Path) -> tuple[dict[str, int], list[str]]:
    row_counts: dict[str, int] = {}
    errors: list[str] = []
    for key, filename in CSV_ROW_COUNT_KEYS.items():
        path = output_dir / filename
        if path.exists():
            try:
                row_counts[key] = len(pd.read_csv(path))
            except (EmptyDataError, ParserError, UnicodeDecodeError, OSError) as exc:
                errors.append(f"Malformed {filename}: {exc}")
    return row_counts, errors
