# Architecture First Slice Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reduce maintenance cost by cutting core-analysis/backend coupling and splitting the largest React workbench file without changing product behavior.

**Architecture:** Keep the current Tauri + React + FastAPI + SQLite architecture. Move repository access to application/service boundaries, keep `src/` domain analysis independent from `backend/`, and split reusable React view blocks out of `App.tsx`.

**Tech Stack:** Python, pandas, FastAPI, SQLite, React, TypeScript, Vite, Vitest, Tauri.

## Global Constraints

- Do not add new product features, data sources, trading actions, broker connections, schedulers, or cloud services.
- Preserve current CLI, FastAPI, React browser, and Tauri desktop workflows.
- Work in the current workspace because the target desktop/application state is present as uncommitted local work.
- Verify with Python compile/tests, frontend tests/build, and Tauri build when host dependencies are present.

---

### Task 1: Architecture Boundary Tests

**Files:**
- Create: `tests/test_architecture_boundaries.py`

**Interfaces:**
- Consumes: current `src/stock_analysis.py`
- Produces: structural guard that prevents core analysis from importing `backend.*`

- [x] Add an AST-based test that fails while `src/stock_analysis.py` imports `backend.repositories`.
- [x] Run `pytest tests/test_architecture_boundaries.py -q` and confirm the boundary test fails.

### Task 2: Move SQLite Access Out Of Core Analysis

**Files:**
- Modify: `src/stock_analysis.py`
- Modify: `backend/services/analysis.py`
- Modify: `src/cli/analysis.py`
- Modify: `src/research/context.py`
- Modify: tests that call `build_stock_analysis`

**Interfaces:**
- `build_stock_analysis(symbol: str, output_dir: Path, strategy_detail: dict[str, Any] | None = None) -> dict[str, Any]`
- Backend/CLI/research callers fetch strategy detail from `StrategyRepository` and inject it.

- [x] Update tests to use injected strategy detail at the call boundary.
- [x] Remove `backend.*` import from `src/stock_analysis.py`.
- [x] Let backend and CLI services own repository access.
- [x] Run focused backend/domain tests.

### Task 3: Split Large React Workbench Blocks

**Files:**
- Create: `frontend/src/components/DesktopStatusPanel.tsx`
- Create: `frontend/src/components/SectorEchelonChart.tsx`
- Create: `frontend/src/components/StockPriceChart.tsx`
- Create: `frontend/src/utils/format.ts`
- Modify: `frontend/src/App.tsx`

**Interfaces:**
- Components retain the same props and DOM labels currently rendered by `App.tsx`.
- Formatting utilities retain the current output format.

- [x] Move the three largest independent view blocks out of `App.tsx`.
- [x] Move shared formatting helpers into `frontend/src/utils/format.ts`.
- [x] Run `npm run test -- --run` and `npm run build`.

### Final Verification

- [x] `PYTHONPYCACHEPREFIX=/tmp/ai_money_pycache .venv/bin/python -m compileall . -q`
- [x] `.venv/bin/python -m pytest tests/test_architecture_boundaries.py tests/test_stock_analysis.py tests/test_backend_analysis_api.py tests/test_research_context.py -q`
- [x] `npm run test -- --run`
- [x] `npm run build`
- [x] `. "$HOME/.cargo/env" && npm run tauri:build`
