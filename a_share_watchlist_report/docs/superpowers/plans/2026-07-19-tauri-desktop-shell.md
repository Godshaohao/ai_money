# Tauri Desktop Shell Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a lightweight Tauri desktop shell that opens the existing A-share research workbench and connects to the local Python FastAPI backend.

**Architecture:** Keep the existing FastAPI + SQLite + React/Vite architecture. Add a minimal Tauri v2 shell under `frontend/src-tauri`, a desktop backend launcher under `scripts/desktop_backend.py`, and a React desktop status panel that works in both browser and Tauri modes.

**Tech Stack:** Python, FastAPI, uvicorn, SQLite, React, Vite, TypeScript, Tauri v2, Rust, Vitest, pytest.

## Global Constraints

- Keep all data local under `data/` and `output/`.
- Preserve existing browser workflow: `python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000` and `cd frontend && npm run dev`.
- Add desktop workflow: `python scripts/desktop_backend.py` and `cd frontend && npm run tauri:dev`.
- Do not add cloud services, account login, broker APIs, auto trading, scheduled daemon, `BUY`, `SELL`, target price, or order output.
- Tauri V1 may scaffold production packaging but does not require a complete installer.
- Use Chinese UI labels except professional terms such as API, SQLite, Tauri, FastAPI.

---

## File Structure

- Create `backend/routes/app_status.py`: FastAPI route for desktop-readable local app status.
- Modify `backend/app.py`: include the app status router.
- Create `scripts/desktop_backend.py`: import-safe uvicorn launcher for desktop development.
- Modify `frontend/src/api.ts`: add API base URL resolution and `fetchAppStatus()`.
- Modify `frontend/src/types.ts`: add `AppStatus` type.
- Modify `frontend/src/App.tsx`: fetch app status and render `DesktopStatusPanel`.
- Modify `frontend/src/App.test.tsx`: assert browser mode desktop panel and API status render.
- Modify `frontend/src/styles.css`: compact desktop status panel styling.
- Modify `frontend/package.json`: add Tauri scripts and dependencies.
- Create `frontend/src-tauri/Cargo.toml`: minimal Tauri crate.
- Create `frontend/src-tauri/tauri.conf.json`: Tauri app config using Vite dev URL and `../dist`.
- Create `frontend/src-tauri/src/main.rs` and `frontend/src-tauri/src/lib.rs`: Tauri entry points.
- Create `frontend/src-tauri/capabilities/default.json`: narrow default permissions.
- Update `README.md`: desktop development commands and safety boundary.

---

### Task 1: Backend Desktop Status API

**Files:**
- Create: `backend/routes/app_status.py`
- Modify: `backend/app.py`
- Create: `tests/test_backend_app_status.py`
- Create: `scripts/desktop_backend.py`
- Create: `tests/test_desktop_backend_launcher.py`

**Interfaces:**
- Produces: `GET /api/app/status -> dict[str, str | bool]`
- Produces: `scripts.desktop_backend.build_app() -> FastAPI`
- Consumes: `backend.app.create_app`

- [ ] **Step 1: Write the failing backend status test**

```python
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app import create_app


def test_app_status_endpoint_exposes_local_paths(tmp_path: Path) -> None:
    app = create_app(root=tmp_path, db_path=tmp_path / "data" / "workbench.sqlite")
    client = TestClient(app)

    response = client.get("/api/app/status")

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["mode"] == "local"
    assert payload["health"] == "ok"
    assert payload["root"] == str(tmp_path)
    assert payload["output_dir"] == str(tmp_path / "output")
    assert payload["db_path"] == str(tmp_path / "data" / "workbench.sqlite")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_backend_app_status.py -q`

Expected: fail because `/api/app/status` does not exist.

- [ ] **Step 3: Implement `backend/routes/app_status.py`**

```python
from fastapi import APIRouter, Request


router = APIRouter(prefix="/api/app")


@router.get("/status")
async def app_status(request: Request) -> dict[str, str | bool]:
    root = request.app.state.root
    output_dir = request.app.state.output_dir
    db_path = request.app.state.db_path
    return {
        "ok": True,
        "mode": "local",
        "health": "ok",
        "root": str(root),
        "output_dir": str(output_dir),
        "db_path": str(db_path),
    }
```

- [ ] **Step 4: Include the router in `backend/app.py`**

Add:

```python
from backend.routes.app_status import router as app_status_router
```

Then include it in `create_app()`:

```python
app.include_router(app_status_router)
```

- [ ] **Step 5: Write the failing desktop launcher test**

```python
from fastapi import FastAPI

from scripts.desktop_backend import build_app


def test_desktop_backend_build_app_is_import_safe() -> None:
    app = build_app()

    assert isinstance(app, FastAPI)
    assert app.state.output_dir.name == "output"
```

- [ ] **Step 6: Implement `scripts/desktop_backend.py`**

```python
from pathlib import Path

import uvicorn

from backend.app import create_app


ROOT = Path(__file__).resolve().parents[1]


def build_app():
    return create_app(root=ROOT)


def main() -> int:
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
```

