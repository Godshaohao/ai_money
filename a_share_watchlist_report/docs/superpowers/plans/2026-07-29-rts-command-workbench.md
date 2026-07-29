# RTS Command Workbench Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebuild the local research workbench as a market command center with an evidence-first stock dossier, while preserving all market-data and strategy semantics.

**Architecture:** The FastAPI, SQLite, artifact, strategy, and freshness layers remain unchanged. React gets focused presentation components, a deterministic signal-queue helper based only on current candidate evidence, and one accessible review drawer. `App.tsx` remains the fetch/state orchestrator during this UI slice.

**Tech Stack:** React, TypeScript, Vite, Vitest, Testing Library, CSS custom properties, Lucide React.

## Global Constraints

- Do not copy GPL game code, assets, typography, sound, screenshots, icons, or layout.
- Do not add a data source, database table, scheduler, broker, AI decision, prediction, backtest, or score.
- Do not add BUY, SELL, target-price, order, or automated-trading output.
- Do not change FastAPI endpoints, SQLite schema, candidate ordering, strategy labels, or score semantics.
- Queue categories derive only from current `risk_flags`, `label`, and `module`.
- Keep Chinese copy except technical identifiers such as `AKShare`, `PARTIAL`, and `MA20`.
- Critical states use text, icon, and color; all new motion honors `prefers-reduced-motion`.

---

## File Structure

| Path | Responsibility |
| --- | --- |
| `frontend/src/workbench.ts` | Command modules and shared signal-queue types. |
| `frontend/src/utils/signalQueue.ts` | Deterministic grouping of existing candidates. |
| `frontend/src/utils/signalQueue.test.ts` | Signal queue unit tests. |
| `frontend/src/components/CommandRail.tsx` | Compact module navigation with existing row counts. |
| `frontend/src/components/CommandHeader.tsx` | Market status and existing refresh controls. |
| `frontend/src/components/MarketSituation.tsx` | Data-chain and run evidence. |
| `frontend/src/components/SectorTheater.tsx` | Real-data sector hierarchy bands. |
| `frontend/src/components/SignalQueue.tsx` | Persistent review queue. |
| `frontend/src/components/ReviewDossier.tsx` | One accessible stock-evidence drawer. |
| `frontend/src/App.tsx` | Data fetching, selection, and component composition. |
| `frontend/src/styles.css` | Original command-center tokens and responsive behavior. |
| `frontend/src/App.test.tsx` | User-flow integration coverage. |

## Task 1: Define Command Modules and Signal Queue

**Files:**
- Create: `frontend/src/workbench.ts`
- Create: `frontend/src/utils/signalQueue.ts`
- Create: `frontend/src/utils/signalQueue.test.ts`

**Interfaces:**

```ts
import type { StrategyCandidate } from "./types";

export type CommandModule = { key: string; label: string };
export type SignalGroupKey = "data_gap" | "risk_review" | "watch_review";
export type SignalGroup = { key: SignalGroupKey; label: string; rows: StrategyCandidate[] };
export const commandModules: CommandModule[] = [
  { key: "market_regime", label: "市场态势" },
  { key: "watchlist", label: "观察复核" },
  { key: "excluded_stocks", label: "数据缺口" },
  { key: "holding_risk", label: "风险复核" },
  { key: "portfolio_review", label: "组合复核" },
  { key: "dragon_tiger", label: "龙虎榜" },
  { key: "limit_up_strategy_review", label: "涨停复盘" },
  { key: "operations_check", label: "运行审计" },
  { key: "artifact_catalog", label: "产物目录" }
];
export function buildSignalGroups(rows: StrategyCandidate[]): SignalGroup[];
```

- [ ] **Step 1: Write the failing queue test**

```ts
test("groups current evidence without changing candidate order", () => {
  const groups = buildSignalGroups([dataGap, riskReview, watchReview]);
  expect(groups.map((group) => group.key)).toEqual(["data_gap", "risk_review", "watch_review"]);
  expect(groups[0].rows.map((row) => row.symbol)).toEqual(["603538"]);
  expect(groups[1].rows.map((row) => row.symbol)).toEqual(["300750"]);
  expect(groups[2].rows.map((row) => row.symbol)).toEqual(["600519"]);
});
```

