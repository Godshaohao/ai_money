mod analog_knn;
mod backtest;
mod daily_tech;
mod db;
mod dragon_lifecycle;
mod intraday;
mod linkage;
mod queries;
mod radar;
mod risk_signals;
mod structure_5m;
mod sync;

use std::net::SocketAddr;
use std::path::PathBuf;
use std::sync::Arc;

use axum::extract::{Path as AxumPath, Query, State};
use axum::http::{Method, StatusCode};
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use clap::Parser;
use serde::{Deserialize, Serialize};
use tower_http::cors::{Any, CorsLayer};
use tower_http::services::{ServeDir, ServeFile};

#[derive(Parser, Debug)]
#[command(name = "market_server", about = "Rust Axum + DuckDB Read-Only A-Share Research API & Backtester")]
struct Args {
    /// Path to read-only DuckDB market database
    #[arg(long, default_value = "data/market.duckdb")]
    db: PathBuf,

    /// Bind host address
    #[arg(long, default_value = "127.0.0.1")]
    host: String,

    /// Bind port
    #[arg(long, default_value_t = 8088)]
    port: u16,

    /// Optional frontend dist directory to serve as single-binary SPA
    #[arg(long)]
    static_dir: Option<PathBuf>,

    /// Optional path to sync_tdx_market.sh for web-triggered incremental database updates
    #[arg(long)]
    sync_script: Option<PathBuf>,
}

#[derive(Clone)]
struct AppState {
    db_path: Arc<PathBuf>,
    sync_mgr: sync::SyncManager,
    radar: radar::RadarEngine,
    analog: analog_knn::AnalogEngine,
    dragon: dragon_lifecycle::DragonLifecycleEngine,
}

#[derive(Serialize)]
struct ApiError {
    ok: bool,
    error: String,
}

fn err_resp(status: StatusCode, msg: String) -> Response {
    (status, Json(ApiError { ok: false, error: msg })).into_response()
}

async fn run_blocking<T, F>(f: F) -> Result<Json<T>, Response>
where
    T: Serialize + Send + 'static,
    F: FnOnce() -> Result<T, String> + Send + 'static,
{
    match tokio::task::spawn_blocking(f).await {
        Ok(Ok(val)) => Ok(Json(val)),
        Ok(Err(msg)) => Err(err_resp(StatusCode::BAD_REQUEST, msg)),
        Err(join_err) => Err(err_resp(
            StatusCode::INTERNAL_SERVER_ERROR,
            format!("Worker task failed: {join_err}"),
        )),
    }
}

async fn health_handler(State(state): State<AppState>) -> Result<Json<queries::HealthResponse>, Response> {
    let db = state.db_path.clone();
    run_blocking(move || queries::query_health(&db)).await
}

#[derive(Deserialize)]
struct OverviewParams {
    date: Option<String>,
    #[serde(default = "default_20")]
    days: i32,
}

fn default_20() -> i32 {
    20
}
fn default_40() -> i32 {
    40
}
fn default_60() -> i32 {
    60
}
fn default_80() -> i32 {
    80
}
fn default_industry() -> String {
    "industry".to_string()
}
fn default_all() -> String {
    "all".to_string()
}
fn default_ret20() -> String {
    "ret_20d".to_string()
}
fn default_strategy() -> String {
    "pullback_low_absorb".to_string()
}
fn default_start() -> i32 {
    20200101
}
fn default_hold() -> usize {
    3
}
fn default_oos() -> i32 {
    20240101
}
fn default_true() -> bool {
    true
}

async fn overview_handler(
    State(state): State<AppState>,
    Query(p): Query<OverviewParams>,
) -> Result<Json<queries::OverviewResponse>, Response> {
    let db = state.db_path.clone();
    run_blocking(move || queries::query_overview(&db, p.date.as_deref(), p.days)).await
}

#[derive(Deserialize)]
struct LossEffectParams {
    date: Option<String>,
    #[serde(default = "default_20")]
    days: i32,
    #[serde(default = "default_20")]
    top_akill: i32,
    #[serde(default)]
    empirical: bool,
}

async fn loss_effect_handler(
    State(state): State<AppState>,
    Query(p): Query<LossEffectParams>,
) -> Result<Json<queries::LossEffectResponse>, Response> {
    let db = state.db_path.clone();
    run_blocking(move || {
        queries::query_loss_effect(&db, p.date.as_deref(), p.days, p.top_akill, p.empirical)
    })
    .await
}