- [ ] **Step 7: Run backend tests**

Run:

```bash
.venv/bin/python -m pytest tests/test_backend_app_status.py tests/test_desktop_backend_launcher.py -q
```

Expected: pass.

---

### Task 2: Frontend Desktop Status Panel

**Files:**
- Modify: `frontend/src/types.ts`
- Modify: `frontend/src/api.ts`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/App.test.tsx`
- Modify: `frontend/src/styles.css`

**Interfaces:**
- Consumes: `GET /api/app/status`
- Produces: `fetchAppStatus(): Promise<AppStatus>`
- Produces: `DesktopStatusPanel({ status, error })`

- [ ] **Step 1: Add failing frontend assertions**

In `frontend/src/App.test.tsx`, add mocked response for `/api/app/status`:

```typescript
const appStatus = {
  ok: true,
  mode: "local",
  health: "ok",
  root: "/tmp/a_share_watchlist_report",
  output_dir: "/tmp/a_share_watchlist_report/output",
  db_path: "/tmp/a_share_watchlist_report/data/workbench.sqlite"
};
```

Then assert:

```typescript
expect(screen.getByText("桌面运行状态")).toBeInTheDocument();
expect(screen.getByText("浏览器模式")).toBeInTheDocument();
expect(screen.getByText("/tmp/a_share_watchlist_report/output")).toBeInTheDocument();
expect(screen.getByText("/tmp/a_share_watchlist_report/data/workbench.sqlite")).toBeInTheDocument();
```

- [ ] **Step 2: Run Vitest to verify it fails**

Run: `cd frontend && npm run test -- --run`

Expected: fail because the desktop status panel does not exist.

- [ ] **Step 3: Add `AppStatus` type**

In `frontend/src/types.ts`:

```typescript
export type AppStatus = {
  ok: boolean;
  mode: string;
  health: string;
  root: string;
  output_dir: string;
  db_path: string;
};
```

- [ ] **Step 4: Add API base URL resolver and status fetcher**

In `frontend/src/api.ts`, expose:

```typescript
export function apiBaseUrl(): string {
  return import.meta.env.VITE_API_BASE_URL || "";
}

export function apiPath(path: string): string {
  const base = apiBaseUrl();
  return base ? `${base}${path}` : path;
}

export async function fetchAppStatus(): Promise<AppStatus> {
  return request<AppStatus>("/api/app/status");
}
```

If `request()` currently concatenates paths directly, update it to call `apiPath(path)`.

- [ ] **Step 5: Render the desktop status panel**

In `frontend/src/App.tsx`, add state:

```typescript
const [appStatus, setAppStatus] = useState<AppStatus | null>(null);
const [appStatusError, setAppStatusError] = useState("");
```

Fetch it inside `loadWorkbench()` or a separate `useEffect()`:

```typescript
fetchAppStatus()
  .then(setAppStatus)
  .catch((exc) => setAppStatusError(exc instanceof Error ? exc.message : "后端未连接"));
```

Render:

```tsx
<DesktopStatusPanel status={appStatus} error={appStatusError} />
```

Implement:

```tsx
function DesktopStatusPanel({ status, error }: { status: AppStatus | null; error: string }) {
  const isTauri = typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
  return (
    <section className="desktop-status-panel" aria-label="桌面运行状态">
      <div className="desktop-status-panel__head">
        <h3>桌面运行状态</h3>
        <span>{isTauri ? "Tauri 桌面模式" : "浏览器模式"}</span>
      </div>
      <div className="desktop-status-grid">
        <div><span>后端状态</span><strong>{error ? "后端未连接" : status?.health ?? "检测中"}</strong></div>
        <div><span>API</span><strong>{apiBaseUrl() || "Vite proxy"}</strong></div>
        <div><span>输出目录</span><strong>{status?.output_dir ?? "-"}</strong></div>
        <div><span>SQLite</span><strong>{status?.db_path ?? "-"}</strong></div>
      </div>
      {error ? <p>{error}；可运行 python scripts/desktop_backend.py 启动后端。</p> : null}
    </section>
  );
}
```

- [ ] **Step 6: Add compact styling**

In `frontend/src/styles.css`, add `.desktop-status-panel`, `.desktop-status-panel__head`, and `.desktop-status-grid` using the existing border radius, color palette, and compact card language.

- [ ] **Step 7: Run frontend tests**

Run: `cd frontend && npm run test -- --run`

Expected: pass.

---

### Task 3: Tauri V2 Shell Scaffold

**Files:**
- Modify: `frontend/package.json`
- Create: `frontend/src-tauri/Cargo.toml`
- Create: `frontend/src-tauri/tauri.conf.json`
- Create: `frontend/src-tauri/src/main.rs`
- Create: `frontend/src-tauri/src/lib.rs`
- Create: `frontend/src-tauri/capabilities/default.json`

**Interfaces:**
- Produces: `npm run tauri:dev`
- Produces: `npm run tauri:build`
- Consumes: `frontend/dist` from `npm run build`

- [ ] **Step 1: Add Tauri package scripts and dev dependency**

In `frontend/package.json`:

```json
{
  "scripts": {
    "tauri": "tauri",
    "tauri:dev": "tauri dev",
    "tauri:build": "tauri build",
    "tauri:info": "tauri info"
  },
  "devDependencies": {
    "@tauri-apps/cli": "^2.0.0"
  }
}
```

Keep the existing `dev`, `build`, and `test` scripts.

- [ ] **Step 2: Create minimal Cargo project**

`frontend/src-tauri/Cargo.toml`:

```toml
[package]
name = "ai-money-desktop"
version = "0.1.0"
description = "Local A-share research workbench desktop shell"
authors = ["ai_money"]
edition = "2021"

