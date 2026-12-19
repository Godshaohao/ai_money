# Data Freshness and Evidence Loop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make local price-cache freshness observable, preserve last-known-good history after partial live refreshes, and show the same freshness evidence in report status, analysis, and charts.

**Architecture:** Extend the existing data/reports/data_coverage_report.json artifact. Do not add a scheduler, service, database table, or data source. The cache loader records symbol-level fetch outcomes, the report runner writes a run-level summary, and FastAPI plus React consume that same artifact.

**Tech Stack:** Python, pandas, Parquet, FastAPI, React, TypeScript, Vite, Vitest, pytest.

> **Implementation note (2026-07-26):** All implementation and verification steps below are complete. Commit steps remain unchecked because this shared `main` worktree already contains unrelated uncommitted work; no files were staged or committed in order to preserve those changes.

## Global Constraints

- Keep AKShare/EastMoney through the existing adapter as the only market-data path.
- Keep refresh user-triggered; do not add a daemon, queue, scheduler, or background worker.
- Preserve last-known-good Parquet rows when one or more live symbol refreshes fail.
- Do not create BUY, SELL, target-price, broker, order, or automated-trading output.
- Price-derived MA, momentum, and drawdown values remain fail-closed when history is insufficient.
- data/prices.parquet and data/cache/daily_bars.parquet remain raw local sources of truth; SQLite remains report-table/run storage only.

---

## File Structure

| Path | Responsibility |
| --- | --- |
| src/schemas.py | Defines the ordered JSON keys for expanded coverage/freshness. |
| src/data/coverage_report.py | Builds deterministic per-symbol freshness records and aggregate counts. |
| src/data_loader_akshare.py | Records successful, empty, and failed live refresh attempts without changing current return types. |
| run_report.py | Passes refresh outcomes and event dates to the artifact writer; embeds summary in data-quality status. |
| src/data_quality.py | Serializes optional freshness summary next to the current quality status. |
| src/stock_chart.py | Attaches persisted per-symbol freshness to chart responses. |
| src/stock_analysis.py | Uses chart freshness to produce exact price-history notes. |
| backend/services/analysis.py and backend/routes/analysis.py | Invalidates memoization when coverage changes; preserves endpoint paths. |
| frontend/src/types.ts | Types run-level and per-symbol freshness records. |
| frontend/src/components/PriceFreshnessPanel.tsx | Shows a compact Chinese freshness explanation beside the price chart. |
| frontend/src/components/StockPriceChart.tsx, frontend/src/App.tsx, frontend/src/styles.css | Places the panel and improves chart empty states. |

## Task 1: Define and Test the Freshness Artifact

**Files:**
- Modify: src/schemas.py
- Modify: src/data/coverage_report.py
- Modify: tests/test_coverage_report.py

**Interfaces:**

    def build_data_coverage_report(
        universe: pd.DataFrame,
        daily_bars: pd.DataFrame,
        failed_symbols: list[str] | None = None,
        refresh_attempts: list[dict] | None = None,
        event_dates: dict[str, str] | None = None,
        min_history_days: int = 0,
    ) -> dict:

Retain the existing scalar keys and add ordered summary and symbols keys. Every symbols[symbol] object has symbol, latest_date, coverage_days, source, state, reason, and refresh_attempted_at. States are FRESH, STALE, PARTIAL, MISSING, and REFRESH_FAILED.

The summary object contains total_symbols, fresh_count, stale_count, partial_count, missing_count, refresh_failed_count, latest_date, and refreshed_at. Its counts are derived solely from the ordered per-symbol records.

