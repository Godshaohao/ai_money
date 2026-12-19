use std::path::Path;

use duckdb::{AccessMode, Config, Connection};

pub fn open_readonly(db_path: &Path) -> Result<Connection, String> {
    let cfg = Config::default()
        .access_mode(AccessMode::ReadOnly)
        .map_err(|e| format!("Failed to configure DuckDB read-only mode: {e}"))?;
    Connection::open_with_flags(db_path, cfg)
        .map_err(|e| format!("Failed to open DuckDB read-only ({}): {e}", db_path.display()))
}

pub fn table_exists(con: &Connection, table: &str) -> bool {
    con.query_row(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'main' AND table_name = ?",
        [table],
        |row| row.get::<_, i64>(0),
    )
    .map(|c| c > 0)
    .unwrap_or(false)
}

pub fn resolve_date(con: &Connection, table: &str, raw_date: Option<&str>) -> Result<i32, String> {
    // Allowlist table names to avoid any SQL injection
    let allowed = [
        "daily_bar",
        "stock_factors_daily",
        "market_metrics_daily",
        "market_cycle_daily",
        "board_state_daily",
        "leader_candidates_daily",
        "dragon_feedback_daily",
        "a_kill_events_daily",
        "limit_ladder_daily",
    ];
    if !allowed.contains(&table) {
        return Err(format!("Unsupported table for date resolution: {table}"));
    }

    let trimmed = raw_date.map(|s| s.trim()).unwrap_or("latest");
    if trimmed.is_empty() || trimmed.eq_ignore_ascii_case("latest") {
        let sql = format!("SELECT MAX(trade_date) FROM \"{table}\"");
        let dt: Option<i32> = con
            .query_row(&sql, [], |row| row.get(0))
            .map_err(|e| format!("Failed to query max trade_date from {table}: {e}"))?;
        return dt.ok_or_else(|| format!("No rows in {table}"));
    }

    let digits: String = trimmed.chars().filter(|c| *c != '-').collect();
    if digits.len() != 8 || !digits.chars().all(|c| c.is_ascii_digit()) {
        return Err(format!("Invalid date '{trimmed}': expected YYYYMMDD or 'latest'"));
    }
    let target: i32 = digits
        .parse()
        .map_err(|_| format!("Invalid integer date '{trimmed}'"))?;
    let sql = format!("SELECT MAX(trade_date) FROM \"{table}\" WHERE trade_date <= ?");
    let dt: Option<i32> = con
        .query_row(&sql, [target], |row| row.get(0))
        .map_err(|e| format!("Failed to resolve trade_date <= {target} in {table}: {e}"))?;
    dt.ok_or_else(|| format!("No rows in {table} on or before {target}"))
}
