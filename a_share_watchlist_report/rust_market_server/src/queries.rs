use std::collections::{BTreeMap, HashMap};
use std::path::Path;

use serde::Serialize;

use crate::daily_tech::{
    compute_capm_alpha_beta, compute_daily_technicals_and_cyq,
    detect_daily_divergences_and_major_signals, AlphaBetaMetrics, CyqSummary, DailySignalEvent,
    EnrichedDailyBar, RawDailyBar,
};
use crate::db::{open_readonly, resolve_date, table_exists};

#[derive(Debug, Serialize)]
pub struct HealthResponse {
    pub ok: bool,
    pub engine: &'static str,
    pub read_only: bool,
    pub duckdb_version: String,
    pub db_path: String,
    pub latest_trade_date: Option<i32>,
    pub tables_count: i64,
}

#[derive(Debug, Clone, Serialize)]
pub struct OverviewPoint {
    pub trade_date: i32,
    pub cycle_state: Option<String>,
    pub cycle_label_cn: Option<String>,
    pub up_count: i32,
    pub down_count: i32,
    pub up_ratio: Option<f64>,
    pub median_ret_1d: Option<f64>,
    pub total_amount: Option<f64>,
    pub limit_up_count: i32,
    pub limit_down_count: i32,
    pub first_board_count: i32,
    pub second_board_count: i32,
    pub third_plus_board_count: i32,
    pub max_streak: i32,
    pub first_to_second_rate: Option<f64>,
    pub second_to_third_rate: Option<f64>,
    pub prev_limit_up_next_ret: Option<f64>,
    pub above_ma20_ratio: Option<f64>,
    pub loss_effect_index: Option<f64>,
    pub profit_effect_index: Option<f64>,
    pub loss_regime: Option<String>,
    pub loss_regime_cn: Option<String>,
    pub a_kill_count: Option<i32>,
    pub recent_strong_count: Option<i32>,
    pub a_kill_avg_dd_5d: Option<f64>,
    pub a_kill_worst_dd_5d: Option<f64>,
    pub worst_a_kill_ts_code: Option<String>,
    pub worst_a_kill_name: Option<String>,
    pub recent_strong_limit_down_count: Option<i32>,
    pub recent_strong_one_word_ld_count: Option<i32>,
    pub score_akill_spread: Option<f64>,
    pub score_akill_depth: Option<f64>,
    pub score_nuclear_ld: Option<f64>,
    pub score_relay_loss: Option<f64>,
    pub score_streak_freeze: Option<f64>,
    pub rule_reason: Option<String>,
}

#[derive(Debug, Serialize)]
pub struct OverviewResponse {
    pub ok: bool,
    pub engine: &'static str,
    pub as_of_date: i32,
    pub latest: Option<OverviewPoint>,
    pub structure_warnings: Vec<String>,
    pub series: Vec<OverviewPoint>,
}

#[derive(Debug, Serialize)]
pub struct AKillEventRow {
    pub trade_date: i32,
    pub ts_code: String,
    pub symbol: String,
    pub name: Option<String>,
    pub board: String,
    pub close: f64,
    pub ret_1d: Option<f64>,
    pub amount: f64,
    pub turnover_rate: Option<f64>,
    pub turnover_sum_5d: Option<f64>,
    pub dd_from_5d_high: f64,
    pub dd_from_10d_high: Option<f64>,
    pub dd_from_20d_high: Option<f64>,
    pub hist_max_streak_20d: i32,
    pub limit_down_cnt_5d: i32,
    pub one_word_ld_cnt_5d: i32,
    pub down_limit_streak: i32,
    pub is_limit_down_today: bool,
    pub is_one_word_ld_today: bool,
    pub a_kill_severity: String,
}

#[derive(Debug, Serialize)]
pub struct LossEffectEmpiricalRow {
    pub regime: String,
    pub regime_cn: String,
    pub days: i64,
    pub avg_loss_effect_idx: Option<f64>,
    pub avg_akill_cnt: Option<f64>,
    pub avg_akill_dd5d_pct: Option<f64>,
    pub next_day_median_ret_pct: Option<f64>,
    pub next_day_lu_premium_pct: Option<f64>,
    pub next_day_1to2_rate_pct: Option<f64>,
    pub hs300_fwd_5d_pct: Option<f64>,
}

#[derive(Debug, Serialize)]
pub struct LossEffectResponse {
    pub ok: bool,
    pub as_of_date: i32,
    pub latest: Option<OverviewPoint>,
    pub series: Vec<OverviewPoint>,
    pub top_a_kill_stocks: Vec<AKillEventRow>,
    pub empirical_validation_2018_now: Option<Vec<LossEffectEmpiricalRow>>,
}

#[derive(Debug, Serialize)]
pub struct BoardStateRow {
    pub trade_date: i32,
    pub board_id: String,
    pub board_name: String,
    pub board_type: String,
    pub board_state: String,
    pub board_state_cn: String,
    pub ret_1d: Option<f64>,
    pub ret_5d: Option<f64>,
    pub ret_20d: Option<f64>,
    pub rs_vs_hs300_5d: Option<f64>,
    pub pct_rank_5d: Option<f64>,
    pub rank_change_5d: Option<i32>,
    pub amount_ratio_5d: Option<f64>,
    pub persistence_5d: Option<i32>,
    pub up_ratio: Option<f64>,
    pub limit_up_count: Option<i32>,
    pub leader_ts_code: Option<String>,
    pub leader_name: Option<String>,
    pub state_reason: Option<String>,
}

#[derive(Debug, Serialize)]
pub struct DomainDigest {
    pub domain: &'static str,
    pub lead_board: Option<BoardStateRow>,
}

#[derive(Debug, Serialize)]
pub struct BoardsResponse {
    pub ok: bool,
    pub trade_date: i32,
    pub board_type: String,
    pub state_filter: String,
    pub state_distribution: BTreeMap<String, i64>,
    pub fixed_nine_domains: Vec<DomainDigest>,
    pub items: Vec<BoardStateRow>,
}

#[derive(Debug, Serialize)]
pub struct LeaderCandidateRow {
    pub trade_date: i32,
    pub ts_code: String,
    pub symbol: String,
    pub name: Option<String>,
    pub board: String,
    pub leader_role: String,
    pub role_label_cn: String,
    pub role_rank: i32,
    pub close: f64,
    pub ret_1d: Option<f64>,
    pub ret_5d: Option<f64>,
    pub ret_20d: Option<f64>,
    pub amount: f64,
    pub turnover_rate: Option<f64>,
    pub turnover_sum_5d: Option<f64>,
    pub float_mv: Option<f64>,
    pub streak_limit_up: i32,
    pub related_board_name: Option<String>,
    pub evidence: Option<String>,
    pub risk_flags: Option<String>,
}

#[derive(Debug, Serialize)]
pub struct LadderRow {
    pub ts_code: String,
    pub symbol: String,
    pub name: Option<String>,
    pub board: String,
    pub close: f64,
    pub pct_chg: Option<f64>,
    pub amount: f64,
    pub turnover_rate: Option<f64>,
    pub streak_count: i32,
    pub prev_streak_count: i32,
    pub promoted: bool,
    pub first_limit_time: Option<String>,
    pub break_count: Option<i32>,
    pub seal_amount: Option<f64>,
}

#[derive(Debug, Serialize)]
pub struct LeadersResponse {
    pub ok: bool,
    pub trade_date: i32,
    pub has_pit_board_snapshot: bool,
    pub role_counts: BTreeMap<String, i64>,
    pub candidates: Vec<LeaderCandidateRow>,
    pub ladder: Vec<LadderRow>,
}

