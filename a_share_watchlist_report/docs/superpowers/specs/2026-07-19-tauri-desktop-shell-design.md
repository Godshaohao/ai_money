# Tauri Desktop Shell Design

Date: 2026-07-19

## Goal

Build a lightweight local desktop shell for `a_share_watchlist_report` using Tauri, while preserving the existing FastAPI backend, SQLite database, React/Vite frontend, CLI commands, static report outputs, and browser-based development workflow.

The desktop application must make the project feel like a real local research workbench: open one window, see the current dashboard, refresh local data, inspect health/status, and keep all generated files on the user's machine.

## Current System

The project already has:

- Python FastAPI backend in `backend/app.py`.
- Local SQLite database at `data/workbench.sqlite`.
- React/Vite frontend in `frontend/src`.
- CLI entry points under `src/cli`.
- Static and machine-readable outputs under `output/`.
- Research artifacts under `output/research/`.

The Tauri work must wrap this system instead of replacing it.

## Architecture Decision

Use Tauri as a desktop shell around the existing React frontend.

```text
Tauri Desktop Window
  -> React/Vite frontend
  -> local API base URL
  -> Python FastAPI backend
  -> SQLite + output artifacts + CLI/report pipeline
```

The first desktop version will use a development-friendly backend launcher script and health checks. Production sidecar packaging is prepared structurally but not required for the first local smoke check.

## Desktop V1 Scope

Desktop V1 must provide:

- Tauri project scaffold under `frontend/src-tauri`.
- `npm run tauri:dev` to open the desktop window.
- `npm run tauri:build` to compile the desktop shell when system dependencies are available.
- React frontend compatibility with both browser mode and Tauri mode.
- A desktop status panel that displays:
  - whether the app is running inside Tauri;
  - current API base URL;
  - backend health state;
  - output directory and database path when the backend exposes them;
  - a concise error if the backend is unavailable.
- A local backend launcher script that starts FastAPI on `127.0.0.1:8000` for desktop development.
- Documentation for the desktop smoke flow.

Desktop V1 must not require cloud services, login, broker APIs, auto trading, or an external scheduler.

## Explicit Non-Goals

- No trading orders.
- No `BUY`, `SELL`, target price, broker action, or automated order output.
- No cloud deployment.
- No multi-user authentication.
- No background daemon or scheduled auto-refresh.
- No production installer requirement in V1.
- No replacement of the current browser workbench.

## API Contract

The frontend already calls the backend through `frontend/src/api.ts`. Tauri mode must continue using the same HTTP API. The frontend should resolve the API base URL in this priority:

1. `VITE_API_BASE_URL` when present.
2. Tauri default: `http://127.0.0.1:8000`.
3. Browser dev fallback: relative `/api` paths through the Vite proxy.

The backend should expose a desktop-readable endpoint:

```text
GET /api/app/status
```

The response must include:

```json
{
  "ok": true,
  "mode": "local",
  "root": "...",
  "output_dir": "...",
  "db_path": "...",
  "health": "ok"
}
```

## Tauri Configuration

Use Tauri v2 conventions:

- `frontend/src-tauri/tauri.conf.json`
- `frontend/src-tauri/Cargo.toml`
- `frontend/src-tauri/src/lib.rs`
- `frontend/src-tauri/src/main.rs`
- `frontend/src-tauri/capabilities/default.json`

The Tauri config must:

- use `../dist` as `frontendDist`;
- use `http://127.0.0.1:5173` as `devUrl`;
- keep app permissions narrow;
- allow shell sidecar permissions only when a real sidecar binary is added.

## Development Launcher

V1 will include a Python launcher:

```text
scripts/desktop_backend.py
```

It starts the existing FastAPI app with uvicorn on `127.0.0.1:8000`. It should be usable directly:

```bash
python scripts/desktop_backend.py
```

The launcher is not a trading daemon. It exits when stopped and does not schedule refreshes.

## UI Design Direction

The desktop status UI should match the existing workbench visual language:

- compact operational panel;
- Chinese labels;
- muted local-terminal palette already used in `frontend/src/styles.css`;
- no marketing hero page;
- no decorative background effects.

The status panel should sit near the existing data-contract/workbench area and answer one practical question: "Is my local desktop stack connected and ready?"

## Error Handling

If FastAPI is not running:

- the desktop panel shows "后端未连接";
- the app keeps rendering available static/frontend UI;
- existing API load errors stay visible;
- the user gets the exact command to start the backend manually.

If Tauri APIs are unavailable in browser mode:

- the panel shows "浏览器模式";
- no exception is thrown.

## Testing

Python tests:

- backend status endpoint returns paths and health state;
- desktop backend launcher exposes an importable `build_app()` or `main()` boundary without starting during import.

Frontend tests:

- browser mode renders the desktop status panel as "浏览器模式";
- Tauri-like mode can render API base URL and backend state using mocked fetch.

Build checks:

- `python -m compileall .`
- `pytest`
- `npm run test -- --run`
- `npm run build`
- `npm run tauri:info` when the Tauri CLI is installed.

The Tauri build itself may require host system packages; V1 acceptance can pass with source scaffold and `tauri info` if packaging dependencies are absent.

## Documentation

Update `README.md` with:

- desktop development prerequisites;
- `python scripts/desktop_backend.py`;
- `cd frontend && npm run tauri:dev`;
- fallback browser mode commands;
- safety boundary: analysis-only, no trading automation.

## Acceptance Criteria

- Existing backend/frontend/browser flows continue to work.
- `GET /api/app/status` returns a valid JSON payload.
- The React app displays a desktop/local stack status panel.
- `npm run tauri:dev` is configured.
- Tauri source files exist and are minimal.
- Tests and builds pass for the existing Python and frontend code.
- No forbidden trading or cloud functionality is added.