- [x] **Step 1: Write failing coverage tests**

    def test_build_data_coverage_report_includes_per_symbol_freshness() -> None:
        report = build_data_coverage_report(
            _universe(),
            pd.DataFrame({
                "symbol": ["600519", "300750"],
                "date": ["2026-07-20", "2026-07-10"],
                "source": ["akshare", "akshare_tencent"],
            }),
            refresh_attempts=[{
                "symbol": "000001", "state": "REFRESH_FAILED",
                "reason": "ConnectionError: timeout",
                "attempted_at": "2026-07-21T09:30:00+08:00",
            }],
            event_dates={"300750": "2026-07-20"},
            min_history_days=2,
        )
        assert report["symbols"]["600519"]["state"] == "PARTIAL"
        assert report["symbols"]["300750"]["state"] == "STALE"
        assert report["symbols"]["000001"]["state"] == "REFRESH_FAILED"
        assert report["symbols"]["000001"]["reason"] == "ConnectionError: timeout"
        assert report["summary"]["refresh_failed_count"] == 1

- [x] **Step 2: Run the test to verify it fails**

Run: PYTHONPYCACHEPREFIX=/tmp/ai_money_pycache .venv/bin/python -m pytest tests/test_coverage_report.py -q

Expected: FAIL because refresh_attempts, event_dates, summary, and symbols do not exist.

- [x] **Step 3: Implement deterministic state generation**

    def _freshness_state(
        latest_date: pd.Timestamp | None,
        coverage_days: int,
        event_date: pd.Timestamp | None,
        min_history_days: int,
        failed_attempt: dict | None,
    ) -> tuple[str, str]:
        if failed_attempt is not None:
            return "REFRESH_FAILED", str(failed_attempt["reason"])
        if latest_date is None:
            return "MISSING", "no usable daily bars"
        if event_date is not None and latest_date < event_date:
            return "STALE", (
                f"latest price date {latest_date:%Y-%m-%d} "
                f"is older than event date {event_date:%Y-%m-%d}"
            )
        if coverage_days < min_history_days:
            return "PARTIAL", f"{coverage_days} daily bars; requires {min_history_days}"
        return "FRESH", "local price history is current for available evidence"

Normalize symbols with str.zfill(6), parse dates with errors="coerce", select source and updated_at from each symbol's latest valid bar, and preserve universe order. Keep all previous scalar keys so current consumers stay compatible.

- [x] **Step 4: Run coverage tests to verify they pass**

Run: PYTHONPYCACHEPREFIX=/tmp/ai_money_pycache .venv/bin/python -m pytest tests/test_coverage_report.py -q

Expected: PASS, including malformed-date and key-order regression cases.

- [ ] **Step 5: Commit the artifact contract**

    git add a_share_watchlist_report/src/schemas.py a_share_watchlist_report/src/data/coverage_report.py a_share_watchlist_report/tests/test_coverage_report.py
    git commit -m "feat: add symbol price freshness artifact"

## Task 2: Capture Refresh Outcomes Without Cache Loss

**Files:**
- Modify: src/data_loader_akshare.py
- Modify: tests/test_data_loader_akshare.py

**Interfaces:**

    def build_price_cache(
        universe: pd.DataFrame, config: dict, output_path: str | Path,
        daily_bar_output_path: str | Path | None = None,
        failed_symbols: list[str] | None = None,
        refresh_attempts: list[dict] | None = None,
    ) -> pd.DataFrame:

    def backfill_price_cache(
        targets: pd.DataFrame, config: dict, output_path: str | Path,
        daily_bar_output_path: str | Path, sleep_seconds: float = 0.2,
        refresh_attempts: list[dict] | None = None,
    ) -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:

Every attempt contains symbol, state, reason, attempted_at, and source. A successful non-empty response is REFRESHED; an empty response and exception are REFRESH_FAILED. Existing callers that only pass failed_symbols retain their exact return types.

On an existing cache, build_price_cache must start each symbol request at that symbol's latest cached date rather than config["start_date"]. Symbols without a cache entry still start at config["start_date"]. This makes the live path incremental by date range while retaining the existing user-triggered refresh model.