#[derive(Debug, Serialize)]
pub struct StockMaster {
    pub ts_code: String,
    pub symbol: String,
    pub name: Option<String>,
    pub market: String,
    pub board: String,
    pub is_st: bool,
    pub list_status: String,
}

#[derive(Debug, Serialize)]
pub struct StockBoardTag {
    pub board_id: String,
    pub name: Option<String>,
    pub board_type: Option<String>,
    pub snapshot_date: i32,
}

#[derive(Debug, Clone, Serialize)]
pub struct StockMarginSummary {
    pub as_of_date: i32,
    pub margin_balance_yi: f64,
    pub margin_buy_yi: f64,
    pub margin_net_buy_1d_yi: Option<f64>,
    pub margin_net_buy_5d_yi: Option<f64>,
    pub short_balance_yi: Option<f64>,
    pub margin_to_float_mv_pct: Option<f64>,
    pub margin_buy_to_amount_pct: Option<f64>,
    pub crowding_label: &'static str,
    pub trap_warning: Option<String>,
}

#[derive(Debug, Serialize)]
pub struct StockDetailResponse {
    pub ok: bool,
    pub stock: StockMaster,
    pub boards: Vec<StockBoardTag>,
    pub bars: Vec<EnrichedDailyBar>,
    pub cyq: Option<CyqSummary>,
    pub alpha_beta_market: Option<AlphaBetaMetrics>,
    pub alpha_beta_market_120d: Option<AlphaBetaMetrics>,
    pub alpha_beta_board: Option<AlphaBetaMetrics>,
    pub margin: Option<StockMarginSummary>,
    pub major_signals: Vec<DailySignalEvent>,
    pub recent_a_kill_events: Vec<AKillEventRow>,
}

#[derive(Debug, Serialize)]
pub struct ScanRow {
    pub ts_code: String,
    pub symbol: String,
    pub name: Option<String>,
    pub board: String,
    pub close: f64,
    pub ret_1d: Option<f64>,
    pub ret_5d: Option<f64>,
    pub ret_20d: Option<f64>,
    pub ret_20d_pct_rank: Option<f64>,
    pub amount: f64,
    pub vol_ratio_5d: Option<f64>,
    pub turnover_rate: Option<f64>,
    pub float_mv: Option<f64>,
    pub drawdown_from_20d_high: Option<f64>,
    pub streak_limit_up: i32,
    pub above_ma20: Option<bool>,
    pub breakout_20d: Option<bool>,
}

#[derive(Debug, Serialize)]
pub struct ScanResponse {
    pub ok: bool,
    pub trade_date: i32,
    pub sort_by: String,
    pub items: Vec<ScanRow>,
}

const FIXED_NINE_DOMAINS: [(&str, &[&str]); 9] = [
    ("消费", &["880406.TDX", "880372.TDX", "880381.TDX", "880387.TDX", "880424.TDX", "880572.TDX"]),
    ("农业", &["880360.TDX", "880710.TDX", "880626.TDX", "880361.TDX", "880364.TDX"]),
    ("电池", &["880742.TDX", "880730.TDX", "880534.TDX", "880755.TDX"]),
    ("科技", &["880948.TDX", "880669.TDX", "880550.TDX", "880491.TDX", "880703.TDX", "880493.TDX"]),
    ("资源", &["880301.TDX", "880324.TDX", "880335.TDX", "880310.TDX", "880328.TDX", "880535.TDX"]),
    ("金融", &["880471.TDX", "880472.TDX", "880473.TDX", "880474.TDX"]),
    ("医药", &["880400.TDX", "880398.TDX", "880652.TDX", "880402.TDX"]),
    ("军工", &["880507.TDX", "880430.TDX", "880431.TDX", "880528.TDX"]),
    ("电力", &["880305.TDX", "880964.TDX", "880520.TDX", "880753.TDX"]),
];

pub fn query_health(db_path: &Path) -> Result<HealthResponse, String> {
    let con = open_readonly(db_path)?;
    let ver: String = con
        .query_row("SELECT version()", [], |r| r.get(0))
        .map_err(|e| format!("version() failed: {e}"))?;
    let tables_count: i64 = con
        .query_row(
            "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'main' AND table_type = 'BASE TABLE'",
            [],
            |r| r.get(0),
        )
        .map_err(|e| format!("tables count failed: {e}"))?;
    let latest_trade_date: Option<i32> = if table_exists(&con, "daily_bar") {
        con.query_row("SELECT MAX(trade_date) FROM daily_bar", [], |r| r.get(0))
            .unwrap_or(None)
    } else {
        None
    };

    Ok(HealthResponse {
        ok: true,
        engine: "rust-axum-duckdb",
        read_only: true,
        duckdb_version: ver,
        db_path: db_path.display().to_string(),
        latest_trade_date,
        tables_count,
    })
}

fn fetch_overview_series(
    con: &duckdb::Connection,
    eff_date: i32,
    days: i32,
) -> Result<Vec<OverviewPoint>, String> {
    let limit = days.clamp(1, 250);
    let mut stmt = con
        .prepare(
            "SELECT
                mm.trade_date,
                mc.cycle_state,
                mc.cycle_label_cn,
                mm.up_count,
                mm.down_count,
                mm.up_ratio,
                mm.median_ret_1d,
                mm.total_amount,
                mm.limit_up_count,
                mm.limit_down_count,
                mm.first_board_count,
                mm.second_board_count,
                mm.third_plus_board_count,
                mm.max_streak,
                mm.first_to_second_rate,
                mm.second_to_third_rate,
                mm.prev_limit_up_next_ret,
                mm.above_ma20_ratio,
                df.dragon_bearish_index,
                df.dragon_bull_index,
                df.dragon_regime,
                df.dragon_regime_cn,
                df.a_kill_count,
                df.recent_strong_count,
                df.a_kill_avg_dd_5d,
                df.a_kill_worst_dd_5d,
                df.worst_a_kill_ts_code,
                df.worst_a_kill_name,
                df.recent_strong_limit_down_count,
                df.recent_strong_one_word_ld_count,
                df.score_akill_spread,
                df.score_akill_depth,
                df.score_nuclear_ld,
                df.score_relay_loss,
                df.score_streak_freeze,
                mc.rule_reason
            FROM market_metrics_daily mm
            LEFT JOIN market_cycle_daily mc ON mc.trade_date = mm.trade_date
            LEFT JOIN dragon_feedback_daily df ON df.trade_date = mm.trade_date
            WHERE mm.trade_date <= ?
            ORDER BY mm.trade_date DESC
            LIMIT ?",
        )
        .map_err(|e| format!("overview prepare failed: {e}"))?;

    let mut rows: Vec<OverviewPoint> = stmt
        .query_map([eff_date, limit], |r| {
            Ok(OverviewPoint {
                trade_date: r.get(0)?,
                cycle_state: r.get(1)?,
                cycle_label_cn: r.get(2)?,
                up_count: r.get(3)?,
                down_count: r.get(4)?,
                up_ratio: r.get(5)?,
                median_ret_1d: r.get(6)?,
                total_amount: r.get(7)?,
                limit_up_count: r.get(8)?,
                limit_down_count: r.get(9)?,
                first_board_count: r.get(10)?,
                second_board_count: r.get(11)?,
                third_plus_board_count: r.get(12)?,
                max_streak: r.get(13)?,
                first_to_second_rate: r.get(14)?,
                second_to_third_rate: r.get(15)?,
                prev_limit_up_next_ret: r.get(16)?,
                above_ma20_ratio: r.get(17)?,
                loss_effect_index: r.get(18)?,
                profit_effect_index: r.get(19)?,
                loss_regime: r.get(20)?,
                loss_regime_cn: r.get(21)?,
                a_kill_count: r.get(22)?,
                recent_strong_count: r.get(23)?,
                a_kill_avg_dd_5d: r.get(24)?,
                a_kill_worst_dd_5d: r.get(25)?,
                worst_a_kill_ts_code: r.get(26)?,
                worst_a_kill_name: r.get(27)?,
                recent_strong_limit_down_count: r.get(28)?,
                recent_strong_one_word_ld_count: r.get(29)?,
                score_akill_spread: r.get(30)?,
                score_akill_depth: r.get(31)?,
                score_nuclear_ld: r.get(32)?,
                score_relay_loss: r.get(33)?,
                score_streak_freeze: r.get(34)?,
                rule_reason: r.get(35)?,
            })
        })
        .map_err(|e| format!("overview query failed: {e}"))?
        .collect::<Result<Vec<_>, _>>()
        .map_err(|e| format!("overview decode failed: {e}"))?;

    rows.reverse();
    Ok(rows)
}

