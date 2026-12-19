#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"

PYTHON_BIN="$PROJECT_DIR/.venv/bin/python"
if [[ ! -x "$PYTHON_BIN" ]]; then
  PYTHON_BIN="$(command -v python3)"
fi

RUST_BIN="$PROJECT_DIR/rust_tdx_engine/target/release/tdx_ingest"
if [[ ! -x "$RUST_BIN" ]]; then
  echo "[sync_tdx_market] Building rust_tdx_engine (release)..."
  (cd "$PROJECT_DIR/rust_tdx_engine" && cargo build --release)
fi

echo "[sync_tdx_market] $(date '+%Y-%m-%d %H:%M:%S') Step 1/7: Syncing TDX offline archives (sh, sz, zs, gbbq, base)..."
"$PYTHON_BIN" -m src.data.tdx_offline --markets sh sz zs gbbq base --profile main_gem "$@"

echo "[sync_tdx_market] $(date '+%Y-%m-%d %H:%M:%S') Step 2/7: Rust parallel .day + gbbq -> Parquet ingest..."
GBBQ_PATH="$PROJECT_DIR/data/raw/tdx/extracted/meta/gbbq"
if [[ -f "$GBBQ_PATH" ]]; then
  RUST_JSON="$("$RUST_BIN" \
    --input-dir "$PROJECT_DIR/data/raw/tdx/extracted" \
    --output-dir "$PROJECT_DIR/data/market" \
    --markets sh,sz,zs \
    --gbbq-file "$GBBQ_PATH" \
    --json)"
else
  RUST_JSON="$("$RUST_BIN" \
    --input-dir "$PROJECT_DIR/data/raw/tdx/extracted" \
    --output-dir "$PROJECT_DIR/data/market" \
    --markets sh,sz,zs \
    --json)"
fi
echo "$RUST_JSON"

RUST_MS="$("$PYTHON_BIN" -c 'import json, sys; print(json.loads(sys.stdin.read()).get("elapsed_ms", ""))' <<< "$RUST_JSON")"

echo "[sync_tdx_market] $(date '+%Y-%m-%d %H:%M:%S') Step 3/7: Materializing DuckDB L0/adj tables..."
if [[ -n "$RUST_MS" ]]; then
  "$PYTHON_BIN" -m src.data.tdx_market_db \
    --parquet-dir "$PROJECT_DIR/data/market" \
    --db "$PROJECT_DIR/data/market.duckdb" \
    --rust-elapsed-ms "$RUST_MS" \
    --json
else
  "$PYTHON_BIN" -m src.data.tdx_market_db \
    --parquet-dir "$PROJECT_DIR/data/market" \
    --db "$PROJECT_DIR/data/market.duckdb" \
    --json
fi

echo "[sync_tdx_market] $(date '+%Y-%m-%d %H:%M:%S') Step 4/7: Syncing L1 standard layer (names, boards, members, daily_basic, limit_pool, margin)..."
"$PYTHON_BIN" -m src.data.market_l1_sync \
  --db "$PROJECT_DIR/data/market.duckdb" \
  --tdx-raw-dir "$PROJECT_DIR/data/raw/tdx" \
  --json
"$PYTHON_BIN" -m src.data.margin_sync \
  --db "$PROJECT_DIR/data/market.duckdb" \
  --stock-days 3 \
  --json || echo "[sync_tdx_market] WARN: margin_sync failed (non-fatal), continuing..."

echo "[sync_tdx_market] $(date '+%Y-%m-%d %H:%M:%S') Step 5/7: Updating L2 quantitative factor tables (incremental)..."
"$PYTHON_BIN" -m src.data.market_l2_factors \
  --db "$PROJECT_DIR/data/market.duckdb" \
  --mode incremental \
  --json

echo "[sync_tdx_market] $(date '+%Y-%m-%d %H:%M:%S') Step 6/7: Updating L3 research layer (cycles, board states, leaders)..."
"$PYTHON_BIN" -m src.market_l3.pipeline \
  --db "$PROJECT_DIR/data/market.duckdb" \
  --mode incremental \
  --json

echo "[sync_tdx_market] $(date '+%Y-%m-%d %H:%M:%S') Step 7/7: Running read-only database integrity audit..."
"$PYTHON_BIN" -m src.data.market_audit \
  --db "$PROJECT_DIR/data/market.duckdb"

echo "[sync_tdx_market] $(date '+%Y-%m-%d %H:%M:%S') All steps completed successfully."
