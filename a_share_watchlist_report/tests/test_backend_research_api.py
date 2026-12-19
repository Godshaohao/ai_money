import asyncio
import json
from pathlib import Path

from fastapi import FastAPI

from backend.app import create_app


def _call_json(app: FastAPI, method: str, path: str) -> tuple[int, dict]:
    messages: list[dict] = []
    sent = False

    async def receive() -> dict:
        nonlocal sent
        if sent:
            return {"type": "http.disconnect"}
        sent = True
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict) -> None:
        messages.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "path": path,
        "raw_path": path.encode("ascii"),
        "root_path": "",
        "scheme": "http",
        "query_string": b"",
        "headers": [],
        "client": ("testclient", 50000),
        "server": ("testserver", 80),
    }
    asyncio.run(app(scope, receive, send))
    start = next(message for message in messages if message["type"] == "http.response.start")
    body = b"".join(message.get("body", b"") for message in messages if message["type"] == "http.response.body")
    return int(start["status"]), json.loads(body.decode("utf-8"))


def test_research_api_returns_prebuilt_artifact(tmp_path: Path) -> None:
    research_dir = tmp_path / "output" / "research"
    research_dir.mkdir(parents=True)
    (research_dir / "603538.md").write_text("# 603538 美诺华 投研复核报告\n\n仅用于投研复核。\n", encoding="utf-8")
    (research_dir / "603538.context.json").write_text(
        json.dumps({"identity": {"symbol": "603538", "name": "美诺华", "industry": "化学制药"}}, ensure_ascii=False),
        encoding="utf-8",
    )
    (research_dir / "603538.quality.json").write_text(
        json.dumps({"ok": True, "errors": [], "warnings": []}, ensure_ascii=False),
        encoding="utf-8",
    )
    app = create_app(root=tmp_path, db_path=tmp_path / "data" / "workbench.sqlite")

    status_code, payload = _call_json(app, "GET", "/api/research/stocks/603538")

    assert status_code == 200
    assert payload["symbol"] == "603538"
    assert payload["exists"] is True
    assert "投研复核报告" in payload["markdown"]
    assert payload["context"]["identity"]["name"] == "美诺华"
    assert payload["quality"]["ok"] is True


def test_research_api_returns_empty_contract_when_artifact_missing(tmp_path: Path) -> None:
    app = create_app(root=tmp_path, db_path=tmp_path / "data" / "workbench.sqlite")

    status_code, payload = _call_json(app, "GET", "/api/research/stocks/603538")

    assert status_code == 200
    assert payload["symbol"] == "603538"
    assert payload["exists"] is False
    assert payload["markdown"] == ""
    assert payload["quality"]["ok"] is False