Use full `StrategyCandidate` fixtures whose `risk_flags` are `HISTORY_GAP`, `BELOW_MA200`, and an empty string.

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd frontend && npm run test -- --run src/utils/signalQueue.test.ts`

Expected: FAIL because `buildSignalGroups` does not exist.

- [ ] **Step 3: Implement grouping without new ranking**

```ts
const dataGapFlags = ["HISTORY_GAP", "DATA_ISSUE", "NO_PRICE_DATA"];

export function buildSignalGroups(rows: StrategyCandidate[]): SignalGroup[] {
  const groups: SignalGroup[] = [
    { key: "data_gap", label: "数据缺口", rows: [] },
    { key: "risk_review", label: "风险复核", rows: [] },
    { key: "watch_review", label: "观察复核", rows: [] }
  ];
  for (const row of rows) {
    const flags = row.risk_flags.toUpperCase();
    const group = dataGapFlags.some((flag) => flags.includes(flag))
      ? groups[0]
      : row.module === "holding_risk" || row.label.includes("RISK") ? groups[1] : groups[2];
    group.rows.push(row);
  }
  return groups.filter((group) => group.rows.length > 0);
}
```

- [ ] **Step 4: Run the focused test to verify it passes**

Run: `cd frontend && npm run test -- --run src/utils/signalQueue.test.ts`

Expected: PASS.

- [ ] **Step 5: Commit the queue contract**

Run: `git add frontend/src/workbench.ts frontend/src/utils/signalQueue.ts frontend/src/utils/signalQueue.test.ts && git commit -m "feat: add command signal queue contract"`

## Task 2: Build the Command Shell

**Files:**
- Create: `frontend/src/components/CommandRail.tsx`
- Create: `frontend/src/components/CommandHeader.tsx`
- Create: `frontend/src/components/MarketSituation.tsx`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/App.test.tsx`
- Modify: `frontend/src/styles.css`

**Interfaces:**

```tsx
export function CommandRail(props: { activeKey: string; modules: CommandModule[]; rowCounts: Record<string, number>; onSelect: (key: string) => void }): JSX.Element;
export function CommandHeader(props: { summary: ReportSummary | null; busy: boolean; latestRun: ReportRun | undefined; onRefresh: (mode: "cache" | "live") => void }): JSX.Element;
export function MarketSituation(props: { summary: ReportSummary | null; latestRun: ReportRun | undefined; appStatus: AppStatus | null; appStatusError: string }): JSX.Element;
```

- [ ] **Step 1: Add failing command-shell assertions**

```ts
expect(screen.getByLabelText("指挥模块")).toBeInTheDocument();
expect(screen.getByText("市场态势")).toBeInTheDocument();
expect(screen.getByLabelText("市场指挥带")).toBeInTheDocument();
expect(screen.getByText("数据链路状态")).toBeInTheDocument();
```

- [ ] **Step 2: Run the integration test to verify it fails**

Run: `cd frontend && npm run test -- --run src/App.test.tsx`

Expected: FAIL because these landmarks do not exist.

- [ ] **Step 3: Extract shell components and retire the old rail/context cards**

```tsx
<main className="command-workbench">
  <CommandRail activeKey={activeTable} modules={commandModules} rowCounts={rowCounts} onSelect={setActiveTable} />
  <section className="command-workbench__main">
    <CommandHeader summary={summary} busy={busy} latestRun={latestRun} onRefresh={handleRefresh} />
    <MarketSituation summary={summary} latestRun={latestRun} appStatus={appStatus} appStatusError={appStatusError} />
  </section>
</main>
```

Define `--surface-0`, `--surface-1`, `--surface-2`, `--ink-strong`, `--signal-cyan`, `--signal-green`, `--signal-amber`, and `--signal-coral` at `:root`. Newly added rules use these variables rather than raw colors. Existing refresh actions retain icon, label, `aria-label`, `title`, and busy state.

