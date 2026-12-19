import os
import subprocess
import sys
from pathlib import Path

from fastapi import FastAPI

from scripts.desktop_backend import build_app


def test_desktop_backend_build_app_is_import_safe() -> None:
    app = build_app()

    assert isinstance(app, FastAPI)
    assert app.state.output_dir.name == "output"


def test_desktop_backend_script_bootstrap_imports_project_root() -> None:
    root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["AI_MONEY_DESKTOP_BACKEND_IMPORT_CHECK"] = "1"

    result = subprocess.run(
        [sys.executable, "scripts/desktop_backend.py"],
        cwd=root,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 0