- [x] **Step 1: Write failing cache-refresh tests**

    def test_backfill_records_failure_and_retains_last_known_good_rows(tmp_path, monkeypatch) -> None:
        attempts: list[dict] = []
        _write_existing_price_cache(tmp_path, symbol="603538", date="2026-07-20")
        monkeypatch.setattr(data_loader_akshare, "fetch_stock_daily_bar", _raise_timeout)

        prices, _daily_bars, failed = data_loader_akshare.backfill_price_cache(
            _targets("603538", "2026-07-21"), {"start_date": "20250101"},
            tmp_path / "prices.parquet", tmp_path / "cache" / "daily_bars.parquet",
            sleep_seconds=0, refresh_attempts=attempts,
        )

        assert failed == ["603538"]
        assert prices["symbol"].astype(str).str.zfill(6).tolist() == ["603538"]
        assert attempts[0]["state"] == "REFRESH_FAILED"
        assert attempts[0]["reason"].startswith("TimeoutError:")

    def test_build_price_cache_uses_latest_cached_date_for_incremental_fetch(tmp_path, monkeypatch) -> None:
        _write_existing_price_cache(tmp_path, symbol="600519", date="2026-07-20")
        fake = _FakeAkshare()
        monkeypatch.setattr(data_loader_akshare, "ak", fake)
        monkeypatch.setattr(data_loader_akshare.time, "sleep", lambda _: None)

        data_loader_akshare.build_price_cache(
            _universe(["600519", "000001"]), {"start_date": "20240101"},
            tmp_path / "prices.parquet", tmp_path / "cache" / "daily_bars.parquet",
        )

        calls = {call["symbol"]: call for call in fake.stock_calls}
        assert calls["600519"]["start_date"] == "20260720"
        assert calls["000001"]["start_date"] == "20240101"

- [x] **Step 2: Run loader tests to verify they fail**

Run: PYTHONPYCACHEPREFIX=/tmp/ai_money_pycache .venv/bin/python -m pytest tests/test_data_loader_akshare.py -q

Expected: FAIL because refresh_attempts is not accepted.

- [x] **Step 3: Record successful, empty, and failed attempts at each fetch boundary**

    def _append_refresh_attempt(
        attempts: list[dict] | None, symbol: str, state: str, reason: str, source: str = ""
    ) -> None:
        if attempts is None:
            return
        attempts.append({
            "symbol": str(symbol).zfill(6), "state": state, "reason": reason,
            "attempted_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "source": source,
        })

Call it after every fetch resolves. Keep successful bars merged through _merge_daily_bars with existing_daily_bars; never write just the fetched subset. Empty and exception branches also keep current failed_symbols behavior.

Add _universe_rows_requiring_refresh(universe, prices, config_start_date). It must use _latest_price_dates(prices), copy each universe row, and set _refresh_start_date to the latest cached date formatted as YYYYMMDD or to config_start_date when a symbol is missing. build_price_cache iterates those rows and passes row.pop("_refresh_start_date") as the fetch start date.

- [x] **Step 4: Run loader regression tests to verify they pass**

Run: PYTHONPYCACHEPREFIX=/tmp/ai_money_pycache .venv/bin/python -m pytest tests/test_data_loader_akshare.py -q

Expected: PASS, including partial-refresh merge and one-symbol-failure tests.

- [ ] **Step 5: Commit cache outcome recording**

    git add a_share_watchlist_report/src/data_loader_akshare.py a_share_watchlist_report/tests/test_data_loader_akshare.py
    git commit -m "feat: record price refresh outcomes"

## Task 3: Persist Freshness with Every Report Run

**Files:**
- Modify: run_report.py
- Modify: src/data_quality.py
- Modify: tests/test_run_report.py
- Modify: tests/test_run_report_contract.py

**Interfaces:**

    def write_data_quality_status(
        result: DataQualityResult,
        output_path: str | Path,
        *,
        price_freshness: dict | None = None,
    ) -> None:

data_quality_status.json gains an optional price_freshness summary while preserving ok, errors, warnings, and excluded_count. _write_v1_data_artifacts returns the coverage report it wrote and accepts refresh_attempts plus event_dates.

The run_report compatibility wrapper becomes:

    def _build_price_cache(
        universe: pd.DataFrame, config: dict, output_path: Path,
        daily_bar_output_path: Path, failed_symbols: list[str],
        refresh_attempts: list[dict],
    ) -> pd.DataFrame:
        signature = inspect.signature(build_price_cache)
        kwargs = {"failed_symbols": failed_symbols}
        if "refresh_attempts" in signature.parameters:
            kwargs["refresh_attempts"] = refresh_attempts
        return build_price_cache(universe, config, output_path, daily_bar_output_path, **kwargs)