- [ ] **Step 4: Run test and production build**

Run: `cd frontend && npm run test -- --run src/App.test.tsx && npm run build`

Expected: PASS and Vite exits 0.

- [ ] **Step 5: Commit the shell**

Run: `git add frontend/src/components/CommandRail.tsx frontend/src/components/CommandHeader.tsx frontend/src/components/MarketSituation.tsx frontend/src/App.tsx frontend/src/App.test.tsx frontend/src/styles.css && git commit -m "feat: add market command shell"`

## Task 3: Add the Sector Theater and Signal Queue

**Files:**
- Create: `frontend/src/components/SectorTheater.tsx`
- Create: `frontend/src/components/SignalQueue.tsx`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/App.test.tsx`
- Modify: `frontend/src/styles.css`

**Interfaces:**

```tsx
export function SectorTheater(props: { workbench: SectorWorkbench | null; onSelectSymbol: (symbol: string) => void }): JSX.Element;
export function SignalQueue(props: { groups: SignalGroup[]; selectedSymbol: string | null; onSelectSymbol: (symbol: string) => void }): JSX.Element;
```

- [ ] **Step 1: Add failing selection assertions**

```ts
expect(screen.getByLabelText("题材战区")).toBeInTheDocument();
expect(screen.getByText("化学制药")).toBeInTheDocument();
expect(screen.getByLabelText("待复核信号")).toBeInTheDocument();
expect(screen.getByText("数据缺口")).toBeInTheDocument();
fireEvent.click(screen.getByRole("button", { name: /美诺华.*603538/ }));
await waitFor(() => expect(screen.getByLabelText("个股复盘档案")).toBeInTheDocument());
```

- [ ] **Step 2: Run the integration test to verify it fails**

Run: `cd frontend && npm run test -- --run src/App.test.tsx`

Expected: FAIL because the theater, queue, and dossier do not exist.

- [ ] **Step 3: Render real data, not decorative game imagery**

```tsx
<section className="sector-theater" aria-label="题材战区">
  {workbench?.cards.slice(0, 8).map((card) => (
    <article className="sector-band" key={`${card.trade_date}-${card.industry}`}>
      <header><span>战区</span><h2>{card.industry}</h2><strong>{card.max_streak_count} 连板</strong></header>
      <p>{card.echelon_summary}</p>
      <div className="sector-band__ladder">{/* existing first/second/high/broken counts */}</div>
      <div className="sector-band__leaders">{/* leader buttons call onSelectSymbol */}</div>
    </article>
  ))}
</section>
```

Each band displays current limit-up count, broken count, max streak, amount, diagnostics, leaders, and risk flags. `SignalQueue` displays reason, label, flags, and existing `复核分`; it cannot call the score a recommendation.

- [ ] **Step 4: Run focused and complete frontend tests**

Run: `cd frontend && npm run test -- --run src/App.test.tsx && npm run test -- --run`

Expected: PASS.

- [ ] **Step 5: Commit theater and queue**

Run: `git add frontend/src/components/SectorTheater.tsx frontend/src/components/SignalQueue.tsx frontend/src/App.tsx frontend/src/App.test.tsx frontend/src/styles.css && git commit -m "feat: add sector theater and review signals"`

## Task 4: Unify Stock Views as a Review Dossier

**Files:**
- Create: `frontend/src/components/ReviewDossier.tsx`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/App.test.tsx`
- Modify: `frontend/src/styles.css`

**Interfaces:**

```tsx
export function ReviewDossier(props: {
  securityDetail: SecurityDetail | null;
  stockAnalysis: StockAnalysis | null;
  stockChart: StockChart | null;
  stockResearch: StockResearch | null;
  onClose: () => void;
}): JSX.Element | null;
```

- [ ] **Step 1: Add the failing dossier keyboard test**

```ts
fireEvent.click(screen.getByRole("button", { name: /美诺华.*603538/ }));
const dossier = await screen.findByLabelText("个股复盘档案");
expect(dossier).toHaveTextContent("复盘结论");
expect(dossier).toHaveTextContent("价格历史证据");
fireEvent.keyDown(window, { key: "Escape" });
await waitFor(() => expect(screen.queryByLabelText("个股复盘档案")).not.toBeInTheDocument());
```

