from typing import Any

from src.cli.json_contract import FORBIDDEN_OUTPUTS


def check_research_report(markdown: str, context: dict[str, Any]) -> dict[str, Any]:
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    source_log = context.get("source_log", {})

    sources = source_log.get("sources", [])
    if not sources:
        errors.append({"code": "MISSING_SOURCE", "message": "报告缺少来源日志。"})

    for term in FORBIDDEN_OUTPUTS:
        if term.lower() in markdown.lower():
            errors.append({"code": "FORBIDDEN_OUTPUT", "message": f"报告包含越界输出：{term}"})
            break

    source_errors = source_log.get("errors", [])
    if source_errors and not _mentions_any_gap(markdown, source_errors):
        errors.append({"code": "UNDISCLOSED_DATA_GAP", "message": "报告存在数据缺口但未披露。"})

    if "仅用于投研复核" not in markdown:
        warnings.append({"code": "MISSING_RESEARCH_BOUNDARY", "message": "报告未声明投研复核边界。"})

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
    }


def _mentions_any_gap(markdown: str, source_errors: list[dict[str, Any]]) -> bool:
    if "数据缺口" in markdown:
        return True
    for error in source_errors:
        message = str(error.get("message", ""))
        name = str(error.get("name", ""))
        if message and message in markdown:
            return True
        if name and name in markdown:
            return True
    return False