pub fn query_overview(db_path: &Path, date: Option<&str>, days: i32) -> Result<OverviewResponse, String> {
    let con = open_readonly(db_path)?;
    let eff_date = resolve_date(&con, "market_metrics_daily", date)?;
    let series = fetch_overview_series(&con, eff_date, days)?;

    let mut warnings = Vec::new();
    if let Some(lat) = series.last() {
        if lat.max_streak >= 4 && (lat.second_board_count <= 2 || lat.up_ratio.unwrap_or(1.0) < 0.35) {
            warnings.push("倒三角预警：高标孤立且中位/广度偏弱，严禁判为全面主升".to_string());
        }
        if lat.limit_down_count >= 25 {
            warnings.push(format!("高跌停压力：全市场跌停达 {} 家", lat.limit_down_count));
        }
        if let Some(le) = lat.loss_effect_index {
            if le >= 65.0 {
                let dd_s = lat
                    .a_kill_avg_dd_5d
                    .map(|d| format!("{:.1}%", d * 100.0))
                    .unwrap_or_else(|| "N/A".to_string());
                warnings.push(format!(
                    "重度亏钱效应预警：亏钱效应指数={:.1}（{}），A杀 {} 家，均5日A杀幅度 {}",
                    le,
                    lat.loss_regime_cn.as_deref().unwrap_or(""),
                    lat.a_kill_count.unwrap_or(0),
                    dd_s
                ));
            }
        }
    }

    let latest = series.last().cloned();
    Ok(OverviewResponse {
        ok: true,
        engine: "rust-axum-duckdb",
        as_of_date: eff_date,
        latest,
        structure_warnings: warnings,
        series,
    })
}

pub fn query_loss_effect(
    db_path: &Path,
    date: Option<&str>,
    days: i32,
    top_akill: i32,
    include_empirical: bool,
) -> Result<LossEffectResponse, String> {
    let con = open_readonly(db_path)?;
    let eff_date = resolve_date(&con, "dragon_feedback_daily", date)?;
    let series = fetch_overview_series(&con, eff_date, days)?;

    let ak_limit = top_akill.clamp(1, 100);
    let mut ak_stmt = con
        .prepare(
            "SELECT trade_date, ts_code, symbol, name, board, close, ret_1d, amount,
                    turnover_rate, turnover_sum_5d, dd_from_5d_high, dd_from_10d_high,
                    dd_from_20d_high, hist_max_streak_20d, limit_down_cnt_5d,
                    one_word_ld_cnt_5d, down_limit_streak, is_limit_down_today,
                    is_one_word_ld_today, a_kill_severity
             FROM a_kill_events_daily
             WHERE trade_date = ?
             ORDER BY dd_from_5d_high ASC, amount DESC
             LIMIT ?",
        )
        .map_err(|e| format!("a_kill prepare failed: {e}"))?;

    let top_a_kill_stocks = ak_stmt
        .query_map([eff_date, ak_limit], |r| {
            Ok(AKillEventRow {
                trade_date: r.get(0)?,
                ts_code: r.get(1)?,
                symbol: r.get(2)?,
                name: r.get(3)?,
                board: r.get(4)?,
                close: r.get(5)?,
                ret_1d: r.get(6)?,
                amount: r.get(7)?,
                turnover_rate: r.get(8)?,
                turnover_sum_5d: r.get(9)?,
                dd_from_5d_high: r.get(10)?,
                dd_from_10d_high: r.get(11)?,
                dd_from_20d_high: r.get(12)?,
                hist_max_streak_20d: r.get(13)?,
                limit_down_cnt_5d: r.get(14)?,
                one_word_ld_cnt_5d: r.get(15)?,
                down_limit_streak: r.get(16)?,
                is_limit_down_today: r.get(17)?,
                is_one_word_ld_today: r.get(18)?,
                a_kill_severity: r.get(19)?,
            })
        })
        .map_err(|e| format!("a_kill query failed: {e}"))?
        .collect::<Result<Vec<_>, _>>()
        .map_err(|e| format!("a_kill decode failed: {e}"))?;

    let empirical = if include_empirical {
        let mut emp_stmt = con
            .prepare(
                "WITH idx AS (
                    SELECT trade_date,
                           LEAD(close, 5) OVER (ORDER BY trade_date) / close - 1.0 AS hs300_fwd_5d
                    FROM index_daily WHERE ts_code = '000300.SH'
                ),
                mm AS (
                    SELECT trade_date,
                           LEAD(prev_limit_up_next_ret, 1) OVER (ORDER BY trade_date) AS next_lu_ret,
                           LEAD(first_to_second_rate, 1) OVER (ORDER BY trade_date) AS next_1to2_rate,
                           LEAD(median_ret_1d, 1) OVER (ORDER BY trade_date) AS next_median_ret
                    FROM market_metrics_daily
                )
                SELECT
                    df.dragon_regime,
                    MAX(df.dragon_regime_cn) AS regime_cn,
                    COUNT(*) AS days,
                    CAST(ROUND(AVG(df.dragon_bearish_index), 1) AS DOUBLE) AS avg_loss_idx,
                    CAST(ROUND(AVG(df.a_kill_count), 1) AS DOUBLE) AS avg_akill_cnt,
                    CAST(ROUND(AVG(df.a_kill_avg_dd_5d) * 100, 2) AS DOUBLE) AS avg_dd5d_pct,
                    CAST(ROUND(AVG(mm.next_median_ret) * 100, 3) AS DOUBLE) AS next_med_pct,
                    CAST(ROUND(AVG(mm.next_lu_ret) * 100, 3) AS DOUBLE) AS next_lu_pct,
                    CAST(ROUND(AVG(mm.next_1to2_rate) * 100, 2) AS DOUBLE) AS next_1to2_pct,
                    CAST(ROUND(AVG(idx.hs300_fwd_5d) * 100, 3) AS DOUBLE) AS hs300_5d_pct
                FROM dragon_feedback_daily df
                LEFT JOIN mm ON mm.trade_date = df.trade_date
                LEFT JOIN idx ON idx.trade_date = df.trade_date
                WHERE df.trade_date BETWEEN 20180101 AND ?
                GROUP BY df.dragon_regime
                ORDER BY avg_loss_idx DESC",
            )
            .map_err(|e| format!("empirical prepare failed: {e}"))?;

        let rows = emp_stmt
            .query_map([eff_date], |r| {
                Ok(LossEffectEmpiricalRow {
                    regime: r.get(0)?,
                    regime_cn: r.get(1)?,
                    days: r.get(2)?,
                    avg_loss_effect_idx: r.get(3)?,
                    avg_akill_cnt: r.get(4)?,
                    avg_akill_dd5d_pct: r.get(5)?,
                    next_day_median_ret_pct: r.get(6)?,
                    next_day_lu_premium_pct: r.get(7)?,
                    next_day_1to2_rate_pct: r.get(8)?,
                    hs300_fwd_5d_pct: r.get(9)?,
                })
            })
            .map_err(|e| format!("empirical query failed: {e}"))?
            .collect::<Result<Vec<_>, _>>()
            .map_err(|e| format!("empirical decode failed: {e}"))?;
        Some(rows)
    } else {
        None
    };

    let latest = series.last().cloned();
    Ok(LossEffectResponse {
        ok: true,
        as_of_date: eff_date,
        latest,
        series,
        top_a_kill_stocks,
        empirical_validation_2018_now: empirical,
    })
}

