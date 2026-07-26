# Data Freshness and Evidence Loop Design

**Date:** 2026-07-26

## Purpose

Make the local A-share research workbench reliable when a live data refresh is slow,
partial, or unavailable. A reviewer must be able to see whether an analysis, chart, or
strategy result is based on current and complete price history, rather than infer that
from a generic `HISTORY_GAP` label.

## Scope

This slice improves the price-history cache, its status contract, and the evidence shown
by the existing FastAPI and React application.

It does not add a data source, scheduler, broker connection, trading instruction,
scoring model, or background service.

## Decision

Use per-symbol incremental refresh with last-known-good cache preservation.

The current stack remains SQLite, FastAPI, React, local Parquet price caches, and the
existing single data-source adapter. Refresh remains an explicit user action. SQLite
continues to store report tables and run history; Parquet remains the source of truth for
raw daily price bars.

## Data Flow

1. A refresh loads the prior daily-bar cache and determines, per symbol, the latest local
   trading date and required coverage window.
2. The data adapter fetches only the missing range for stale or uncovered symbols.
3. Each successful response is normalized and merged with existing bars by
   `(symbol, date)`, preserving the most recently fetched row for duplicates.
4. A failed symbol leaves its last-known-good rows intact. Its failure is captured in a
   structured freshness record instead of replacing the whole cache with a partial frame.
5. The merged cache is written only after validation. Reports, charts, stock analysis,
   and strategy review use that same merged frame.
6. The report run persists aggregate freshness information alongside its data-quality
   status. The API exposes both aggregate and per-symbol evidence for the UI.

## Freshness Contract

Each symbol with a price-dependent view provides:

- `latest_date`: newest cached price date, or `null`.
- `coverage_days`: number of usable daily bars.
- `source`: the existing adapter/provider name, or `cache` when no live bars were added.
- `state`: `FRESH`, `STALE`, `PARTIAL`, `MISSING`, or `REFRESH_FAILED`.
- `reason`: a short machine-readable and reviewer-readable explanation.
- `refresh_attempted_at`: timestamp of the most recent attempted refresh when available.

`STALE` means a cached latest date is older than the latest relevant market event date.
`PARTIAL` means bars exist but do not meet the configured analytical window. `MISSING`
means no usable bars exist. `REFRESH_FAILED` means a refresh was attempted but the
last-known-good cache was retained.

## User Experience

The stock detail view shows a compact freshness panel immediately beside the chart and
strategy evidence. The panel states the cached date, coverage, source, and any failure
reason. It distinguishes missing history from stale-but-usable history.

The chart uses the same daily-bar dataset used by the MA, momentum, and drawdown
calculations. When the data is not adequate, it remains visible as an empty-state panel
with the freshness reason instead of silently omitting the chart or presenting unsupported
signals.

The run-level page shows a refresh summary: requested symbols, updated symbols, retained
symbols, failed symbols, and overall newest cached date. It remains a review surface, not
a trading recommendation.

## Error Handling

- Validate cached and fetched frames against the daily-bar schema before merging.
- Treat malformed or incomplete fetched frames as a symbol failure.
- Never replace a non-empty existing cache with a smaller partial live result.
- Preserve existing data when a fetch fails, including when only one symbol fails.
- Emit a data-quality warning when price data predates the latest event data or cannot
  support a required analysis window.
- Fail closed for price-derived metrics: do not manufacture MA, momentum, or drawdown
  values from insufficient history.

## Tests

Add or extend regression coverage for:

1. a stale symbol receiving only its missing date range;
2. a partial refresh merging with and retaining all old symbols;
3. one failed symbol preserving prior bars and surfacing `REFRESH_FAILED`;
4. no-cache failure surfacing `MISSING` without derived price metrics;
5. chart and analysis reading identical latest date and coverage values;
6. API and React rendering the freshness evidence for fresh, stale, partial, missing, and
   failed states.

## Acceptance Criteria

- A partial live refresh cannot reduce the set of cached symbols or historical rows.
- A reviewer can identify the exact freshness state and reason for every displayed stock.
- Charts and analysis use the same local price history.
- Existing report, CLI, backend, and frontend regression suites remain green.