The event-date helper is:

    def _limit_up_event_dates(limit_up_pool: pd.DataFrame) -> dict[str, str]:
        if limit_up_pool.empty or not {"symbol", "trade_date"}.issubset(limit_up_pool.columns):
            return {}
        frame = limit_up_pool[["symbol", "trade_date"]].copy()
        frame["symbol"] = frame["symbol"].astype(str).str.zfill(6)
        frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="coerce")
        frame = frame.dropna(subset=["trade_date"])
        return {
            symbol: value.strftime("%Y-%m-%d")
            for symbol, value in frame.groupby("symbol")["trade_date"].max().items()
        }

- [x] **Step 1: Write a failing report-contract test**

    def test_live_refresh_persists_freshness_without_erasing_old_cache(tmp_path, monkeypatch) -> None:
        _seed_existing_cache(tmp_path, symbol="603538", date="2026-07-20")
        monkeypatch.setattr(run_report, "build_price_cache", _partial_refresh_with_failure)

        assert run_report.main(cache_only=False) == 0

        coverage = json.loads((tmp_path / "data/reports/data_coverage_report.json").read_text())
        status = json.loads((tmp_path / "output/data_quality_status.json").read_text())
        assert coverage["symbols"]["603538"]["state"] == "REFRESH_FAILED"
        assert coverage["symbols"]["603538"]["latest_date"] == "2026-07-20"
        assert status["price_freshness"]["refresh_failed_count"] == 1

- [x] **Step 2: Run report tests to verify they fail**

Run: PYTHONPYCACHEPREFIX=/tmp/ai_money_pycache .venv/bin/python -m pytest tests/test_run_report.py tests/test_run_report_contract.py -q

Expected: FAIL because report output does not persist price_freshness.

- [x] **Step 3: Wire outcomes through live, cache-only, and fail-closed paths**

    refresh_attempts: list[dict] = []
    prices = _build_price_cache(
        universe, config, DATA_DIR / "prices.parquet", _daily_bar_cache_path(),
        price_failed_symbols, refresh_attempts=refresh_attempts,
    )
    prices, daily_bars, failed_symbols = backfill_price_cache(
        _limit_up_price_targets(limit_up_pool), config, DATA_DIR / "prices.parquet",
        _daily_bar_cache_path(), refresh_attempts=refresh_attempts,
    )
    coverage = _write_v1_data_artifacts(
        universe, daily_bars, failed_symbols=all_failed_symbols,
        refresh_attempts=refresh_attempts,
        event_dates=_limit_up_event_dates(limit_up_pool),
        min_history_days=int(config["min_listing_days"]),
    )
    write_data_quality_status(
        data_quality, OUTPUT_DIR / "data_quality_status.json",
        price_freshness=coverage["summary"],
    )

For cache-only mode, write fresh/stale/partial/missing state from existing cache without a fake live failure. For no-cache failure, emit all MISSING records and preserve current empty-table plus DATA_ISSUE report contract.

Pass the no-cache coverage summary into _render_data_issue so its write_data_quality_status call emits the same price_freshness field as the normal path.

- [x] **Step 4: Run report and contract tests to verify they pass**

Run: PYTHONPYCACHEPREFIX=/tmp/ai_money_pycache .venv/bin/python -m pytest tests/test_run_report.py tests/test_run_report_contract.py -q

Expected: PASS. Existing PRICE_CACHE_STALE remains a run-level warning; per-symbol reason resides in the coverage artifact.

- [ ] **Step 5: Commit report persistence**

    git add a_share_watchlist_report/run_report.py a_share_watchlist_report/src/data_quality.py a_share_watchlist_report/tests/test_run_report.py a_share_watchlist_report/tests/test_run_report_contract.py
    git commit -m "feat: persist price freshness in report status"