pub fn query_boards(
    db_path: &Path,
    board_type: &str,
    state: &str,
    date: Option<&str>,
    limit: i32,
) -> Result<BoardsResponse, String> {
    let allowed_types = ["industry", "sub_industry", "concept", "style", "region"];
    if !allowed_types.contains(&board_type) {
        return Err(format!("Invalid board_type '{board_type}'"));
    }
    let allowed_states = ["all", "MAIN_LINE", "LAUNCH", "REFLOW", "FADING", "NEUTRAL"];
    if !allowed_states.contains(&state) {
        return Err(format!("Invalid state '{state}'"));
    }

    let con = open_readonly(db_path)?;
    let eff_date = resolve_date(&con, "board_state_daily", date)?;

    let mut dist_stmt = con
        .prepare(
            "SELECT board_state, COUNT(*) FROM board_state_daily
             WHERE trade_date = ? AND board_type = ?
             GROUP BY board_state",
        )
        .map_err(|e| format!("dist prepare failed: {e}"))?;
    let mut state_distribution = BTreeMap::new();
    let dist_iter = dist_stmt
        .query_map(duckdb::params![eff_date, board_type], |r| {
            Ok((r.get::<_, String>(0)?, r.get::<_, i64>(1)?))
        })
        .map_err(|e| format!("dist query failed: {e}"))?;
    for row in dist_iter {
        let (k, v) = row.map_err(|e| format!("dist decode failed: {e}"))?;
        state_distribution.insert(k, v);
    }

    let state_clause = if state == "all" {
        "bs.board_state != 'NEUTRAL'".to_string()
    } else {
        format!("bs.board_state = '{state}'")
    };
    let lim = limit.clamp(1, 200);
    let sql = format!(
        "SELECT
            bs.trade_date, bs.board_id, bs.board_name, bs.board_type, bs.board_state, bs.board_state_cn,
            bs.ret_1d, bs.ret_5d, bs.ret_20d, bs.rs_vs_hs300_5d, bs.pct_rank_5d, bs.rank_change_5d,
            bs.amount_ratio_5d, bs.persistence_5d, bs.up_ratio, bs.limit_up_count,
            bb.leader_ts_code, sb.name AS leader_name, bs.state_reason
         FROM board_state_daily bs
         LEFT JOIN board_breadth_daily bb ON bb.trade_date = bs.trade_date AND bb.board_id = bs.board_id
         LEFT JOIN stock_basic sb ON sb.ts_code = bb.leader_ts_code
         WHERE bs.trade_date = ? AND bs.board_type = ? AND {state_clause}
         ORDER BY
            CASE bs.board_state
                WHEN 'MAIN_LINE' THEN 1
                WHEN 'LAUNCH' THEN 2
                WHEN 'REFLOW' THEN 3
                WHEN 'FADING' THEN 4
                ELSE 5
            END,
            bs.pct_rank_5d DESC NULLS LAST
         LIMIT ?"
    );

    let mut stmt = con.prepare(&sql).map_err(|e| format!("boards prepare failed: {e}"))?;
    let items = stmt
        .query_map(duckdb::params![eff_date, board_type, lim], |r| {
            Ok(BoardStateRow {
                trade_date: r.get(0)?,
                board_id: r.get(1)?,
                board_name: r.get(2)?,
                board_type: r.get(3)?,
                board_state: r.get(4)?,
                board_state_cn: r.get(5)?,
                ret_1d: r.get(6)?,
                ret_5d: r.get(7)?,
                ret_20d: r.get(8)?,
                rs_vs_hs300_5d: r.get(9)?,
                pct_rank_5d: r.get(10)?,
                rank_change_5d: r.get(11)?,
                amount_ratio_5d: r.get(12)?,
                persistence_5d: r.get(13)?,
                up_ratio: r.get(14)?,
                limit_up_count: r.get(15)?,
                leader_ts_code: r.get(16)?,
                leader_name: r.get(17)?,
                state_reason: r.get(18)?,
            })
        })
        .map_err(|e| format!("boards query failed: {e}"))?
        .collect::<Result<Vec<_>, _>>()
        .map_err(|e| format!("boards decode failed: {e}"))?;

    // Fixed 9 mandatory domains
    let all_ids: Vec<&str> = FIXED_NINE_DOMAINS.iter().flat_map(|(_, ids)| ids.iter().copied()).collect();
    let in_list = all_ids.iter().map(|id| format!("'{id}'")).collect::<Vec<_>>().join(",");
    let dom_sql = format!(
        "SELECT
            bs.trade_date, bs.board_id, bs.board_name, bs.board_type, bs.board_state, bs.board_state_cn,
            bs.ret_1d, bs.ret_5d, bs.ret_20d, bs.rs_vs_hs300_5d, bs.pct_rank_5d, bs.rank_change_5d,
            bs.amount_ratio_5d, bs.persistence_5d, bs.up_ratio, bs.limit_up_count,
            bb.leader_ts_code, sb.name AS leader_name, bs.state_reason
         FROM board_state_daily bs
         LEFT JOIN board_breadth_daily bb ON bb.trade_date = bs.trade_date AND bb.board_id = bs.board_id
         LEFT JOIN stock_basic sb ON sb.ts_code = bb.leader_ts_code
         WHERE bs.trade_date = ? AND bs.board_id IN ({in_list})"
    );
    let mut dom_stmt = con.prepare(&dom_sql).map_err(|e| format!("domains prepare failed: {e}"))?;
    let mut by_id: std::collections::HashMap<String, BoardStateRow> = std::collections::HashMap::new();
    let dom_iter = dom_stmt
        .query_map([eff_date], |r| {
            Ok(BoardStateRow {
                trade_date: r.get(0)?,
                board_id: r.get(1)?,
                board_name: r.get(2)?,
                board_type: r.get(3)?,
                board_state: r.get(4)?,
                board_state_cn: r.get(5)?,
                ret_1d: r.get(6)?,
                ret_5d: r.get(7)?,
                ret_20d: r.get(8)?,
                rs_vs_hs300_5d: r.get(9)?,
                pct_rank_5d: r.get(10)?,
                rank_change_5d: r.get(11)?,
                amount_ratio_5d: r.get(12)?,
                persistence_5d: r.get(13)?,
                up_ratio: r.get(14)?,
                limit_up_count: r.get(15)?,
                leader_ts_code: r.get(16)?,
                leader_name: r.get(17)?,
                state_reason: r.get(18)?,
            })
        })
        .map_err(|e| format!("domains query failed: {e}"))?;
    for row in dom_iter {
        let b = row.map_err(|e| format!("domains decode failed: {e}"))?;
        by_id.insert(b.board_id.clone(), b);
    }

    let mut fixed_nine_domains = Vec::with_capacity(9);
    for (domain, ids) in FIXED_NINE_DOMAINS {
        let best_id = ids
            .iter()
            .filter_map(|id| by_id.get(*id))
            .max_by(|a, b| {
                a.ret_5d
                    .unwrap_or(-999.0)
                    .total_cmp(&b.ret_5d.unwrap_or(-999.0))
            })
            .map(|b| b.board_id.clone());
        let lead_board = best_id.and_then(|id| by_id.remove(&id));
        fixed_nine_domains.push(DomainDigest { domain, lead_board });
    }

    Ok(BoardsResponse {
        ok: true,
        trade_date: eff_date,
        board_type: board_type.to_string(),
        state_filter: state.to_string(),
        state_distribution,
        fixed_nine_domains,
        items,
    })
}