#[derive(Deserialize)]
struct BoardsParams {
    #[serde(default = "default_industry")]
    board_type: String,
    #[serde(default = "default_all")]
    state: String,
    date: Option<String>,
    #[serde(default = "default_40")]
    limit: i32,
}

async fn boards_handler(
    State(state): State<AppState>,
    Query(p): Query<BoardsParams>,
) -> Result<Json<queries::BoardsResponse>, Response> {
    let db = state.db_path.clone();
    run_blocking(move || {
        queries::query_boards(&db, &p.board_type, &p.state, p.date.as_deref(), p.limit)
    })
    .await
}

#[derive(Deserialize)]
struct LeadersParams {
    #[serde(default = "default_all")]
    role: String,
    date: Option<String>,
    #[serde(default = "default_80")]
    limit: i32,
}

async fn leaders_handler(
    State(state): State<AppState>,
    Query(p): Query<LeadersParams>,
) -> Result<Json<queries::LeadersResponse>, Response> {
    let db = state.db_path.clone();
    run_blocking(move || queries::query_leaders(&db, &p.role, p.date.as_deref(), p.limit)).await
}

#[derive(Deserialize)]
struct StockParams {
    #[serde(default = "default_60")]
    days: i32,
}

async fn stock_handler(
    State(state): State<AppState>,
    AxumPath(query): AxumPath<String>,
    Query(p): Query<StockParams>,
) -> Result<Json<queries::StockDetailResponse>, Response> {
    let db = state.db_path.clone();
    run_blocking(move || queries::query_stock(&db, &query, p.days)).await
}

#[derive(Deserialize)]
struct ScanParams {
    date: Option<String>,
    #[serde(default = "default_all")]
    board: String,
    #[serde(default = "default_ret20")]
    sort: String,
    #[serde(default)]
    min_amount: f64,
    #[serde(default)]
    above_ma20: bool,
    #[serde(default = "default_40")]
    limit: i32,
}

async fn scan_handler(
    State(state): State<AppState>,
    Query(p): Query<ScanParams>,
) -> Result<Json<queries::ScanResponse>, Response> {
    let db = state.db_path.clone();
    run_blocking(move || {
        queries::query_scan(
            &db,
            p.date.as_deref(),
            &p.board,
            &p.sort,
            p.min_amount,
            p.above_ma20,
            p.limit,
        )
    })
    .await
}

#[derive(Deserialize)]
struct BacktestParams {
    #[serde(default = "default_strategy")]
    strategy: String,
    #[serde(default = "default_start")]
    start: i32,
    end: Option<String>,
    #[serde(default = "default_hold")]
    hold_days: usize,
    #[serde(default = "default_oos")]
    oos_split: i32,
    max_loss_effect: Option<f64>,
    #[serde(default = "default_true")]
    sweep: bool,
}

async fn backtest_strategies_handler() -> Json<serde_json::Value> {
    Json(serde_json::json!({
        "ok": true,
        "engine": "rust-rayon-duckdb",
        "strategies": backtest::list_strategies()
    }))
}

async fn backtest_handler(
    State(state): State<AppState>,
    Query(p): Query<BacktestParams>,
) -> Result<Json<backtest::BacktestResponse>, Response> {
    let db = state.db_path.clone();
    let end_int = match p.end.as_deref().map(str::trim) {
        None | Some("") | Some("latest") => None,
        Some(s) => {
            let digits: String = s.chars().filter(|c| *c != '-').collect();
            match digits.parse::<i32>() {
                Ok(v) => Some(v),
                Err(_) => return Err(err_resp(StatusCode::BAD_REQUEST, format!("Invalid end date: {s}"))),
            }
        }
    };
    run_blocking(move || {
        backtest::run_rust_backtest(
            &db,
            &p.strategy,
            p.start,
            end_int,
            p.hold_days,
            p.oos_split,
            p.max_loss_effect,
            p.sweep,
        )
    })
    .await
}

#[derive(Deserialize)]
struct CompareParams {
    #[serde(default = "default_start")]
    start: i32,
    end: Option<String>,
    #[serde(default = "default_hold")]
    hold_days: usize,
    #[serde(default = "default_oos")]
    oos_split: i32,
    max_loss_effect: Option<f64>,
}