[lib]
name = "ai_money_desktop_lib"
crate-type = ["staticlib", "cdylib", "rlib"]

[build-dependencies]
tauri-build = { version = "2", features = [] }

[dependencies]
tauri = { version = "2", features = [] }
tauri-plugin-opener = "2"
```

- [ ] **Step 3: Create Tauri config**

`frontend/src-tauri/tauri.conf.json`:

```json
{
  "$schema": "https://schema.tauri.app/config/2",
  "productName": "AI Money Workbench",
  "version": "0.1.0",
  "identifier": "local.ai-money.workbench",
  "build": {
    "beforeDevCommand": "npm run dev",
    "devUrl": "http://127.0.0.1:5173",
    "beforeBuildCommand": "npm run build",
    "frontendDist": "../dist"
  },
  "app": {
    "windows": [
      {
        "title": "AI Money Workbench",
        "width": 1440,
        "height": 960,
        "minWidth": 1100,
        "minHeight": 720
      }
    ],
    "security": {
      "csp": null
    }
  },
  "bundle": {
    "active": true,
    "targets": "all",
    "icon": []
  }
}
```

- [ ] **Step 4: Create Rust entry points**

`frontend/src-tauri/src/main.rs`:

```rust
fn main() {
    ai_money_desktop_lib::run()
}
```

`frontend/src-tauri/src/lib.rs`:

```rust
#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .run(tauri::generate_context!())
        .expect("error while running AI Money Workbench");
}
```

- [ ] **Step 5: Create narrow default capabilities**

`frontend/src-tauri/capabilities/default.json`:

```json
{
  "$schema": "../gen/schemas/desktop-schema.json",
  "identifier": "default",
  "description": "Default local desktop permissions",
  "windows": ["main"],
  "permissions": ["core:default", "opener:default"]
}
```

- [ ] **Step 6: Validate frontend build and Tauri metadata**

Run:

```bash
cd frontend
npm install
npm run build
npm run tauri:info
```

Expected: frontend build passes; `tauri:info` prints environment information if Rust/Tauri prerequisites are available.

---

### Task 4: Documentation and End-to-End Verification

**Files:**
- Modify: `README.md`

**Interfaces:**
- Produces: documented desktop smoke flow.

- [ ] **Step 1: Update README desktop section**

Add:

```markdown
## Local Desktop App

Desktop V1 uses Tauri as a lightweight shell around the existing React workbench and FastAPI backend.

Terminal 1:

```bash
python scripts/desktop_backend.py
```

Terminal 2:

```bash
cd frontend
npm install
npm run tauri:dev
```

The same browser workflow remains supported:

```bash
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
cd frontend
npm run dev
```

The desktop app is local-only. It does not connect to brokers, produce trade orders, or run automated trading.
```

- [ ] **Step 2: Run Python verification**

Run:

```bash
PYTHONPYCACHEPREFIX=/tmp/ai_money_pycache .venv/bin/python -m compileall . -q
.venv/bin/python -m pytest -q
```

Expected: compileall exits 0; pytest passes.

- [ ] **Step 3: Run frontend verification**

Run:

```bash
cd frontend
npm run test -- --run
npm run build
```

Expected: Vitest and Vite production build pass.

- [ ] **Step 4: Run backend status smoke**

Run:

```bash
python scripts/desktop_backend.py
curl http://127.0.0.1:8000/api/app/status
```

Expected: JSON includes `"ok": true`, `"health": "ok"`, `output_dir`, and `db_path`.

- [ ] **Step 5: Run Tauri metadata check**

Run:

```bash
cd frontend
npm run tauri:info
```

Expected: prints Tauri environment info, or reports missing host system dependencies clearly.

---

## Self-Review

Spec coverage:

- Tauri source scaffold: Task 3.
- Local backend launcher: Task 1.
- App status API: Task 1.
- React desktop status panel: Task 2.
- README smoke flow: Task 4.
- Existing browser workflow preservation: Global constraints and Task 4.
- No trading/cloud expansion: Global constraints and README update.

Placeholder scan:

- No `TBD`, `TODO`, or "implement later" placeholders.
- Every new file has concrete content.
- Every task has verification commands.

Type consistency:

- `AppStatus` fields match `/api/app/status`.
- `fetchAppStatus()` consumes the same endpoint.
- `DesktopStatusPanel` consumes `AppStatus | null` plus an error string.