pub fn query_leaders(
    db_path: &Path,
    role: &str,
    date: Option<&str>,
    limit: i32,
) -> Result<LeadersResponse, String> {
    let con = open_readonly(db_path)?;
    let eff_date = resolve_date(&con, "leader_candidates_daily", date)?;

    let has_pit: bool = con
        .query_row(
            "SELECT COUNT(*) FROM board_member_snapshot WHERE snapshot_date = ?",
            [eff_date],
            |r| r.get::<_, i64>(0),
        )
        .map(|c| c > 0)
        .unwrap_or(false);

    let mut rc_stmt = con
        .prepare("SELECT leader_role, COUNT(*) FROM leader_candidates_daily WHERE trade_date = ? GROUP BY leader_role")
        .map_err(|e| format!("role_counts prepare failed: {e}"))?;
    let mut role_counts = BTreeMap::new();
    let rc_iter = rc_stmt
        .query_map([eff_date], |r| Ok((r.get::<_, String>(0)?, r.get::<_, i64>(1)?)))
        .map_err(|e| format!("role_counts query failed: {e}"))?;
    for row in rc_iter {
        let (k, v) = row.map_err(|e| format!("role_counts decode failed: {e}"))?;
        role_counts.insert(k, v);
    }

    let role_upper = role.to_uppercase();
    let lim = limit.clamp(1, 200);
    let (sql, use_role) = if role.eq_ignore_ascii_case("all") {
        (
            "SELECT trade_date, ts_code, symbol, name, board, leader_role, role_label_cn, role_rank,
                    close, ret_1d, ret_5d, ret_20d, amount, turnover_rate, turnover_sum_5d, float_mv,
                    streak_limit_up, related_board_name, evidence, risk_flags
             FROM leader_candidates_daily
             WHERE trade_date = ?
             ORDER BY leader_role, role_rank
             LIMIT ?",
            false,
        )
    } else {
        (
            "SELECT trade_date, ts_code, symbol, name, board, leader_role, role_label_cn, role_rank,
                    close, ret_1d, ret_5d, ret_20d, amount, turnover_rate, turnover_sum_5d, float_mv,
                    streak_limit_up, related_board_name, evidence, risk_flags
             FROM leader_candidates_daily
             WHERE trade_date = ? AND leader_role = ?
             ORDER BY role_rank
             LIMIT ?",
            true,
        )
    };

    let map_cand = |r: &duckdb::Row<'_>| -> duckdb::Result<LeaderCandidateRow> {
        Ok(LeaderCandidateRow {
            trade_date: r.get(0)?,
            ts_code: r.get(1)?,
            symbol: r.get(2)?,
            name: r.get(3)?,
            board: r.get(4)?,
            leader_role: r.get(5)?,
            role_label_cn: r.get(6)?,
            role_rank: r.get(7)?,
            close: r.get(8)?,
            ret_1d: r.get(9)?,
            ret_5d: r.get(10)?,
            ret_20d: r.get(11)?,
            amount: r.get(12)?,
            turnover_rate: r.get(13)?,
            turnover_sum_5d: r.get(14)?,
            float_mv: r.get(15)?,
            streak_limit_up: r.get(16)?,
            related_board_name: r.get(17)?,
            evidence: r.get(18)?,
            risk_flags: r.get(19)?,
        })
    };

    let mut stmt = con.prepare(sql).map_err(|e| format!("leaders prepare failed: {e}"))?;
    let candidates = if use_role {
        stmt.query_map(duckdb::params![eff_date, role_upper, lim], map_cand)
            .map_err(|e| format!("leaders query failed: {e}"))?
            .collect::<Result<Vec<_>, _>>()
            .map_err(|e| format!("leaders decode failed: {e}"))?
    } else {
        stmt.query_map(duckdb::params![eff_date, lim], map_cand)
            .map_err(|e| format!("leaders query failed: {e}"))?
            .collect::<Result<Vec<_>, _>>()
            .map_err(|e| format!("leaders decode failed: {e}"))?
    };

    let mut lad_stmt = con
        .prepare(
            "SELECT ts_code, symbol, name, board, close, pct_chg, amount, turnover_rate,
                    streak_count, prev_streak_count, promoted, first_limit_time, break_count, seal_amount
             FROM limit_ladder_daily
             WHERE trade_date = ? AND COALESCE(is_st_observed, FALSE) = FALSE
             ORDER BY streak_count DESC, amount DESC
             LIMIT 60",
        )
        .map_err(|e| format!("ladder prepare failed: {e}"))?;
    let ladder = lad_stmt
        .query_map([eff_date], |r| {
            Ok(LadderRow {
                ts_code: r.get(0)?,
                symbol: r.get(1)?,
                name: r.get(2)?,
                board: r.get(3)?,
                close: r.get(4)?,
                pct_chg: r.get(5)?,
                amount: r.get(6)?,
                turnover_rate: r.get(7)?,
                streak_count: r.get(8)?,
                prev_streak_count: r.get(9)?,
                promoted: r.get(10)?,
                first_limit_time: r.get(11)?,
                break_count: r.get(12)?,
                seal_amount: r.get(13)?,
            })
        })
        .map_err(|e| format!("ladder query failed: {e}"))?
        .collect::<Result<Vec<_>, _>>()
        .map_err(|e| format!("ladder decode failed: {e}"))?;

    Ok(LeadersResponse {
        ok: true,
        trade_date: eff_date,
        has_pit_board_snapshot: has_pit,
        role_counts,
        candidates,
        ladder,
    })
}

