# RTS Command Workbench Design

**Date:** 2026-07-29

## Goal

Rebuild the local A-share research workbench as a hybrid interface:

- The homepage is a compact RTS-style command center for market state, sector hierarchy, and review work.
- The stock view is a restrained professional dossier for evidence review.
- The result remains a local research tool. It does not generate trading orders, BUY/SELL calls, target prices, or automated actions.

The visual inspiration is limited to information hierarchy found in RTS interfaces such as Mindustry and OpenRA. Both repositories are GPL-3.0, so this project will not copy their source code, iconography, assets, sound, fonts, or layouts. All React, CSS, icons, and data visualizations remain original.

## Problem

The current workbench renders many valid data panels but lacks an operational hierarchy:

- `App.tsx` presents market state, sector cards, strategy tables, and stock detail in one continuous SaaS-like page.
- Repeated white cards and shallow borders make data of different urgency look equivalent.
- A selected stock is not visually treated as a focused review object.
- Data gaps are visible but do not form a clear, persistent review queue.

## Product Model

The interface maps existing research data to three visible levels:

| Research concept | Command-center representation | Existing source |
| --- | --- | --- |
| Market state | Command header / system status | Report summary and market regime |
| Sector hierarchy | Sector theater | Sector workbench |
| Stocks requiring attention | Signal queue | Strategy candidates and report tables |
| Stock evidence | Review dossier | Analysis, chart, research, freshness endpoints |

This is a presentation model only. It introduces no new score, market signal, provider, or strategy rule.

## Information Architecture

### Desktop Layout

```text
+----------------+----------------------------------------------------+----------------------+
| Command rail   | Command header                                     | Signal queue         |
| modules/counts | market state · trade date · freshness · refresh   | data gaps            |
|                +----------------------------------------------------+ risk review          |
|                | Market situation                                  | watch review         |
|                +----------------------------------------------------+----------------------+
|                | Sector theater                                    |                      |
|                | hierarchy bands · diagnostics · leaders           |                      |
|                +----------------------------------------------------+                      |
|                | Active report table / review queue                |                      |
+----------------+----------------------------------------------------+----------------------+
                                      ^
                         selected stock opens dossier drawer
```

- **Command rail:** A narrow fixed rail showing module labels and current counts. It controls the active source table but does not duplicate data panels.
- **Command header:** One dense status band with market state, latest trade date, coverage state, local mode, anomaly count, and existing refresh controls.
- **Market situation:** Existing run metrics and data contract become one operator-facing summary, ordered by review urgency.
- **Sector theater:** Replaces the card grid as the primary homepage view. Each industry appears as a wide data band, showing its hierarchy, leaders, amount, and risk flags at a scannable density.
- **Signal queue:** A persistent right rail. Existing candidate rows are grouped into data gap, risk review, and watch review without inventing a new ranking model.
- **Review dossier:** Selecting a stock opens a right-side drawer. It begins with conclusion, evidence, risks, and freshness, then presents price and strategy detail.

### Mobile Layout

- The command rail becomes a horizontally scrollable module strip.
- The signal queue becomes a tab immediately below the command header.
- The dossier uses the complete viewport and retains an explicit close button.
- No core table, chart, or text is clipped or requires page-level horizontal scrolling.

## Visual System

The interface is a control room, not a game skin.

| Token | Value | Purpose |
| --- | --- | --- |
| `--surface-0` | `#101415` | Main graphite canvas |
| `--surface-1` | `#18201f` | Elevated command areas |
| `--surface-2` | `#22302c` | Data bands and chart frames |
| `--ink-strong` | `#edf4ef` | Primary text |
| `--signal-cyan` | `#43bfc1` | Neutral/current state |
| `--signal-green` | `#54bf88` | Complete/healthy data |
| `--signal-amber` | `#e6af44` | Review required / partial coverage |
| `--signal-coral` | `#e56d67` | Error / missing data |

- Use a system sans stack for Chinese labels and `ui-monospace` for dates, codes, amounts, and counts.
- Use an 8px spacing rhythm and 6px maximum radius for framed tools; sections are not floating cards.
- Use borders, labels, icon plus text, and tabular figures to establish hierarchy. Color never conveys a state alone.
- Use Lucide icons already present in the application. Do not introduce copied game assets.
- The signature visual is the **sector theater**, where real sector hierarchy renders as staggered data bands rather than a decorative radar or fake battlefield.

## Components and State

New frontend components are presentation-only and accept existing response types:

| Component | Responsibility |
| --- | --- |
| `CommandShell` | Responsive three-region layout and shared selected-stock state |
| `CommandRail` | Module navigation and row counts |
| `CommandHeader` | Market, freshness, date, mode, and refresh command |
| `MarketSituation` | Existing data-quality and run-metric evidence |
| `SectorTheater` | Sector diagnostics, leaders, hierarchy bands, and selection events |
| `SignalQueue` | Existing candidates grouped by review reason; selection events only |
| `ReviewDossier` | Accessible stock drawer; composes existing chart/research/evidence components |

`App.tsx` remains the API orchestration point during the first slice. It delegates rendering and interaction to these components; it does not acquire new backend state or alter endpoint paths.

## Interaction and Accessibility

- Selecting a stock from any surface opens the same dossier. The selected source remains visually marked.
- `Escape` closes the dossier and focus returns to the activating control.
- Refresh is a familiar icon command with an accessible label, tooltip, busy state, and no layout shift.
- Critical states include icon, text, and color. Keyboard focus is visible on all controls.
- Motion is limited to `opacity` and `transform`, lasts 150–220ms, and is disabled by `prefers-reduced-motion`.
- Empty and failed states name the source of the issue and the available recovery action; they never imply a trade action.

## Data and Backend Boundary

- Reuse current FastAPI endpoints, SQLite tables, local artifact files, and `PriceFreshness` contract.
- Do not add a provider, database table, scheduler, AI decision, broker API, backtest, or new scoring factor.
- Do not change the semantics of current strategy labels or scores. The signal queue groups and displays existing evidence only.
- Keep all output in Chinese except established technical identifiers such as `PARTIAL`, `AKShare`, and `MA20`.

## Verification

The implementation must add or update tests for:

1. Command rail module selection and count display.
2. Opening and closing the dossier through candidate, sector leader, and table-row paths.
3. Signal queue grouping for data gaps, risk review, and watch review using existing input rows.
4. Visible and accessible freshness/error states in the dossier.
5. Responsive CSS constraints for narrow viewports, without horizontal overflow.

Required regression commands:

```bash
PYTHONPYCACHEPREFIX=/tmp/ai_money_pycache .venv/bin/python -m compileall . -q
PYTHONPYCACHEPREFIX=/tmp/ai_money_pycache .venv/bin/python -m pytest -q
cd frontend && npm run test -- --run
cd frontend && npm run build
A_SHARE_CACHE_ONLY=1 .venv/bin/python run_report.py
```

## Explicit Non-Goals

- No copied GPL source, artwork, icon set, audio, font, screenshot, or game asset.
- No decorative radar, pseudo-map, fake missions, levels, rewards, achievement system, or game scoring.
- No BUY, SELL, target price, order, broker, or automated trading behavior.
- No new market data source, LLM, prediction model, backtest, or sector rotation engine.
