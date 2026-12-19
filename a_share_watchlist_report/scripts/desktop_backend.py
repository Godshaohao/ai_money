from pathlib import Path
import os
import sys

import uvicorn


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app import create_app


def build_app():
    return create_app(root=ROOT)


def main() -> int:
    if os.environ.get("AI_MONEY_DESKTOP_BACKEND_IMPORT_CHECK") == "1":
        return 0
    uvicorn.run(
        "scripts.desktop_backend:build_app",
        factory=True,
        host="127.0.0.1",
        port=8000,
        log_level="info",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