pub fn query_stock(db_path: &Path, query: &str, days: i32) -> Result<StockDetailResponse, String> {
    let q = query.trim();
    if q.is_empty() {
        return Err("Empty stock query".to_string());
    }
    let con = open_readonly(db_path)?;
    let q_upper = q.to_uppercase();
    let sym_padded = if q.chars().all(|c| c.is_ascii_digit()) && q.len() <= 6 {
        format!("{:0>6}", q)
    } else {
        q_upper.split('.').next().unwrap_or(&q_upper).to_string()
    };

    let stock: StockMaster = con
        .query_row(
            "SELECT ts_code, symbol, name, market, board, COALESCE(is_st, FALSE), COALESCE(list_status, 'L')
             FROM stock_basic
             WHERE ts_code = ? OR symbol = ? OR name = ? OR name LIKE ?
             ORDER BY CASE WHEN ts_code = ? OR symbol = ? OR name = ? THEN 0 ELSE 1 END, ts_code
             LIMIT 1",
            duckdb::params![q_upper, sym_padded, q, format!("%{q}%"), q_upper, sym_padded, q],
            |r| {
                Ok(StockMaster {
                    ts_code: r.get(0)?,
                    symbol: r.get(1)?,
                    name: r.get(2)?,
                    market: r.get(3)?,
                    board: r.get(4)?,
                    is_st: r.get(5)?,
                    list_status: r.get(6)?,
                })
            },
        )
        .map_err(|_| format!("未找到股票：{q}"))?;

    let mut b_stmt = con
        .prepare(
            "WITH ls AS (SELECT MAX(snapshot_date) AS dt FROM board_member_snapshot)
             SELECT bm.board_id, bb.name, bb.board_type, bm.snapshot_date
             FROM board_member_snapshot bm
             JOIN ls ON bm.snapshot_date = ls.dt
             LEFT JOIN board_basic bb ON bb.board_id = bm.board_id
             WHERE bm.ts_code = ?
             ORDER BY bb.board_type, bm.board_id
             LIMIT 30",
        )
        .map_err(|e| format!("stock boards prepare failed: {e}"))?;
    let boards = b_stmt
        .query_map([&stock.ts_code], |r| {
            Ok(StockBoardTag {
                board_id: r.get(0)?,
                name: r.get(1)?,
                board_type: r.get(2)?,
                snapshot_date: r.get(3)?,
            })
        })
        .map_err(|e| format!("stock boards query failed: {e}"))?
        .collect::<Result<Vec<_>, _>>()
        .map_err(|e| format!("stock boards decode failed: {e}"))?;

    let lim = days.clamp(20, 360);
    // Pull extra warm-up bars so MA60/MACD/RSI/CYQ (160d) are completely warmed up in QFQ continuous scale
    let fetch_lim = (lim + 160).max(220);
    let mut bar_stmt = con
        .prepare(
            "WITH latest_adj AS (
                SELECT COALESCE(
                    (SELECT hfq_factor FROM adj_factor WHERE ts_code = ? ORDER BY trade_date DESC LIMIT 1),
                    1.0
                ) AS last_hfq
             )
             SELECT d.trade_date,
                    d.open * COALESCE(a.hfq_factor, 1.0) / NULLIF(la.last_hfq, 0) AS qfq_open,
                    d.high * COALESCE(a.hfq_factor, 1.0) / NULLIF(la.last_hfq, 0) AS qfq_high,
                    d.low * COALESCE(a.hfq_factor, 1.0) / NULLIF(la.last_hfq, 0) AS qfq_low,
                    d.close * COALESCE(a.hfq_factor, 1.0) / NULLIF(la.last_hfq, 0) AS qfq_close,
                    d.amount, d.volume,
                    sf.ret_1d, sf.ret_5d, sf.ret_20d,
                    sf.turnover_rate, sf.float_mv, sf.drawdown_from_20d_high, sf.vol_ratio_5d,
                    COALESCE(sf.streak_limit_up, 0), COALESCE(sf.is_limit_up, FALSE),
                    COALESCE(sf.is_limit_down, FALSE), COALESCE(sf.breakout_20d, FALSE)
             FROM daily_bar d
             CROSS JOIN latest_adj la
             LEFT JOIN adj_factor a ON a.trade_date = d.trade_date AND a.ts_code = d.ts_code
             LEFT JOIN stock_factors_daily sf ON sf.trade_date = d.trade_date AND sf.ts_code = d.ts_code
             WHERE d.ts_code = ?
             ORDER BY d.trade_date DESC
             LIMIT ?",
        )
        .map_err(|e| format!("stock bars prepare failed: {e}"))?;
    let mut raw_bars = bar_stmt
        .query_map(duckdb::params![&stock.ts_code, &stock.ts_code, fetch_lim], |r| {
            Ok(RawDailyBar {
                trade_date: r.get(0)?,
                open: r.get(1)?,
                high: r.get(2)?,
                low: r.get(3)?,
                close: r.get(4)?,
                amount: r.get(5)?,
                volume: r.get(6)?,
                ret_1d: r.get(7)?,
                ret_5d: r.get(8)?,
                ret_20d: r.get(9)?,
                turnover_rate: r.get(10)?,
                float_mv: r.get(11)?,
                drawdown_from_20d_high: r.get(12)?,
                vol_ratio_5d: r.get(13)?,
                streak_limit_up: r.get(14)?,
                is_limit_up: r.get(15)?,
                is_limit_down: r.get(16)?,
                breakout_20d: r.get(17)?,
            })
        })
        .map_err(|e| format!("stock bars query failed: {e}"))?
        .collect::<Result<Vec<_>, _>>()
        .map_err(|e| format!("stock bars decode failed: {e}"))?;
    raw_bars.reverse();
    let (bars, cyq) = compute_daily_technicals_and_cyq(&raw_bars, lim as usize);

    // 1. Compute daily return series from QFQ raw_bars for CAPM Alpha/Beta attribution
    let mut stock_rets: Vec<(i32, f64)> = Vec::with_capacity(raw_bars.len());
    for i in 1..raw_bars.len() {
        let p0 = raw_bars[i - 1].close;
        let p1 = raw_bars[i].close;
        if p0 > 0.0 && p1 > 0.0 {
            stock_rets.push((raw_bars[i].trade_date, p1 / p0 - 1.0));
        }
    }

    // Load CSI 300 benchmark returns from index_daily
    let min_dt = raw_bars.first().map(|b| b.trade_date).unwrap_or(20200101);
    let mut bench_rets: HashMap<i32, f64> = HashMap::new();
    if table_exists(&con, "index_daily") {
        if let Ok(mut idx_stmt) = con.prepare(
            "SELECT trade_date, close
             FROM index_daily
             WHERE ts_code = '000300.SH' AND trade_date >= ?
             ORDER BY trade_date ASC",
        ) {
            if let Ok(iter) = idx_stmt.query_map([min_dt], |r| {
                Ok((r.get::<_, i32>(0)?, r.get::<_, f64>(1)?))
            }) {
                let idx_bars: Vec<(i32, f64)> = iter.flatten().collect();
                for w in idx_bars.windows(2) {
                    if w[0].1 > 0.0 {
                        bench_rets.insert(w[1].0, w[1].1 / w[0].1 - 1.0);
                    }
                }
            }
        }
    }
    let alpha_beta_market = compute_capm_alpha_beta(&stock_rets, &bench_rets, "000300.SH", "沪深300", 60);
    let alpha_beta_market_120d = compute_capm_alpha_beta(&stock_rets, &bench_rets, "000300.SH", "沪深300", 120);

    // Primary industry/concept board CAPM + Lead-Lag attribution
    let primary_board = boards
        .iter()
        .find(|b| b.board_type.as_deref() == Some("industry"))
        .or_else(|| boards.iter().find(|b| b.board_type.as_deref() == Some("sub_industry")))
        .or_else(|| boards.first());
    let alpha_beta_board = if let Some(pb) = primary_board {
        let sym_key = pb.board_id.split('.').next().unwrap_or(&pb.board_id);
        let mut b_rets: HashMap<i32, f64> = HashMap::new();
        if let Ok(mut bs) = con.prepare(
            "SELECT trade_date, close
             FROM board_daily
             WHERE symbol = ? AND trade_date >= ?
             ORDER BY trade_date ASC",
        ) {
            if let Ok(iter) = bs.query_map(duckdb::params![sym_key, min_dt], |r| {
                Ok((r.get::<_, i32>(0)?, r.get::<_, f64>(1)?))
            }) {
                let b_bars: Vec<(i32, f64)> = iter.flatten().collect();
                for w in b_bars.windows(2) {
                    if w[0].1 > 0.0 {
                        b_rets.insert(w[1].0, w[1].1 / w[0].1 - 1.0);
                    }
                }
            }
        }
        let b_name = pb.name.as_deref().unwrap_or(&pb.board_id);
        compute_capm_alpha_beta(&stock_rets, &b_rets, &pb.board_id, b_name, 60)
    } else {
        None
    };

    // 2. Non-repainting daily divergences & major structural signals
    let mut major_signals = detect_daily_divergences_and_major_signals(&bars, cyq.as_ref());

    // 3. Individual stock margin financing snapshot (from margin_stock_daily)
    let margin = if table_exists(&con, "margin_stock_daily") {
        con.prepare(
            "SELECT trade_date, margin_balance, margin_buy, margin_net_buy, short_balance
             FROM margin_stock_daily
             WHERE ts_code = ?
             ORDER BY trade_date DESC
             LIMIT 6",
        )
        .ok()
        .and_then(|mut ms| {
            let rows: Vec<(i32, Option<f64>, Option<f64>, Option<f64>, Option<f64>)> = ms
                .query_map([&stock.ts_code], |r| {
                    Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?, r.get(4)?))
                })
                .ok()?
                .flatten()
                .collect();
            let first = rows.first()?;
            let mb = first.1?;
            let mb_yi = (mb / 1e8 * 100.0).round() / 100.0;
            let buy_yi = (first.2.unwrap_or(0.0) / 1e8 * 100.0).round() / 100.0;
            let net_1d_yi = first.3.map(|v| (v / 1e8 * 1000.0).round() / 1000.0);
            let net_5d_yi = if rows.len() >= 2 {
                rows.last()
                    .and_then(|oldest| oldest.1)
                    .map(|old_mb| ((mb - old_mb) / 1e8 * 1000.0).round() / 1000.0)
            } else {
                None
            };
            let sb_yi = first.4.map(|v| (v / 1e8 * 1000.0).round() / 1000.0);

            let last_bar = bars.last();
            let margin_to_float_mv_pct = last_bar
                .and_then(|b| b.float_mv)
                .filter(|&fm| fm > 0.0)
                .map(|fm| ((mb / fm) * 10000.0).round() / 100.0);
            let margin_buy_to_amount_pct = last_bar
                .filter(|b| b.amount > 0.0)
                .map(|b| ((first.2.unwrap_or(0.0) / b.amount) * 10000.0).round() / 100.0);

            let crowding_label = if margin_to_float_mv_pct.map(|p| p >= 8.0).unwrap_or(false)
                || margin_buy_to_amount_pct.map(|p| p >= 18.0).unwrap_or(false)
            {
                "高杠杆极度拥挤"
            } else if margin_to_float_mv_pct.map(|p| p >= 5.0).unwrap_or(false)
                || margin_buy_to_amount_pct.map(|p| p >= 12.0).unwrap_or(false)
            {
                "杠杆占比偏高"
            } else {
                "杠杆水平正常"
            };

            let ret_5d = last_bar.and_then(|b| b.ret_5d).unwrap_or(0.0);
            let below_ma20 = last_bar
                .and_then(|b| b.ma20.map(|m| b.close < m))
                .unwrap_or(false);
            let trap_warning = if net_5d_yi.map(|n5| n5 > 0.05).unwrap_or(false)
                && ret_5d <= -0.07
                && below_ma20
            {
                Some(format!(
                    "近5日融资余额逆势净增 {:+.2}亿 但股价跌 {:.1}% 且跌破MA20，存在融资盘深套踩踏风险",
                    net_5d_yi.unwrap_or(0.0),
                    ret_5d * 100.0
                ))
            } else if margin_to_float_mv_pct.map(|p| p >= 8.0).unwrap_or(false) && ret_5d <= -0.05 {
                Some(format!(
                    "融资余额占流通市值达 {:.2}% 且近期走弱({:.1}%)，高杠杆拥挤需防多杀多",
                    margin_to_float_mv_pct.unwrap_or(0.0),
                    ret_5d * 100.0
                ))
            } else {
                None
            };

            if let (Some(warn_txt), Some(lb)) = (trap_warning.as_ref(), last_bar) {
                major_signals.push(DailySignalEvent {
                    trade_date: lb.trade_date,
                    price: lb.close,
                    code: "MARGIN_TRAP_WARN",
                    short_tag: "融警",
                    title: "融资盘深套/高杠杆警告",
                    severity: "critical",
                    category: "MARGIN",
                    detail: warn_txt.clone(),
                });
            }

            Some(StockMarginSummary {
                as_of_date: first.0,
                margin_balance_yi: mb_yi,
                margin_buy_yi: buy_yi,
                margin_net_buy_1d_yi: net_1d_yi,
                margin_net_buy_5d_yi: net_5d_yi,
                short_balance_yi: sb_yi,
                margin_to_float_mv_pct,
                margin_buy_to_amount_pct,
                crowding_label,
                trap_warning,
            })
        })
    } else {
        None
    };

    let mut ak_stmt = con
        .prepare(
            "SELECT trade_date, ts_code, symbol, name, board, close, ret_1d, amount,
                    turnover_rate, turnover_sum_5d, dd_from_5d_high, dd_from_10d_high,
                    dd_from_20d_high, hist_max_streak_20d, limit_down_cnt_5d,
                    one_word_ld_cnt_5d, down_limit_streak, is_limit_down_today,
                    is_one_word_ld_today, a_kill_severity
             FROM a_kill_events_daily
             WHERE ts_code = ?
             ORDER BY trade_date DESC
             LIMIT 10",
        )
        .map_err(|e| format!("stock akill prepare failed: {e}"))?;
    let recent_a_kill_events = ak_stmt
        .query_map([&stock.ts_code], |r| {
            Ok(AKillEventRow {
                trade_date: r.get(0)?,
                ts_code: r.get(1)?,
                symbol: r.get(2)?,
                name: r.get(3)?,
                board: r.get(4)?,
                close: r.get(5)?,
                ret_1d: r.get(6)?,
                amount: r.get(7)?,
                turnover_rate: r.get(8)?,
                turnover_sum_5d: r.get(9)?,
                dd_from_5d_high: r.get(10)?,
                dd_from_10d_high: r.get(11)?,
                dd_from_20d_high: r.get(12)?,
                hist_max_streak_20d: r.get(13)?,
                limit_down_cnt_5d: r.get(14)?,
                one_word_ld_cnt_5d: r.get(15)?,
                down_limit_streak: r.get(16)?,
                is_limit_down_today: r.get(17)?,
                is_one_word_ld_today: r.get(18)?,
                a_kill_severity: r.get(19)?,
            })
        })
        .map_err(|e| format!("stock akill query failed: {e}"))?
        .collect::<Result<Vec<_>, _>>()
        .map_err(|e| format!("stock akill decode failed: {e}"))?;

    Ok(StockDetailResponse {
        ok: true,
        stock,
        boards,
        bars,
        cyq,
        alpha_beta_market,
        alpha_beta_market_120d,
        alpha_beta_board,
        margin,
        major_signals,
        recent_a_kill_events,
    })
}

