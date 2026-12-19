# Architecture Second Slice Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Continue structural cleanup by moving SQLite implementation to a neutral storage layer and splitting remaining large React detail components.

**Architecture:** Keep FastAPI routes under `backend/`, but make SQLite schema/repositories live under `src/storage/` so CLI and domain-adjacent workflows do not depend on backend internals. Keep React page orchestration in `App.tsx`, with detail/report/chart views in focused components.

**Tech Stack:** Python, SQLite, FastAPI, React, TypeScript, Vite, Vitest, Tauri.

## Global Constraints

- Do not add product features, data sources, broker connections, schedulers, or trading outputs.
- Preserve existing import compatibility for backend tests and older code.
- Generated files remain output, not source of truth.
- Verify Python, frontend, and Tauri build paths after refactor.

---

### Task 1: Boundary Tests

**Files:**
- Modify: `tests/test_architecture_boundaries.py`
- Create: `frontend/src/App.structure.test.ts`

**Interfaces:**
- Python boundary: CLI modules must not import `backend.repositories`.
- Frontend boundary: `App.tsx` must not define `ResearchReportPanel` or `ScoreBreakdownChart`.

- [x] Add Python AST tests for CLI storage import boundaries.
- [x] Add frontend structure test for component split boundaries.
- [x] Run focused tests and observe the expected failures.

### Task 2: Neutral SQLite Storage Layer

**Files:**
- Create: `src/storage/schema.py`
- Create: `src/storage/sqlite_repo.py`
- Modify: `backend/db/schema.py`
- Modify: `backend/repositories/sqlite_repo.py`
- Modify: `src/cli/app.py`
- Modify: `src/cli/analysis.py`
- Modify: `src/cli/strategy.py`
- Modify: `src/cli/research.py`
- Modify: `src/storage/report_table_store.py`

**Interfaces:**
- `src.storage.schema.initialize_database(db_path: Path) -> None`
- `src.storage.sqlite_repo.ReportRunRepository`
- `src.storage.sqlite_repo.ReportTableRepository`
- `src.storage.sqlite_repo.StrategyRepository`
- `src.storage.sqlite_repo.CliAuditRepository`

- [x] Move implementation into `src/storage`.
- [x] Replace CLI/storage imports with `src.storage.*`.
- [x] Keep backend modules as compatibility re-export wrappers.
- [x] Run repository and CLI tests.

### Task 3: React Detail Component Split

**Files:**
- Create: `frontend/src/components/ResearchReportPanel.tsx`
- Create: `frontend/src/components/ScoreBreakdownChart.tsx`
- Modify: `frontend/src/App.tsx`

**Interfaces:**
- `ResearchReportPanel({ research }: { research: StockResearch | null })`
- `ScoreBreakdownChart({ row }: { row?: Record<string, string | number | boolean | null> })`

- [x] Move report panel and helper subcomponents out of `App.tsx`.
- [x] Move score chart out of `App.tsx`.
- [x] Run frontend structure test, Vitest, and build.

### Final Verification

- [x] `PYTHONPYCACHEPREFIX=/tmp/ai_money_pycache .venv/bin/python -m compileall . -q`
- [x] `.venv/bin/python -m pytest -q`
- [x] `npm run test -- --run`
- [x] `npm run build`
- [x] `. "$HOME/.cargo/env" && npm run tauri:build`