- [ ] **Step 2: Run the integration test to verify it fails**

Run: `cd frontend && npm run test -- --run src/App.test.tsx`

Expected: FAIL because the UI still uses two `detail-panel` branches.

- [ ] **Step 3: Compose current evidence in one drawer**

```tsx
<aside className="review-dossier" aria-label="个股复盘档案" role="dialog" aria-modal="true">
  <button type="button" aria-label="关闭个股复盘档案" onClick={onClose}><X /></button>
  <header><span>研究档案</span><h1>{title}</h1></header>
  {/* current conclusion, freshness, chart, score breakdown, research, and generic evidence */}
</aside>
```

Render existing `PriceFreshnessPanel`, `StockPriceChart`, `ScoreBreakdownChart`, and `ResearchReportPanel` after the evidence summary. Listen for `Escape` only when the drawer is open. Generic `SecurityDetail` rows remain structured evidence rather than page-level JSON blocks.

- [ ] **Step 4: Run dossier tests and production build**

Run: `cd frontend && npm run test -- --run src/App.test.tsx && npm run test -- --run && npm run build`

Expected: PASS and Vite exits 0.

- [ ] **Step 5: Commit the dossier**

Run: `git add frontend/src/components/ReviewDossier.tsx frontend/src/App.tsx frontend/src/App.test.tsx frontend/src/styles.css && git commit -m "feat: unify stock review dossier"`

## Task 5: Finish Responsive Styling and Run Full Regression

**Files:**
- Modify: `frontend/src/styles.css`
- Modify: `frontend/src/App.test.tsx`
- Modify only when verification proves a contract mismatch.

- [ ] **Step 1: Add final interface assertions**

```ts
expect(screen.getByLabelText("指挥模块")).toBeInTheDocument();
expect(screen.getByLabelText("市场指挥带")).toBeInTheDocument();
expect(screen.getByLabelText("题材战区")).toBeInTheDocument();
expect(screen.getByLabelText("待复核信号")).toBeInTheDocument();
```

- [ ] **Step 2: Run the integration test to document the final contract**

Run: `cd frontend && npm run test -- --run src/App.test.tsx`

Expected: PASS.

- [ ] **Step 3: Add responsive, focus, and reduced-motion CSS**

```css
.command-workbench { grid-template-columns: 76px minmax(0, 1fr) minmax(280px, 340px); }
.command-workbench button:focus-visible { outline: 2px solid var(--signal-cyan); outline-offset: 2px; }
.review-dossier { transition: transform 180ms ease-out, opacity 180ms ease-out; }
@media (max-width: 1100px) { .command-workbench { grid-template-columns: 68px minmax(0, 1fr); } .signal-queue { grid-column: 1 / -1; } }
@media (max-width: 720px) { .command-workbench { display: block; } .signal-queue { display: none; } .review-dossier { inset: 0; } }
@media (prefers-reduced-motion: reduce) { *, *::before, *::after { transition-duration: 0.01ms !important; } }
```

Page-level regions use data bands and dividers. Do not create nested card stacks; only signal rows and the dossier are framed interactive surfaces.

- [ ] **Step 4: Run all required regression and smoke commands**

```bash
PYTHONPYCACHEPREFIX=/tmp/ai_money_pycache .venv/bin/python -m compileall . -q
PYTHONPYCACHEPREFIX=/tmp/ai_money_pycache .venv/bin/python -m pytest -q
cd frontend && npm run test -- --run
cd frontend && npm run build
cd .. && A_SHARE_CACHE_ONLY=1 .venv/bin/python run_report.py
git diff --check
```

Expected: every test passes, Vite build exits 0, cache-only report creates expected artifacts, and `git diff --check` has no output.

- [ ] **Step 5: Commit the completed command workbench**

Run: `git add frontend/src/styles.css frontend/src/App.test.tsx && git commit -m "feat: finalize RTS command workbench"`