#[derive(Debug, Clone, Serialize)]
pub struct DailyContextLevels {
    pub as_of_trade_date: i32,
    pub prev_close: f64,
    pub ma5: Option<f64>,
    pub ma20: Option<f64>,
    pub ma60: Option<f64>,
    pub boll_upper: Option<f64>,
    pub boll_lower: Option<f64>,
    pub cyq_poc: Option<f64>,
    pub cyq_upper_resistance: Option<f64>,
    pub cyq_avg_cost: Option<f64>,
    pub cyq_winner_pct: Option<f64>,
}

/// Load strictly causal pre-open daily reference levels (trade_date < intraday_trade_date)
/// so intraday strategy signals never suffer from same-day daily-bar lookahead.
pub fn query_stock_daily_context_before(
    db_path: &Path,
    ts_code: &str,
    before_trade_date: Option<i32>,
) -> Option<DailyContextLevels> {
    let con = open_readonly(db_path).ok()?;
    let cutoff = before_trade_date.unwrap_or(99991231);
    let mut stmt = con
        .prepare(
            "WITH latest_adj AS (
                SELECT COALESCE(
                    (SELECT hfq_factor FROM adj_factor WHERE ts_code = ? AND trade_date < ? ORDER BY trade_date DESC LIMIT 1),
                    1.0
                ) AS last_hfq
             )
             SELECT d.trade_date,
                    d.open * COALESCE(a.hfq_factor, 1.0) / NULLIF(la.last_hfq, 0),
                    d.high * COALESCE(a.hfq_factor, 1.0) / NULLIF(la.last_hfq, 0),
                    d.low * COALESCE(a.hfq_factor, 1.0) / NULLIF(la.last_hfq, 0),
                    d.close * COALESCE(a.hfq_factor, 1.0) / NULLIF(la.last_hfq, 0),
                    d.amount, d.volume,
                    sf.ret_1d, sf.ret_5d, sf.ret_20d,
                    sf.turnover_rate, sf.float_mv, sf.drawdown_from_20d_high, sf.vol_ratio_5d,
                    COALESCE(sf.streak_limit_up, 0), COALESCE(sf.is_limit_up, FALSE),
                    COALESCE(sf.is_limit_down, FALSE), COALESCE(sf.breakout_20d, FALSE)
             FROM daily_bar d
             CROSS JOIN latest_adj la
             LEFT JOIN adj_factor a ON a.trade_date = d.trade_date AND a.ts_code = d.ts_code
             LEFT JOIN stock_factors_daily sf ON sf.trade_date = d.trade_date AND sf.ts_code = d.ts_code
             WHERE d.ts_code = ? AND d.trade_date < ?
             ORDER BY d.trade_date DESC
             LIMIT 180",
        )
        .ok()?;

    let mut raw_bars = stmt
        .query_map(duckdb::params![ts_code, cutoff, ts_code, cutoff], |r| {
            Ok(RawDailyBar {
                trade_date: r.get(0)?,
                open: r.get(1)?,
                high: r.get(2)?,
                low: r.get(3)?,
                close: r.get(4)?,
                amount: r.get(5)?,
                volume: r.get(6)?,
                ret_1d: r.get(7)?,
                ret_5d: r.get(8)?,
                ret_20d: r.get(9)?,
                turnover_rate: r.get(10)?,
                float_mv: r.get(11)?,
                drawdown_from_20d_high: r.get(12)?,
                vol_ratio_5d: r.get(13)?,
                streak_limit_up: r.get(14)?,
                is_limit_up: r.get(15)?,
                is_limit_down: r.get(16)?,
                breakout_20d: r.get(17)?,
            })
        })
        .ok()?
        .collect::<Result<Vec<_>, _>>()
        .ok()?;
    if raw_bars.len() < 10 {
        return None;
    }
    raw_bars.reverse();
    let (bars, cyq) = compute_daily_technicals_and_cyq(&raw_bars, 20);
    let last = bars.last()?;
    Some(DailyContextLevels {
        as_of_trade_date: last.trade_date,
        prev_close: last.close,
        ma5: last.ma5,
        ma20: last.ma20,
        ma60: last.ma60,
        boll_upper: last.boll_upper,
        boll_lower: last.boll_lower,
        cyq_poc: cyq.as_ref().map(|c| c.poc_price),
        cyq_upper_resistance: cyq.as_ref().and_then(|c| c.upper_resistance_peak),
        cyq_avg_cost: cyq.as_ref().map(|c| c.avg_cost),
        cyq_winner_pct: cyq.as_ref().map(|c| c.winner_ratio_pct),
    })
}