## Task 4: Return Identical Freshness from Charts and Analysis

**Files:**
- Modify: src/stock_chart.py
- Modify: src/stock_analysis.py
- Modify: backend/routes/analysis.py
- Modify: backend/services/analysis.py
- Modify: tests/test_stock_analysis.py
- Modify: tests/test_backend_analysis_api.py

**Interfaces:**

    freshness = {
        "symbol": "603538", "latest_date": "2026-07-21", "coverage_days": 243,
        "source": "akshare_tencent", "state": "PARTIAL",
        "reason": "243 daily bars; requires 250", "refresh_attempted_at": "2026-07-21T09:30:00+08:00",
    }

build_stock_chart loads data/reports/data_coverage_report.json defensively and returns fallback MISSING freshness when missing or malformed. build_stock_analysis receives chart freshness and writes a specific note such as “价格历史部分覆盖：243 日；至少需要 250 日才能计算完整长期指标。”

- [x] **Step 1: Write failing chart and analysis API tests**

    def test_stock_chart_and_analysis_return_same_freshness(tmp_path: Path) -> None:
        _seed_analysis_fixture(tmp_path, tmp_path / "data/workbench.sqlite")
        _write_coverage(tmp_path, symbol="603538", state="PARTIAL", coverage_days=5)
        app = create_app(root=tmp_path, db_path=tmp_path / "data/workbench.sqlite")

        _, chart = _call_json(app, "GET", "/api/analysis/stocks/603538/chart")
        _, detail = _call_json(app, "GET", "/api/analysis/stocks/603538")

        assert chart["freshness"]["state"] == "PARTIAL"
        assert detail["analysis"]["data_availability"]["price_freshness"] == chart["freshness"]

- [x] **Step 2: Run focused analysis tests to verify they fail**

Run: PYTHONPYCACHEPREFIX=/tmp/ai_money_pycache .venv/bin/python -m pytest tests/test_stock_analysis.py tests/test_backend_analysis_api.py -q

Expected: FAIL because neither response contains freshness.

- [x] **Step 3: Add artifact reader, response fields, and cache invalidation**

    def _freshness_for_symbol(root: Path, symbol: str) -> dict[str, Any]:
        report = _read_json_object(root / "data" / "reports" / "data_coverage_report.json")
        record = report.get("symbols", {}).get(symbol)
        return record if isinstance(record, dict) else _missing_freshness(symbol)

Add the coverage-report file stamp to both current chart and stock-review cache keys. Pass the chart freshness into build_stock_analysis; do not independently infer a generic HISTORY_GAP from an empty price frame.

- [x] **Step 4: Run focused analysis tests to verify they pass**

Run: PYTHONPYCACHEPREFIX=/tmp/ai_money_pycache .venv/bin/python -m pytest tests/test_stock_analysis.py tests/test_backend_analysis_api.py -q

Expected: PASS, including the existing OHLC/candlestick behavior.

- [ ] **Step 5: Commit API evidence propagation**

    git add a_share_watchlist_report/src/stock_chart.py a_share_watchlist_report/src/stock_analysis.py a_share_watchlist_report/backend/routes/analysis.py a_share_watchlist_report/backend/services/analysis.py a_share_watchlist_report/tests/test_stock_analysis.py a_share_watchlist_report/tests/test_backend_analysis_api.py
    git commit -m "feat: expose price freshness in stock evidence"

## Task 5: Render Freshness Beside the Chart

**Files:**
- Create: frontend/src/components/PriceFreshnessPanel.tsx
- Modify: frontend/src/types.ts
- Modify: frontend/src/components/StockPriceChart.tsx
- Modify: frontend/src/App.tsx
- Modify: frontend/src/styles.css
- Modify: frontend/src/App.test.tsx

**Interfaces:**

    export type PriceFreshness = {
      symbol: string;
      latest_date: string;
      coverage_days: number;
      source: string;
      state: "FRESH" | "STALE" | "PARTIAL" | "MISSING" | "REFRESH_FAILED";
      reason: string;
      refresh_attempted_at: string;
    };

    export function PriceFreshnessPanel(
      { freshness }: { freshness: PriceFreshness }
    ): JSX.Element;

