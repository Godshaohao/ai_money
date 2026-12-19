#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN="$ROOT/rust_market_server/target/release/market_server"
LIB_DIR="$ROOT/rust_market_server/vendor/libduckdb"
DB_PATH="${1:-$ROOT/data/market.duckdb}"
PORT="${BIND_PORT:-8088}"
HOST="${BIND_HOST:-127.0.0.1}"

if [[ ! -x "$BIN" ]]; then
  echo "[ERROR] Rust binary not found at $BIN. Build it first:"
  echo "  cd $ROOT/rust_market_server && DUCKDB_LIB_DIR=$LIB_DIR DUCKDB_INCLUDE_DIR=$LIB_DIR RUSTFLAGS=\"-C link-arg=-Wl,-rpath,$LIB_DIR\" cargo build --release"
  exit 1
fi

export LD_LIBRARY_PATH="$LIB_DIR${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
exec "$BIN" \
  --db "$DB_PATH" \
  --host "$HOST" \
  --port "$PORT" \
  --static-dir "$ROOT/frontend/dist"
