# Theme Ladder Workbench Loop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Upgrade the local A-share research app from table-first output into a theme-ladder review workbench with evidence-first stock detail and chart-ready data contracts.

**Architecture:** Keep the current FastAPI + React + local CSV/parquet/SQLite architecture. Do not add a second market data source in Loop 1; expose better derived evidence from existing `output/*.csv` and `data/prices.parquet`, then render a tighter review path in the frontend.

**Tech Stack:** Python, pandas, FastAPI, pytest, React, TypeScript, Vite, Vitest, local parquet/CSV/SQLite.

## Global Constraints

- No BUY / SELL / target price / auto-trading output.
- No broker API.
- No AI/LLM-generated investment advice in the UI.
- Do not introduce a second data source in Loop 1.
- Do not fake OHLC candlesticks while `data/prices.parquet` only contains `date/symbol/close/amount`.
- Every loop must have backend or frontend tests before production code changes.
- UI copy should be Chinese except established professional terms such as MA, API, CLI, JSON.

---

## Requirement Grill Result

Target user: personal A-share short-term review user.

Review scenario: after market close or intraday review, decide whether a theme has a ladder, whether a stock is core/follower/laggard, and whether a retreat or chase has evidence.

Main judgement: theme strength and stock position, not a trading instruction.

Next action: manually review, keep watching, or discard from review focus.

Current data: `limit_up_pool.csv`, `limit_up_strategy_review.csv`, `strategy_candidates.csv`, `dragon_tiger.csv`, `prices.parquet`, SQLite snapshots.

Minimum output: one review path, one theme ladder panel, one stock detail evidence panel, one chart panel with honest data-quality language.

Risk if not done now: the app remains technically functional but feels like a CSV browser instead of a research workstation.

Classification: CLEAR_FOR_PONYTAIL

## Architecture Grill Result

Proposed architecture: professional multi-loop workbench with frontend charting and data contracts.

Decision: SHRINK

Main judgement affected: theme ladder strength and stock evidence quality.

Evidence of necessity: user repeatedly reports rough UI, missing chart evidence, unclear strategy labels, and high latency.

Complexity introduced: more frontend components and one richer backend chart contract.

Simpler substitute: keep local API and snapshots; avoid live data fetch during UI interactions.

Forbidden architecture: new database engine, broker connection, auto-refresh daemon, second data source, ML platform.

Allowed current architecture: FastAPI reads local CSV/parquet/SQLite snapshots; React renders review workflow.

---

## Loop Roadmap

### Loop 1: Review Path And Honest Chart Upgrade

**Files:**
- Create: `docs/superpowers/plans/2026-07-17-theme-ladder-workbench-loop.md`
- Modify: `frontend/src/App.test.tsx`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/styles.css`
- Modify: `frontend/src/types.ts`
- Modify: `backend/services/charts.py`
- Modify: `tests/test_backend_analysis_api.py`

**Interfaces:**
- Consumes: `StockAnalysis`, `SectorWorkbench`, `StockChart`.
- Produces: `StockChart.quality`, `StockChart.summary`, and a frontend “复盘路径” panel.

- [ ] **Step 1: Write failing frontend test**

Add assertions to `frontend/src/App.test.tsx` after opening stock detail:

```typescript
expect(screen.getByText("复盘路径")).toBeInTheDocument();
expect(screen.getByText("市场情绪 → 题材梯队 → 核心股 → 个股证据")).toBeInTheDocument();
expect(screen.getByText("价格复盘图")).toBeInTheDocument();
expect(screen.getByText("当前价格数据：收盘价 + 成交额")).toBeInTheDocument();
expect(screen.getByText("真实 K 线待 OHLC 数据补齐后启用")).toBeInTheDocument();
expect(screen.getByText("题材梯队诊断")).toBeInTheDocument();
```

- [ ] **Step 2: Run frontend test to verify it fails**

Run: `npm run test -- --run`

Expected: FAIL because the new review path and chart data-quality copy are missing.

- [ ] **Step 3: Write failing backend test**

Add chart API assertions to `tests/test_backend_analysis_api.py`:

```python
assert chart["quality"]["price_shape"] == "close_amount"
assert chart["quality"]["can_render_candlestick"] is False
assert chart["summary"]["latest_close"] == 19.0
assert "真实 K 线待 OHLC 数据补齐后启用" in chart["quality"]["notes"]
```

- [ ] **Step 4: Run backend test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_backend_analysis_api.py::test_analysis_api_returns_sector_workbench_and_stock_review -q`

Expected: FAIL because `quality` and `summary` are missing.

- [ ] **Step 5: Implement backend chart contract**

Update `backend/services/charts.py` so `build_stock_chart()` returns:

```python
"summary": {
    "point_count": len(points),
    "latest_date": points[-1]["date"] if points else "",
    "latest_close": points[-1]["close"] if points else None,
    "latest_amount": points[-1]["amount"] if points else None,
},
"quality": {
    "price_shape": "ohlc_amount" if all OHLC columns exist else "close_amount",
    "can_render_candlestick": True only when open/high/low/close are available,
    "notes": ["当前价格数据：收盘价 + 成交额", "真实 K 线待 OHLC 数据补齐后启用"] for close-only data,
}
```

- [ ] **Step 6: Implement frontend review path and chart copy**

Update `frontend/src/App.tsx`:

```tsx
<section className="review-path" aria-label="复盘路径">
  <h3>复盘路径</h3>
  <strong>市场情绪 → 题材梯队 → 核心股 → 个股证据</strong>
  <p>先看题材是否有高度和宽度，再看个股是否是代表股，最后用价格和事件证据复核。</p>
</section>
```

Rename chart title to `价格复盘图` and render `chart.quality.notes`.

- [ ] **Step 7: Add frontend styles**

Update `frontend/src/styles.css` with `.review-path`, `.chart-quality`, and tighter chart panel spacing.

- [ ] **Step 8: Run Loop 1 verification**

Run:

```bash
.venv/bin/python -m pytest tests/test_backend_analysis_api.py::test_analysis_api_returns_sector_workbench_and_stock_review -q
npm run test -- --run
npm run build
```

Expected: all commands exit 0.

### Loop 2: OHLC Data Contract

Goal: preserve `open/high/low/close/amount/volume` from normalized daily bars into `data/prices.parquet`, then allow candlestick rendering only when OHLC is present.

Tests:
- `tests/test_data_normalizer.py` checks OHLC survives.
- `tests/test_backend_analysis_api.py` checks `can_render_candlestick=True` when fixture has OHLC.

Exit standard: chart API returns OHLC points without breaking close-only historical files.

### Loop 3: Lightweight Charts Integration

Goal: replace custom SVG with `lightweight-charts` only after Loop 2 data contract is green.

Tests:
- `frontend/src/App.test.tsx` checks chart container, legend, event markers, and OHLC warning absence for OHLC data.

Exit standard: build passes and chart works with no trading output.

### Loop 4: Theme Ladder Diagnostic Engine

Goal: convert sector cards into explicit diagnostics: height, breadth, break ratio, leader count, ladder gap.

Tests:
- `tests/test_sector_echelon.py` checks diagnostic labels.
- `frontend/src/App.test.tsx` checks “高度/宽度/断层/炸板” labels.

Exit standard: theme card tells why a sector is strong or weak.

### Loop 5: Stock Position Narrative

Goal: replace opaque labels with core/follower/repair/laggard narrative generated from existing sector and event data.

Tests:
- `tests/test_strategy_library.py` checks each narrative label and evidence list.

Exit standard: no standalone score appears without data evidence.

### Loop 6: Event Timeline

Goal: render price events, limit-up events, broken-board events, and dragon-tiger events as one chronological stock timeline.

Tests:
- `tests/test_stock_analysis.py` checks timeline ordering and event types.
- `frontend/src/App.test.tsx` checks timeline rendering.

Exit standard: stock detail explains what happened by date.

### Loop 7: Strategy CLI JSON Upgrade

Goal: expose the same theme/stock evidence through CLI JSON for local agents.

Tests:
- `tests/test_analysis_cli.py` checks JSON schema and forbidden output absence.

Exit standard: CLI can answer “why review this stock” with evidence only.

### Loop 8: Performance Split

Goal: separate slow report generation from fast read-only UI queries.

Tests:
- backend API tests assert no report runner is called during stock/chart/sectors endpoints.

Exit standard: frontend detail interaction reads snapshots only.

### Loop 9: Visual Polish Pass

Goal: make the UI read like a quiet trading review terminal, not a generic dashboard.

Tests:
- `npm run build`.
- Manual screenshot review at desktop and mobile widths.

Exit standard: no overlapping text, no oversized hero, no generic marketing layout.

### Loop 10: Documentation And Operating Runbook

Goal: document local run, cache refresh, data quality failure modes, and “not investment advice / no trading actions” boundaries.

Tests:
- README commands execute.

Exit standard: a new local user can run report, API, frontend, and CLI.

---

## Self-Review

Spec coverage: the plan addresses rough UI, missing chart honesty, strategy explanation, loop execution, and local verification.

Placeholder scan: no task uses TBD, TODO, or unspecified implementation language.

Type consistency: Loop 1 defines `StockChart.quality` and `StockChart.summary`, then uses the same names in backend, frontend, and tests.