The component maps states to Chinese labels: 数据已更新, 数据已过期, 历史部分覆盖, 价格历史缺失, and 刷新失败，已保留旧缓存. It renders date, coverage, source, reason, and attempted-refresh time without presenting a trade recommendation.

- [x] **Step 1: Write the failing React test**

    test("shows explicit price freshness next to a partial chart", async () => {
      render(<App />);
      fireEvent.click(await screen.findByRole("button", { name: /美诺华/ }));

      expect(await screen.findByText("历史部分覆盖")).toBeInTheDocument();
      expect(screen.getByText("最新价格：2026-07-10")).toBeInTheDocument();
      expect(screen.getByText("覆盖：5 个交易日")).toBeInTheDocument();
    });

- [x] **Step 2: Run frontend test to verify it fails**

Run: npm run test -- --run src/App.test.tsx

Expected: FAIL because freshness panel and chart type do not exist.

- [x] **Step 3: Implement detail panel and evidence-led chart empty state**

    <section className="price-freshness" aria-label="价格数据新鲜度">
      <div><span>状态</span><strong>{stateLabel[freshness.state]}</strong></div>
      <div><span>最新价格</span><strong>{freshness.latest_date || "暂无"}</strong></div>
      <div><span>覆盖</span><strong>{freshness.coverage_days} 个交易日</strong></div>
      <p>{freshness.reason}</p>
    </section>

Render PriceFreshnessPanel immediately before StockPriceChart in the stock-review detail panel. Extend StockChart and StockDataAvailability to carry one shared PriceFreshness object. Preserve current Lightweight Charts rendering when points exist; include freshness.reason in the no-points empty-state copy.

- [x] **Step 4: Run frontend tests and production build**

Run: npm run test -- --run

Expected: PASS.

Run: npm run build

Expected: Vite build exits 0.

- [ ] **Step 5: Commit UI evidence panel**

    git add a_share_watchlist_report/frontend/src/components/PriceFreshnessPanel.tsx a_share_watchlist_report/frontend/src/types.ts a_share_watchlist_report/frontend/src/components/StockPriceChart.tsx a_share_watchlist_report/frontend/src/App.tsx a_share_watchlist_report/frontend/src/styles.css a_share_watchlist_report/frontend/src/App.test.tsx
    git commit -m "feat: show price freshness in stock review"

## Task 6: Full Regression and Local Smoke Check

**Files:**
- Modify only if a verification failure proves a contract mismatch in Tasks 1–5.

- [x] **Step 1: Run Python syntax validation**

Run: PYTHONPYCACHEPREFIX=/tmp/ai_money_pycache .venv/bin/python -m compileall . -q

Expected: exit code 0.

- [x] **Step 2: Run full Python suite**

Run: PYTHONPYCACHEPREFIX=/tmp/ai_money_pycache .venv/bin/python -m pytest -q

Expected: all tests PASS.

- [x] **Step 3: Run frontend verification**

Run: npm run test -- --run

Expected: PASS.

Run: npm run build

Expected: Vite build exits 0.

- [x] **Step 4: Regenerate report using local cache**

Run: A_SHARE_CACHE_ONLY=1 .venv/bin/python run_report.py

Expected: exit code 0 and regenerated output/report.html, output/data_quality_status.json, and data/reports/data_coverage_report.json.

- [x] **Step 5: Inspect generated freshness evidence**

Run: .venv/bin/python -c "import json; from pathlib import Path; p=Path('data/reports/data_coverage_report.json'); d=json.loads(p.read_text(encoding='utf-8')); print(d['summary']); print(next(iter(d['symbols'].values()), {}))"

Expected: aggregate counts and a per-symbol record with all seven freshness fields.

- [x] **Step 6: Confirm the verified working tree has no whitespace errors**

Run: git diff --check

Expected: no output. If a test required a correction, include that correction in the commit for the task that introduced its contract rather than creating an unrelated verification commit.