pub fn query_scan(
    db_path: &Path,
    date: Option<&str>,
    board: &str,
    sort_by: &str,
    min_amount: f64,
    above_ma20: bool,
    limit: i32,
) -> Result<ScanResponse, String> {
    let order_col = match sort_by {
        "ret_1d" => "sf.ret_1d DESC NULLS LAST",
        "ret_5d" => "sf.ret_5d DESC NULLS LAST",
        "ret_20d" => "sf.ret_20d DESC NULLS LAST",
        "amount" => "sf.amount DESC NULLS LAST",
        "vol_ratio_5d" => "sf.vol_ratio_5d DESC NULLS LAST",
        "turnover_rate" => "sf.turnover_rate DESC NULLS LAST",
        "streak" => "sf.streak_limit_up DESC, sf.amount DESC",
        _ => return Err(format!("Unsupported sort_by '{sort_by}'")),
    };
    let board_clause = match board {
        "all" => "",
        "SH_MAIN" => "AND sf.board = 'SH_MAIN'",
        "SZ_MAIN" => "AND sf.board = 'SZ_MAIN'",
        "CHINEXT" => "AND sf.board = 'CHINEXT'",
        _ => return Err(format!("Unsupported board '{board}'")),
    };
    let ma20_clause = if above_ma20 { "AND sf.above_ma20 = TRUE" } else { "" };

    let con = open_readonly(db_path)?;
    let eff_date = resolve_date(&con, "stock_factors_daily", date)?;
    let lim = limit.clamp(1, 200);
    let sql = format!(
        "SELECT sf.ts_code, sf.symbol, sb.name, sf.board, sf.close,
                sf.ret_1d, sf.ret_5d, sf.ret_20d, sf.ret_20d_pct_rank,
                sf.amount, sf.vol_ratio_5d, sf.turnover_rate, sf.float_mv,
                sf.drawdown_from_20d_high, COALESCE(sf.streak_limit_up, 0),
                sf.above_ma20, sf.breakout_20d
         FROM stock_factors_daily sf
         LEFT JOIN stock_basic sb ON sb.ts_code = sf.ts_code
         LEFT JOIN stock_status_snapshot ss ON ss.ts_code = sf.ts_code AND ss.snapshot_date = sf.trade_date
         WHERE sf.trade_date = ?
           AND COALESCE(ss.is_st, sb.is_st, FALSE) = FALSE
           AND sf.amount >= ?
           {board_clause}
           {ma20_clause}
         ORDER BY {order_col}
         LIMIT ?"
    );

    let mut stmt = con.prepare(&sql).map_err(|e| format!("scan prepare failed: {e}"))?;
    let items = stmt
        .query_map(duckdb::params![eff_date, min_amount, lim], |r| {
            Ok(ScanRow {
                ts_code: r.get(0)?,
                symbol: r.get(1)?,
                name: r.get(2)?,
                board: r.get(3)?,
                close: r.get(4)?,
                ret_1d: r.get(5)?,
                ret_5d: r.get(6)?,
                ret_20d: r.get(7)?,
                ret_20d_pct_rank: r.get(8)?,
                amount: r.get(9)?,
                vol_ratio_5d: r.get(10)?,
                turnover_rate: r.get(11)?,
                float_mv: r.get(12)?,
                drawdown_from_20d_high: r.get(13)?,
                streak_limit_up: r.get(14)?,
                above_ma20: r.get(15)?,
                breakout_20d: r.get(16)?,
            })
        })
        .map_err(|e| format!("scan query failed: {e}"))?
        .collect::<Result<Vec<_>, _>>()
        .map_err(|e| format!("scan decode failed: {e}"))?;

    Ok(ScanResponse {
        ok: true,
        trade_date: eff_date,
        sort_by: sort_by.to_string(),
        items,
    })
}