async fn backtest_compare_handler(
    State(state): State<AppState>,
    Query(p): Query<CompareParams>,
) -> Result<Json<backtest::BacktestCompareResponse>, Response> {
    let db = state.db_path.clone();
    let end_int = match p.end.as_deref().map(str::trim) {
        None | Some("") | Some("latest") => None,
        Some(s) => {
            let digits: String = s.chars().filter(|c| *c != '-').collect();
            match digits.parse::<i32>() {
                Ok(v) => Some(v),
                Err(_) => return Err(err_resp(StatusCode::BAD_REQUEST, format!("Invalid end date: {s}"))),
            }
        }
    };
    run_blocking(move || {
        backtest::run_all_strategies_compare(
            &db,
            p.start,
            end_int,
            p.hold_days,
            p.oos_split,
            p.max_loss_effect,
        )
    })
    .await
}

async fn intraday_handler(
    State(state): State<AppState>,
    AxumPath(query): AxumPath<String>,
) -> Result<Json<intraday::IntradayResponse>, Response> {
    let db = state.db_path.clone();
    run_blocking(move || intraday::query_intraday(&db, &query)).await
}

#[derive(Deserialize)]
struct RadarParams {
    #[serde(default = "default_radar_pool")]
    pool: String,
    symbols: Option<String>,
    #[serde(default = "default_radar_limit")]
    limit: usize,
}

fn default_radar_pool() -> String {
    "leaders".to_string()
}

fn default_radar_limit() -> usize {
    90
}

async fn radar_handler(
    State(state): State<AppState>,
    Query(p): Query<RadarParams>,
) -> Result<Json<radar::RadarResponse>, Response> {
    let db = state.db_path.clone();
    let engine = state.radar.clone();
    let custom_syms: Vec<String> = p
        .symbols
        .as_deref()
        .unwrap_or("")
        .split(|c: char| c == ',' || c == ' ' || c == ';' || c == '\n')
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .map(|s| s.to_string())
        .collect();
    run_blocking(move || engine.scan(&db, &p.pool, &custom_syms, p.limit)).await
}

async fn risk_signals_handler(
    State(state): State<AppState>,
) -> Result<Json<risk_signals::RiskSignalsResponse>, Response> {
    let db = state.db_path.clone();
    run_blocking(move || risk_signals::query_risk_signals(&db)).await
}

#[derive(Deserialize)]
struct LinkageParams {
    #[serde(default = "default_industry")]
    board_type: String,
    #[serde(default = "default_20")]
    window: i32,
}

async fn linkage_handler(
    State(state): State<AppState>,
    Query(p): Query<LinkageParams>,
) -> Result<Json<linkage::LinkageResponse>, Response> {
    let db = state.db_path.clone();
    let win = p.window.clamp(15, 60) as usize;
    run_blocking(move || linkage::query_sector_linkage(&db, &p.board_type, win, false)).await
}

#[derive(Deserialize)]
struct StructureParams {
    #[serde(default = "default_m5")]
    period: String,
    #[serde(default = "default_320")]
    count: usize,
}

fn default_m5() -> String {
    "m5".to_string()
}

fn default_320() -> usize {
    320
}

async fn structure_5m_handler(
    State(state): State<AppState>,
    AxumPath(query): AxumPath<String>,
    Query(p): Query<StructureParams>,
) -> Result<Json<structure_5m::Structure5mResponse>, Response> {
    let db = state.db_path.clone();
    run_blocking(move || structure_5m::query_structure_5m(&db, &query, &p.period, p.count)).await
}

#[derive(Deserialize)]
struct AnalogParams {
    #[serde(default = "default_50")]
    k: usize,
}

fn default_50() -> usize {
    50
}

async fn analog_handler(
    State(state): State<AppState>,
    AxumPath(query): AxumPath<String>,
    Query(p): Query<AnalogParams>,
) -> Result<Json<analog_knn::AnalogForecastResponse>, Response> {
    let db = state.db_path.clone();
    let engine = state.analog.clone();
    run_blocking(move || engine.query_analog(&db, &query, p.k)).await
}

#[derive(Deserialize)]
struct DragonRadarParams {
    date: Option<String>,
    #[serde(default = "default_40_u")]
    k: usize,
    #[serde(default = "default_35_u")]
    limit: usize,
}

fn default_40_u() -> usize {
    40
}

fn default_35_u() -> usize {
    35
}

async fn dragon_radar_handler(
    State(state): State<AppState>,
    Query(p): Query<DragonRadarParams>,
) -> Result<Json<dragon_lifecycle::DragonLifecycleResponse>, Response> {
    let db = state.db_path.clone();
    let engine = state.dragon.clone();
    run_blocking(move || engine.query_radar(&db, p.date.as_deref(), p.k, p.limit)).await
}

