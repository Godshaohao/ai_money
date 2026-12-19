from pathlib import Path

from backend.app import create_app
from tests.test_backend_api import _call_json


def test_app_status_endpoint_exposes_local_paths(tmp_path: Path) -> None:
    db_path = tmp_path / "data" / "workbench.sqlite"
    app = create_app(root=tmp_path, db_path=db_path)

    status_code, payload = _call_json(app, "GET", "/api/app/status")

    assert status_code == 200
    assert payload["ok"] is True
    assert payload["mode"] == "local"
    assert payload["health"] == "ok"
    assert payload["root"] == str(tmp_path)
    assert payload["output_dir"] == str(tmp_path / "output")
    assert payload["db_path"] == str(db_path)