async fn sync_status_handler(
    State(state): State<AppState>,
) -> Json<sync::SyncStatusResponse> {
    Json(state.sync_mgr.status())
}

async fn sync_start_handler(
    State(state): State<AppState>,
) -> Result<Json<sync::SyncStatusResponse>, Response> {
    match state.sync_mgr.start() {
        Ok(st) => Ok(Json(st)),
        Err((code, msg)) => {
            let status = StatusCode::from_u16(code).unwrap_or(StatusCode::INTERNAL_SERVER_ERROR);
            Err(err_resp(status, msg))
        }
    }
}

#[tokio::main]
async fn main() {
    let args = Args::parse();
    let db_path = std::fs::canonicalize(&args.db).unwrap_or(args.db.clone());
    if !db_path.exists() {
        eprintln!("[ERROR] DuckDB database not found: {}", db_path.display());
        std::process::exit(1);
    }

    let sync_script = args.sync_script.clone().unwrap_or_else(|| {
        db_path
            .parent()
            .and_then(|p| p.parent())
            .map(|root| root.join("scripts").join("sync_tdx_market.sh"))
            .unwrap_or_else(|| PathBuf::from("scripts/sync_tdx_market.sh"))
    });

    match queries::query_health(&db_path) {
        Ok(h) => {
            println!(
                "[market_server] DuckDB {} (read-only) | db={} | tables={} | latest_trade_date={:?} | sync_script={}",
                h.duckdb_version, h.db_path, h.tables_count, h.latest_trade_date, sync_script.display()
            );
        }
        Err(e) => {
            eprintln!("[ERROR] Startup DuckDB read-only check failed: {e}");
            std::process::exit(1);
        }
    }

    let state = AppState {
        db_path: Arc::new(db_path),
        sync_mgr: sync::SyncManager::new(sync_script),
        radar: radar::RadarEngine::default(),
        analog: analog_knn::AnalogEngine::default(),
        dragon: dragon_lifecycle::DragonLifecycleEngine::default(),
    };

    let cors = CorsLayer::new()
        .allow_origin(Any)
        .allow_methods([Method::GET, Method::POST, Method::OPTIONS])
        .allow_headers(Any);

    let mut app = Router::new()
        .route("/health", get(health_handler))
        .route("/api/market/health", get(health_handler))
        .route("/api/market/overview", get(overview_handler))
        .route("/api/market/loss-effect", get(loss_effect_handler))
        .route("/api/market/boards", get(boards_handler))
        .route("/api/market/leaders", get(leaders_handler))
        .route("/api/market/dragon-radar", get(dragon_radar_handler))
        .route("/api/market/stock/{query}", get(stock_handler))
        .route("/api/market/intraday/{query}", get(intraday_handler))
        .route("/api/market/structure/{query}", get(structure_5m_handler))
        .route("/api/market/analog/{query}", get(analog_handler))
        .route("/api/market/radar", get(radar_handler))
        .route("/api/market/risk-signals", get(risk_signals_handler))
        .route("/api/market/linkage", get(linkage_handler))
        .route("/api/market/scan", get(scan_handler))
        .route("/api/market/backtest/strategies", get(backtest_strategies_handler))
        .route("/api/market/backtest/compare", get(backtest_compare_handler))
        .route("/api/market/backtest", get(backtest_handler))
        .route("/api/market/sync/status", get(sync_status_handler))
        .route("/api/market/sync/start", post(sync_start_handler))
        .with_state(state)
        .layer(cors);

    if let Some(ref static_dir) = args.static_dir {
        if static_dir.exists() {
            let index_file = static_dir.join("index.html");
            println!("[market_server] Serving static SPA from {}", static_dir.display());
            app = app.fallback_service(ServeDir::new(static_dir).fallback(ServeFile::new(index_file)));
        } else {
            eprintln!("[WARN] static_dir does not exist: {}", static_dir.display());
        }
    }

    let addr: SocketAddr = format!("{}:{}", args.host, args.port)
        .parse()
        .expect("Invalid bind host:port");
    let listener = tokio::net::TcpListener::bind(addr)
        .await
        .expect("Failed to bind TCP listener");
    println!("[market_server] Listening on http://{addr}");

    axum::serve(listener, app)
        .with_graceful_shutdown(async {
            let _ = tokio::signal::ctrl_c().await;
            println!("[market_server] Shutting down cleanly...");
        })
        .await
        .expect("Server exited with error");
}
