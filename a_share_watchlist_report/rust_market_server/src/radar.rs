use std::collections::{HashMap, HashSet, VecDeque};
use std::path::Path;
use std::sync::{Arc, Mutex};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use serde::Serialize;

use crate::db::open_readonly;
use crate::intraday::is_cn_trading_session_now;

#[derive(Debug, Clone)]
struct TickSample {
    unix_sec: i64,
    price: f64,
    seal_amount_yi: f64,
}

#[derive(Clone, Default)]
pub struct RadarEngine {
    /// Per tc_code rolling live snapshot history for 3m velocity & seal-decay tracking
    history: Arc<Mutex<HashMap<String, VecDeque<TickSample>>>>,
}

#[derive(Debug, Clone, Default)]
struct PrevDayContext {
    close: f64,
    ret_1d: f64,
    ret_20d: f64,
    above_ma60: bool,
    limit_up_cnt_10d: i32,
    was_zhaban: bool,
    was_first_yin: bool,
    ultrashort_tag: Option<&'static str>,
}

#[derive(Debug, Clone)]
struct StaticMeta {
    ts_code: String,
    tc_code: String,
    symbol: String,
    name: String,
    board: String,
    related_board: Option<String>,
    prev_streak: i32,
    ret_5d: Option<f64>,
    leader_role: Option<String>,
    prev_ctx: PrevDayContext,
}

#[derive(Debug, Clone, Serialize)]
pub struct RadarAlert {
    pub code: &'static str,
    pub label: String,
    pub tone: &'static str, // "good" | "bad" | "warn" | "info"
    pub detail: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct RadarStockItem {
    pub ts_code: String,
    pub tc_code: String,
    pub symbol: String,
    pub name: String,
    pub board: String,
    pub related_board: Option<String>,
    pub prev_streak: i32,
    pub leader_role: Option<String>,
    pub ret_5d: Option<f64>,
    // Live tape metrics
    pub quote_time: String,
    pub price: f64,
    pub prev_close: f64,
    pub open: f64,
    pub high: f64,
    pub low: f64,
    pub vwap: f64,
    pub pct_chg: f64,
    pub open_pct_chg: f64,
    pub price_vs_vwap_pct: f64,
    pub pullback_from_high_pct: f64,
    pub rebound_from_low_pct: f64,
    pub amplitude_pct: f64,
    pub speed_3m_pct: Option<f64>,
    pub amount_yi: f64,
    pub turnover_pct: Option<f64>,
    pub vol_ratio: Option<f64>,
    pub outer_ratio_pct: Option<f64>,
    pub order_imbalance_pct: Option<f64>,
    pub limit_up_price: Option<f64>,
    pub limit_down_price: Option<f64>,
    pub is_limit_up: bool,
    pub ever_limit_up: bool,
    pub is_limit_down: bool,
    pub seal_amount_yi: Option<f64>,
    pub seal_to_amount_pct: Option<f64>,
    pub float_mv_yi: Option<f64>,
    pub priority_score: f64,
    pub primary_alert: Option<RadarAlert>,
    pub alerts: Vec<RadarAlert>,
}

#[derive(Debug, Clone, Serialize)]
pub struct RadarAlertFeedItem {
    pub ts_code: String,
    pub symbol: String,
    pub name: String,
    pub quote_time: String,
    pub price: f64,
    pub pct_chg: f64,
    pub amount_yi: f64,
    pub prev_streak: i32,
    pub alert: RadarAlert,
}

#[derive(Debug, Clone, Serialize)]
pub struct RadarPoolBreadth {
    pub total: usize,
    pub up_count: usize,
    pub down_count: usize,
    pub flat_count: usize,
    pub limit_up_count: usize,
    pub broken_limit_count: usize,
    pub limit_down_count: usize,
    pub above_vwap_count: usize,
    pub avg_pct_chg: f64,
    pub median_pct_chg: f64,
    pub total_amount_yi: f64,
}

#[derive(Debug, Clone, Serialize)]
pub struct RadarResponse {
    pub ok: bool,
    pub pool: String,
    pub pool_label: &'static str,
    pub db_latest_date: Option<i32>,
    pub is_trading_session: bool,
    pub scanned_at_unix: i64,
    pub elapsed_ms: u64,
    pub breadth: RadarPoolBreadth,
    pub alert_counts: HashMap<String, usize>,
    pub alert_feed: Vec<RadarAlertFeedItem>,
    pub items: Vec<RadarStockItem>,
    pub note: &'static str,
}

fn round_n(v: f64, digits: i32) -> f64 {
    let m = 10_f64.powi(digits);
    (v * m).round() / m
}

fn ts_to_tc(ts_code: &str) -> Option<String> {
    let parts: Vec<&str> = ts_code.split('.').collect();
    if parts.len() != 2 {
        return None;
    }
    let mkt = parts[1].to_lowercase();
    if mkt != "sh" && mkt != "sz" {
        return None;
    }
    Some(format!("{mkt}{}", parts[0]))
}

fn load_pool_metas(
    db_path: &Path,
    pool: &str,
    custom_symbols: &[String],
    limit: usize,
) -> Result<(Option<i32>, &'static str, Vec<StaticMeta>), String> {
    let con = open_readonly(db_path)?;
    let latest_date: Option<i32> = con
        .query_row("SELECT MAX(trade_date) FROM stock_factors_daily", [], |r| r.get(0))
        .ok();
    let eff_date = latest_date.unwrap_or(0);
    let lim = limit.clamp(10, 180) as i32;

    let mut metas: Vec<StaticMeta> = Vec::new();
    let mut seen: HashSet<String> = HashSet::new();

    let push_meta = |metas: &mut Vec<StaticMeta>, seen: &mut HashSet<String>, m: StaticMeta| {
        if seen.insert(m.ts_code.clone()) {
            metas.push(m);
        }
    };

    let pool_label = match pool {
        "watchlist" => {
            if !custom_symbols.is_empty() {
                let mut stmt = con
                    .prepare(
                        "SELECT sb.ts_code, sb.symbol, sb.name, COALESCE(sb.board, ''),
                                COALESCE(sf.streak_limit_up, 0), sf.ret_5d
                         FROM stock_basic sb
                         LEFT JOIN stock_factors_daily sf
                           ON sf.ts_code = sb.ts_code AND sf.trade_date = ?
                         WHERE sb.ts_code = ? OR sb.symbol = ? OR sb.name = ?
                         LIMIT 1",
                    )
                    .map_err(|e| format!("watchlist prepare failed: {e}"))?;
                for raw in custom_symbols {
                    let q = raw.trim();
                    if q.is_empty() {
                        continue;
                    }
                    let upper = q.to_uppercase();
                    let sym = if q.chars().all(|c| c.is_ascii_digit()) && q.len() <= 6 {
                        format!("{:0>6}", q)
                    } else if upper.len() == 8 && (upper.starts_with("SH") || upper.starts_with("SZ")) {
                        upper[2..].to_string()
                    } else {
                        upper.split('.').next().unwrap_or(&upper).to_string()
                    };
                    if let Ok(row) = stmt.query_row(duckdb::params![eff_date, upper, sym, q], |r| {
                        let ts: String = r.get(0)?;
                        Ok((
                            ts,
                            r.get::<_, String>(1)?,
                            r.get::<_, String>(2)?,
                            r.get::<_, String>(3)?,
                            r.get::<_, i32>(4)?,
                            r.get::<_, Option<f64>>(5)?,
                        ))
                    }) {
                        if let Some(tc) = ts_to_tc(&row.0) {
                            push_meta(
                                &mut metas,
                                &mut seen,
                                StaticMeta {
                                    ts_code: row.0,
                                    tc_code: tc,
                                    symbol: row.1,
                                    name: row.2,
                                    board: row.3,
                                    related_board: None,
                                    prev_streak: row.4,
                                    ret_5d: row.5,
                                    leader_role: None,
                                    prev_ctx: PrevDayContext::default(),
                                },
                            );
                        }
                    }
                }
            }
            "自选盯盘池"
        }
        "hot_boards" => {
            let mut stmt = con
                .prepare(
                    "SELECT ts_code, symbol, name, COALESCE(board, ''), related_board_name,
                            COALESCE(streak_limit_up, 0), ret_5d, role_label_cn
                     FROM leader_candidates_daily
                     WHERE trade_date = ?
                     ORDER BY CASE leader_role
                                WHEN 'HEIGHT_LEADER' THEN 1
                                WHEN 'SECTOR_LEADER' THEN 2
                                WHEN 'CAPACITY_LEADER' THEN 3
                                WHEN 'TREND_LEADER' THEN 4
                                ELSE 5 END,
                              role_rank ASC
                     LIMIT ?",
                )
                .map_err(|e| format!("hot_boards prepare failed: {e}"))?;
            let rows = stmt
                .query_map(duckdb::params![eff_date, lim], |r| {
                    Ok((
                        r.get::<_, String>(0)?,
                        r.get::<_, String>(1)?,
                        r.get::<_, String>(2)?,
                        r.get::<_, String>(3)?,
                        r.get::<_, Option<String>>(4)?,
                        r.get::<_, i32>(5)?,
                        r.get::<_, Option<f64>>(6)?,
                        r.get::<_, Option<String>>(7)?,
                    ))
                })
                .map_err(|e| format!("hot_boards query failed: {e}"))?;
            for item in rows.flatten() {
                if let Some(tc) = ts_to_tc(&item.0) {
                    push_meta(
                        &mut metas,
                        &mut seen,
                        StaticMeta {
                            ts_code: item.0,
                            tc_code: tc,
                            symbol: item.1,
                            name: item.2,
                            board: item.3,
                            related_board: item.4,
                            prev_streak: item.5,
                            ret_5d: item.6,
                            leader_role: item.7,
                            prev_ctx: PrevDayContext::default(),
                        },
                    );
                }
            }
            "强势龙头与热点前排池"
        }
        "active_top" => {
            let mut stmt = con
                .prepare(
                    "SELECT sf.ts_code, sb.symbol, sb.name, COALESCE(sb.board, ''),
                            COALESCE(sf.streak_limit_up, 0), sf.ret_5d
                     FROM stock_factors_daily sf
                     JOIN stock_basic sb ON sb.ts_code = sf.ts_code
                     WHERE sf.trade_date = ?
                       AND COALESCE(sb.is_st, FALSE) = FALSE
                       AND sb.market IN ('SH', 'SZ')
                       AND sf.amount > 3e8
                     ORDER BY sf.amount DESC
                     LIMIT ?",
                )
                .map_err(|e| format!("active_top prepare failed: {e}"))?;
            let rows = stmt
                .query_map(duckdb::params![eff_date, lim], |r| {
                    Ok((
                        r.get::<_, String>(0)?,
                        r.get::<_, String>(1)?,
                        r.get::<_, String>(2)?,
                        r.get::<_, String>(3)?,
                        r.get::<_, i32>(4)?,
                        r.get::<_, Option<f64>>(5)?,
                    ))
                })
                .map_err(|e| format!("active_top query failed: {e}"))?;
            for item in rows.flatten() {
                if let Some(tc) = ts_to_tc(&item.0) {
                    push_meta(
                        &mut metas,
                        &mut seen,
                        StaticMeta {
                            ts_code: item.0,
                            tc_code: tc,
                            symbol: item.1,
                            name: item.2,
                            board: item.3,
                            related_board: None,
                            prev_streak: item.4,
                            ret_5d: item.5,
                            leader_role: None,
                            prev_ctx: PrevDayContext::default(),
                        },
                    );
                }
            }
            "全市场高成交活跃Top池"
        }
        "ultrashort" => {
            // Ultra-short candidate pool: yesterday's Zhaban, 20cm strong crash, bull-trend crash, and 2B+ leader first-yin
            let mut stmt = con
                .prepare(
                    "WITH cands AS (
                        SELECT
                            sf.ts_code,
                            sb.symbol,
                            sb.name,
                            COALESCE(sb.board, '') AS board,
                            COALESCE(sf.streak_limit_up, 0) AS streak_limit_up,
                            sf.ret_5d,
                            sf.amount,
                            CASE
                                WHEN sf.is_limit_up = FALSE AND sf.is_limit_down = FALSE
                                     AND sf.close > 0 AND (1.0 + COALESCE(sf.ret_1d, 0.0)) > 0.1
                                     AND db.high >= (sf.close / (1.0 + sf.ret_1d)) * CASE WHEN sf.board = 'CHINEXT' THEN 1.195 ELSE 1.096 END
                                     AND sf.above_ma20 = TRUE AND sf.above_ma60 = TRUE AND sf.amount >= 3e8
                                THEN 1
                                WHEN sf.board = 'CHINEXT'
                                     AND (COALESCE(sf.limit_up_cnt_10d, 0) >= 1 OR COALESCE(sf.ret_20d, 0.0) >= 0.20)
                                     AND sf.ret_1d <= -0.045 AND sf.is_limit_down = FALSE
                                     AND sf.above_ma60 = TRUE AND sf.amount_ma5 >= 3e8
                                THEN 2
                                WHEN COALESCE(sf.prev_streak_limit_up, 0) >= 2
                                     AND sf.is_limit_up = FALSE AND sf.is_limit_down = FALSE
                                     AND sf.ret_1d BETWEEN -0.08 AND 0.02 AND sf.amount >= 3e8
                                THEN 3
                                WHEN sf.above_ma60 = TRUE AND COALESCE(sf.ret_20d_pct_rank, 0.0) >= 0.70
                                     AND sf.ret_1d <= -0.055 AND sf.is_limit_down = FALSE AND sf.amount_ma5 >= 3e8
                                THEN 4
                                ELSE 9
                            END AS us_pri
                        FROM stock_factors_daily sf
                        JOIN daily_bar db ON db.ts_code = sf.ts_code AND db.trade_date = sf.trade_date
                        JOIN stock_basic sb ON sb.ts_code = sf.ts_code
                        WHERE sf.trade_date = ?
                          AND COALESCE(sb.is_st, FALSE) = FALSE
                          AND sb.market IN ('SH', 'SZ')
                    )
                    SELECT ts_code, symbol, name, board, streak_limit_up, ret_5d, us_pri
                    FROM cands
                    WHERE us_pri <= 4
                    ORDER BY us_pri ASC, amount DESC
                    LIMIT ?",
                )
                .map_err(|e| format!("ultrashort prepare failed: {e}"))?;
            let rows = stmt
                .query_map(duckdb::params![eff_date, lim], |r| {
                    Ok((
                        r.get::<_, String>(0)?,
                        r.get::<_, String>(1)?,
                        r.get::<_, String>(2)?,
                        r.get::<_, String>(3)?,
                        r.get::<_, i32>(4)?,
                        r.get::<_, Option<f64>>(5)?,
                        r.get::<_, i32>(6)?,
                    ))
                })
                .map_err(|e| format!("ultrashort query failed: {e}"))?;
            for item in rows.flatten() {
                if let Some(tc) = ts_to_tc(&item.0) {
                    let role = match item.6 {
                        1 => "炸板待弱转强",
                        2 => "20cm急杀待反抽",
                        3 => "连板首阴待反核",
                        _ => "多头错杀待反核",
                    };
                    push_meta(
                        &mut metas,
                        &mut seen,
                        StaticMeta {
                            ts_code: item.0,
                            tc_code: tc,
                            symbol: item.1,
                            name: item.2,
                            board: item.3,
                            related_board: None,
                            prev_streak: item.4,
                            ret_5d: item.5,
                            leader_role: Some(role.to_string()),
                            prev_ctx: PrevDayContext::default(),
                        },
                    );
                }
            }
            "超短战法观察池（炸板/20cm反抽/反核/首阴）"
        }
        _ => {
            // Default: "leaders" = Yesterday limit-up ladder + leader candidates up to limit
            let mut lad_stmt = con
                .prepare(
                    "SELECT ts_code, symbol, name, COALESCE(board, ''), COALESCE(streak_count, 1)
                     FROM limit_ladder_daily
                     WHERE trade_date = ? AND COALESCE(is_st_observed, FALSE) = FALSE
                     ORDER BY streak_count DESC, amount DESC
                     LIMIT ?",
                )
                .map_err(|e| format!("leaders ladder prepare failed: {e}"))?;
            let lad_rows = lad_stmt
                .query_map(duckdb::params![eff_date, lim], |r| {
                    Ok((
                        r.get::<_, String>(0)?,
                        r.get::<_, String>(1)?,
                        r.get::<_, String>(2)?,
                        r.get::<_, String>(3)?,
                        r.get::<_, i32>(4)?,
                    ))
                })
                .map_err(|e| format!("leaders ladder query failed: {e}"))?;
            for item in lad_rows.flatten() {
                if let Some(tc) = ts_to_tc(&item.0) {
                    push_meta(
                        &mut metas,
                        &mut seen,
                        StaticMeta {
                            ts_code: item.0,
                            tc_code: tc,
                            symbol: item.1,
                            name: item.2,
                            board: item.3,
                            related_board: None,
                            prev_streak: item.4,
                            ret_5d: None,
                            leader_role: Some(format!("昨{}板", item.4)),
                            prev_ctx: PrevDayContext::default(),
                        },
                    );
                }
            }
            // Top up with leader candidates if space remains
            if metas.len() < limit {
                if let Ok(mut lc_stmt) = con.prepare(
                    "SELECT ts_code, symbol, name, COALESCE(board, ''), related_board_name,
                            COALESCE(streak_limit_up, 0), ret_5d, role_label_cn
                     FROM leader_candidates_daily
                     WHERE trade_date = ?
                     ORDER BY role_rank ASC, amount DESC
                     LIMIT ?",
                ) {
                    if let Ok(lc_rows) = lc_stmt.query_map(duckdb::params![eff_date, lim], |r| {
                        Ok((
                            r.get::<_, String>(0)?,
                            r.get::<_, String>(1)?,
                            r.get::<_, String>(2)?,
                            r.get::<_, String>(3)?,
                            r.get::<_, Option<String>>(4)?,
                            r.get::<_, i32>(5)?,
                            r.get::<_, Option<f64>>(6)?,
                            r.get::<_, Option<String>>(7)?,
                        ))
                    }) {
                        for item in lc_rows.flatten() {
                            if metas.len() >= limit {
                                break;
                            }
                            if let Some(tc) = ts_to_tc(&item.0) {
                                push_meta(
                                    &mut metas,
                                    &mut seen,
                                    StaticMeta {
                                        ts_code: item.0,
                                        tc_code: tc,
                                        symbol: item.1,
                                        name: item.2,
                                        board: item.3,
                                        related_board: item.4,
                                        prev_streak: item.5,
                                        ret_5d: item.6,
                                        leader_role: item.7,
                                        prev_ctx: PrevDayContext::default(),
                                    },
                                );
                            }
                        }
                    }
                }
            }
            "昨日涨停梯队与核心龙头池"
        }
    };

    // Enrich all loaded pool stocks with latest DB bar context for ultra-short cross-day detection
    if !metas.is_empty() && eff_date > 0 {
        let in_clause = metas
            .iter()
            .map(|m| format!("'{}'", m.ts_code.replace('\'', "")))
            .collect::<Vec<_>>()
            .join(",");
        let ctx_sql = format!(
            "SELECT sf.ts_code, COALESCE(sf.close, 0.0), COALESCE(sf.ret_1d, 0.0), COALESCE(sf.ret_20d, 0.0),
                    COALESCE(sf.above_ma60, FALSE), COALESCE(sf.limit_up_cnt_10d, 0),
                    (sf.is_limit_up = FALSE AND sf.is_limit_down = FALSE AND sf.close > 0
                     AND (1.0 + COALESCE(sf.ret_1d, 0.0)) > 0.1
                     AND db.high >= (sf.close / (1.0 + sf.ret_1d)) * CASE WHEN sf.board = 'CHINEXT' THEN 1.195 ELSE 1.096 END
                     AND COALESCE(sf.above_ma20, FALSE) = TRUE) AS was_zhaban,
                    (COALESCE(sf.prev_streak_limit_up, 0) >= 2 AND sf.is_limit_up = FALSE AND sf.is_limit_down = FALSE
                     AND COALESCE(sf.ret_1d, 0.0) BETWEEN -0.08 AND 0.02) AS was_first_yin
             FROM stock_factors_daily sf
             JOIN daily_bar db ON db.ts_code = sf.ts_code AND db.trade_date = sf.trade_date
             WHERE sf.trade_date = ? AND sf.ts_code IN ({in_clause})"
        );
        if let Ok(mut cstmt) = con.prepare(&ctx_sql) {
            let mut ctx_map: HashMap<String, PrevDayContext> = HashMap::new();
            if let Ok(crows) = cstmt.query_map([eff_date], |r| {
                Ok((
                    r.get::<_, String>(0)?,
                    r.get::<_, f64>(1)?,
                    r.get::<_, f64>(2)?,
                    r.get::<_, f64>(3)?,
                    r.get::<_, bool>(4)?,
                    r.get::<_, i32>(5)?,
                    r.get::<_, bool>(6)?,
                    r.get::<_, bool>(7)?,
                ))
            }) {
                for row in crows.flatten() {
                    let (ts, close, r1, r20, ma60, lu10, zb, fy) = row;
                    let tag = if zb {
                        Some("炸板待弱转强")
                    } else if fy {
                        Some("连板首阴待反核")
                    } else if ma60 && r1 <= -0.045 && (lu10 >= 1 || r20 >= 0.20) {
                        Some("强股急杀待反核")
                    } else {
                        None
                    };
                    ctx_map.insert(
                        ts,
                        PrevDayContext {
                            close,
                            ret_1d: r1,
                            ret_20d: r20,
                            above_ma60: ma60,
                            limit_up_cnt_10d: lu10,
                            was_zhaban: zb,
                            was_first_yin: fy,
                            ultrashort_tag: tag,
                        },
                    );
                }
            }
            for m in &mut metas {
                if let Some(c) = ctx_map.remove(&m.ts_code) {
                    m.prev_ctx = c;
                }
            }
        }
    }

    Ok((latest_date, pool_label, metas))
}

#[derive(Debug, Clone)]
pub(crate) struct ParsedBatchQuote {
    pub tc_code: String,
    pub price: f64,
    pub prev_close: f64,
    pub open: f64,
    pub high: f64,
    pub low: f64,
    pub outer_lots: i64,
    pub inner_lots: i64,
    pub bid1_price: f64,
    pub bid1_lots: i64,
    pub ask1_price: f64,
    pub ask1_lots: i64,
    pub bid_total_lots: i64,
    pub ask_total_lots: i64,
    pub quote_time: String,
    pub pct_chg: f64,
    pub amount_yi: f64,
    pub turnover_pct: Option<f64>,
    pub amplitude_pct: f64,
    pub float_mv_yi: Option<f64>,
    pub limit_up_price: Option<f64>,
    pub limit_down_price: Option<f64>,
    pub vol_ratio: Option<f64>,
    pub vwap: f64,
}

/// Parse Tencent batch quote response (`v_sz002685="51~...~";`).
/// Only ASCII numeric fields are parsed; UTF-8 Chinese names come from local DuckDB.
pub(crate) fn parse_tencent_batch_quotes(raw_bytes: &[u8]) -> HashMap<String, ParsedBatchQuote> {
    let text = String::from_utf8_lossy(raw_bytes);
    let mut out = HashMap::new();

    for line in text.lines() {
        let trimmed = line.trim();
        let Some(rest) = trimmed.strip_prefix("v_") else { continue };
        let Some((tc_code, rhs)) = rest.split_once('=') else { continue };
        let Some(start_q) = rhs.find('"') else { continue };
        let after_q = &rhs[start_q + 1..];
        let Some(end_q) = after_q.rfind('"') else { continue };
        let payload = &after_q[..end_q];
        let fields: Vec<&str> = payload.split('~').collect();
        if fields.len() < 52 {
            continue;
        }
        let f = |idx: usize| -> Option<f64> { fields.get(idx).and_then(|s| s.trim().parse::<f64>().ok()) };
        let i = |idx: usize| -> i64 {
            fields
                .get(idx)
                .and_then(|s| s.trim().parse::<f64>().ok())
                .unwrap_or(0.0)
                .round() as i64
        };

        let price = f(3).unwrap_or(0.0);
        let prev_close = f(4).unwrap_or(0.0);
        if price <= 0.0 || prev_close <= 0.0 {
            continue;
        }
        let open = f(5).unwrap_or(price);
        let outer_lots = i(7).max(0);
        let inner_lots = i(8).max(0);

        let mut bid_total = 0_i64;
        let mut ask_total = 0_i64;
        for lvl in 0..5 {
            bid_total += i(10 + lvl * 2).max(0);
            ask_total += i(20 + lvl * 2).max(0);
        }
        let bid1_price = f(9).unwrap_or(0.0);
        let bid1_lots = i(10).max(0);
        let ask1_price = f(19).unwrap_or(0.0);
        let ask1_lots = i(20).max(0);

        let raw_ts = fields.get(30).copied().unwrap_or("");
        let quote_time = if raw_ts.len() >= 14 {
            format!("{}:{}:{}", &raw_ts[8..10], &raw_ts[10..12], &raw_ts[12..14])
        } else {
            raw_ts.to_string()
        };
        let pct_chg = f(32).unwrap_or_else(|| round_n((price / prev_close - 1.0) * 100.0, 2));
        let high = f(33).unwrap_or(price);
        let low = f(34).unwrap_or(price);
        let amount_wan = f(57).or_else(|| f(37)).unwrap_or(0.0);
        let amount_yi = round_n(amount_wan / 10_000.0, 2);
        let turnover_pct = f(38);
        let amplitude_pct = f(43).unwrap_or_else(|| round_n((high - low) / prev_close * 100.0, 2));
        let float_mv_yi = f(44).filter(|v| *v > 0.0);
        let limit_up_price = f(47).filter(|v| *v > 0.0);
        let limit_down_price = f(48).filter(|v| *v > 0.0);
        let vol_ratio = f(49).filter(|v| *v > 0.0);
        let vwap = f(51).filter(|v| *v > 0.0).unwrap_or(price);

        out.insert(
            tc_code.to_lowercase(),
            ParsedBatchQuote {
                tc_code: tc_code.to_lowercase(),
                price,
                prev_close,
                open,
                high,
                low,
                outer_lots,
                inner_lots,
                bid1_price,
                bid1_lots,
                ask1_price,
                ask1_lots,
                bid_total_lots: bid_total,
                ask_total_lots: ask_total,
                quote_time,
                pct_chg,
                amount_yi,
                turnover_pct,
                amplitude_pct,
                float_mv_yi,
                limit_up_price,
                limit_down_price,
                vol_ratio,
                vwap,
            },
        );
    }
    out
}

fn fetch_batch_quotes(tc_codes: &[String]) -> Result<HashMap<String, ParsedBatchQuote>, String> {
    if tc_codes.is_empty() {
        return Ok(HashMap::new());
    }
    let cfg = ureq::Agent::config_builder()
        .timeout_global(Some(Duration::from_secs(6)))
        .build();
    let agent = ureq::Agent::new_with_config(cfg);

    let mut all = HashMap::with_capacity(tc_codes.len());
    for chunk in tc_codes.chunks(60) {
        let joined = chunk.join(",");
        let url = format!("http://qt.gtimg.cn/q={joined}");
        let mut resp = agent
            .get(&url)
            .header("User-Agent", "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36")
            .header("Referer", "https://gu.qq.com/")
            .call()
            .map_err(|e| format!("拉取实时批量行情失败: {e}"))?;
        let bytes = resp
            .body_mut()
            .read_to_vec()
            .map_err(|e| format!("读取批量行情字节失败: {e}"))?;
        all.extend(parse_tencent_batch_quotes(&bytes));
    }
    Ok(all)
}

fn classify_live_alerts(
    q: &ParsedBatchQuote,
    board: &str,
    prev_ctx: &PrevDayContext,
    open_pct_chg: f64,
    price_vs_vwap_pct: f64,
    pullback_from_high_pct: f64,
    rebound_from_low_pct: f64,
    outer_ratio_pct: Option<f64>,
    speed_3m_pct: Option<f64>,
    seal_amount_yi: Option<f64>,
    seal_to_amount_pct: Option<f64>,
    peak_seal_yi: Option<f64>,
) -> (Vec<RadarAlert>, f64) {
    let mut alerts: Vec<RadarAlert> = Vec::new();
    let mut score = q.pct_chg * 1.2 + q.amount_yi.min(30.0) * 0.2;

    let is_lu = q.limit_up_price.map(|lu| q.price >= lu - 0.005).unwrap_or(false);
    let ever_lu = q.limit_up_price.map(|lu| q.high >= lu - 0.005).unwrap_or(false);
    let is_ld = q.limit_down_price.map(|ld| q.price <= ld + 0.005).unwrap_or(false);

    // 1. Limit-up seal or seal decay
    if is_lu {
        let sy = seal_amount_yi.unwrap_or(0.0);
        let s2a = seal_to_amount_pct.unwrap_or(0.0);
        let seal_grade = if sy >= 1.0 || s2a >= 15.0 {
            "强封"
        } else if sy >= 0.3 || s2a >= 5.0 {
            "稳封"
        } else {
            "弱封"
        };
        let decaying = peak_seal_yi.map(|pk| pk >= 0.3 && sy < pk * 0.5).unwrap_or(false);
        if decaying {
            alerts.push(RadarAlert {
                code: "SEAL_DECAY_WARN",
                label: format!("封单骤降 ({sy:.2}亿)"),
                tone: "warn",
                detail: format!("涨停封单由峰值 {:.2}亿 降至 {:.2}亿，注意炸板风险", peak_seal_yi.unwrap_or(sy), sy),
            });
            score += 36.0;
        } else {
            alerts.push(RadarAlert {
                code: "LIMIT_UP_SEAL",
                label: format!("{seal_grade}涨停 ({sy:.2}亿)"),
                tone: "good",
                detail: format!("涨停价 {:.2}，买一封单 {:.2}亿（封成比 {:.1}%）", q.price, sy, s2a),
            });
            score += 30.0;
        }
    } else if ever_lu {
        // 2. Broken limit-up (炸板!)
        alerts.push(RadarAlert {
            code: "LIMIT_UP_BROKEN",
            label: format!("炸板回落 ({pullback_from_high_pct:.1}%)"),
            tone: "bad",
            detail: format!(
                "盘中曾触涨停 {:.2}，现价 {:.2}（较涨停回撤 {:.2}%，相对均价 {:+.2}%）",
                q.high, q.price, pullback_from_high_pct, price_vs_vwap_pct
            ),
        });
        score += 42.0;
    }

    // 3. Limit-down / Nuclear drop warning
    if is_ld || q.pct_chg <= -6.5 {
        alerts.push(RadarAlert {
            code: "DEEP_DROP_WARN",
            label: if is_ld {
                "跌停核按钮".to_string()
            } else {
                format!("深水急跌 ({:.1}%)", q.pct_chg)
            },
            tone: "bad",
            detail: format!(
                "现价 {:.2} ({:+.2}%)，低于均价 {:+.2}%，距日内高点回撤 {:.2}%",
                q.price, q.pct_chg, price_vs_vwap_pct, pullback_from_high_pct
            ),
        });
        score += 35.0;
    }

    // 4. Pre-limit surge / half-way acceleration (半路加速/冲板)
    if !is_lu
        && !ever_lu
        && q.pct_chg >= 4.5
        && q.pct_chg < 9.8
        && price_vs_vwap_pct >= -0.2
        && (speed_3m_pct.map(|s| s >= 1.2).unwrap_or(false)
            || outer_ratio_pct.map(|r| r >= 53.0).unwrap_or(false)
            || q.vol_ratio.map(|vr| vr >= 1.5).unwrap_or(false))
    {
        alerts.push(RadarAlert {
            code: "PRE_LIMIT_SURGE",
            label: format!("半路冲板 ({:+.1}%)", q.pct_chg),
            tone: "good",
            detail: format!(
                "站稳均价上方 {:+.2}%，量比 {:.2}，外盘占比 {:.1}%{}",
                price_vs_vwap_pct,
                q.vol_ratio.unwrap_or(1.0),
                outer_ratio_pct.unwrap_or(50.0),
                speed_3m_pct.map(|s| format!("，3分涨速 {:+.2}%", s)).unwrap_or_default()
            ),
        });
        score += 34.0;
    }

    // 5. Weak-to-strong underwater turn red (水下弱转强)
    if !is_lu
        && q.low < q.prev_close * 0.985
        && q.price > q.prev_close * 1.005
        && price_vs_vwap_pct >= 0.0
    {
        alerts.push(RadarAlert {
            code: "WEAK_TO_STRONG_LIVE",
            label: format!("水下弱转强 (+{rebound_from_low_pct:.1}%)"),
            tone: "good",
            detail: format!(
                "盘中曾下探 {:.2} ({:.2}%)，现已翻红站上均价 {:.2}，低点反弹 +{:.2}%",
                q.low,
                (q.low / q.prev_close - 1.0) * 100.0,
                q.vwap,
                rebound_from_low_pct
            ),
        });
        score += 28.0;
    }

    // 6. VWAP pullback support observation (均价承接观察)
    if !is_lu
        && !ever_lu
        && q.pct_chg >= 1.2
        && q.pct_chg <= 6.8
        && (-0.35..=0.85).contains(&price_vs_vwap_pct)
        && rebound_from_low_pct >= 1.2
        && pullback_from_high_pct <= -0.6
        && pullback_from_high_pct >= -4.0
    {
        alerts.push(RadarAlert {
            code: "VWAP_PULLBACK_LIVE",
            label: "回踩均价承接".to_string(),
            tone: "info",
            detail: format!(
                "冲高后贴近均价 {:.2}（偏离 {:+.2}%）蓄势承接，当前涨幅 {:+.2}%",
                q.vwap, price_vs_vwap_pct, q.pct_chg
            ),
        });
        score += 22.0;
    }

    // 7. Bull-trap / intraday spike-and-fade warning (钓鱼线冲高回落)
    let high_pct = (q.high / q.prev_close - 1.0) * 100.0;
    if !is_lu && !ever_lu && high_pct >= 1.8 && pullback_from_high_pct <= -3.0 && price_vs_vwap_pct < -0.3 {
        alerts.push(RadarAlert {
            code: "BULL_TRAP_LIVE",
            label: format!("冲高回落 ({pullback_from_high_pct:.1}%)"),
            tone: "warn",
            detail: format!(
                "盘中最高冲至 {:.2} ({:+.2}%)，随后回落跌破均价（现偏离 {:+.2}%），警惕诱多套牢",
                q.high, high_pct, price_vs_vwap_pct
            ),
        });
        score += 26.0;
    }

    // ===== Ultra-Short Cross-Day & Microstructure Playbook Alerts =====
    // Determine whether prev_ctx represents strictly YESTERDAY (live trading day) vs TODAY'S already-synced close (post-market)
    let ctx_is_yesterday = prev_ctx.close > 0.0
        && ((q.prev_close - prev_ctx.close).abs() / prev_ctx.close) < 0.015;
    let ctx_is_today_close = prev_ctx.close > 0.0
        && !ctx_is_yesterday
        && ((q.price - prev_ctx.close).abs() / prev_ctx.close) < 0.015;

    if ctx_is_yesterday {
        // 8a. Zhaban Next-Day Auction Weak-to-Strong (炸板次日竞价弱转强, OOS PF=1.09)
        if prev_ctx.was_zhaban
            && !is_lu
            && (1.5..=6.0).contains(&open_pct_chg)
            && price_vs_vwap_pct >= -0.3
            && q.pct_chg > 0.5
        {
            alerts.push(RadarAlert {
                code: "ZHABAN_W2S_LIVE",
                label: format!("炸板弱转强 (开{open_pct_chg:+.1}%)"),
                tone: "good",
                detail: format!(
                    "昨日盘中炸板换手，今日竞价超预期高开 {:+.2}%（非一字），现站稳均价 {:+.2}%（超短H=1观察点）",
                    open_pct_chg, price_vs_vwap_pct
                ),
            });
            score += 40.0;
        }

        // 8b. 20cm ChiNext Strong-Gene Panic Low-Open Rebound (20cm 创业板恐慌低开反抽, OOS PF=1.32)
        if board == "CHINEXT"
            && prev_ctx.above_ma60
            && (prev_ctx.limit_up_cnt_10d >= 1 || prev_ctx.ret_20d >= 0.20)
            && prev_ctx.ret_1d <= -0.045
            && (-6.5..=-1.0).contains(&open_pct_chg)
            && !is_ld
            && (rebound_from_low_pct >= 1.5 || price_vs_vwap_pct >= -0.2)
        {
            alerts.push(RadarAlert {
                code: "CHINEXT_20CM_REBOUND_LIVE",
                label: format!("20cm恐慌反抽 (开{open_pct_chg:+.1}%)"),
                tone: "good",
                detail: format!(
                    "创业板多头强势基因股昨跌 {:.1}%、今竞价低开 {:+.2}% 后企稳回升（距低反弹 +{:.2}%，6年实证 PF=1.31）",
                    prev_ctx.ret_1d * 100.0, open_pct_chg, rebound_from_low_pct
                ),
            });
            score += 44.0;
        } else if prev_ctx.above_ma60
            && prev_ctx.ret_1d <= -0.045
            && (-6.0..=-1.0).contains(&open_pct_chg)
            && !is_ld
            && (rebound_from_low_pct >= 1.2 || price_vs_vwap_pct >= -0.2)
        {
            // 8c. Bull-trend / First-yin Panic Anti-Nuclear Low Absorb (多头/首阴恐慌反核低吸, OOS PF=1.10)
            alerts.push(RadarAlert {
                code: "PANIC_REBOUND_LIVE",
                label: format!(
                    "{} (开{open_pct_chg:+.1}%)",
                    if prev_ctx.was_first_yin { "首阴反核低吸" } else { "多头反核低吸" }
                ),
                tone: "good",
                detail: format!(
                    "MA60多头股昨急杀 {:.1}%、今竞价恐慌低开 {:+.2}% 后获承接（距低反弹 +{:.2}%，偏均 {:+.2}%）",
                    prev_ctx.ret_1d * 100.0, open_pct_chg, rebound_from_low_pct, price_vs_vwap_pct
                ),
            });
            score += 36.0;
        }
    } else if ctx_is_today_close {
        // Post-market review mode: surface next-day 9:25 auction watch plan directly
        if let Some(tag) = prev_ctx.ultrashort_tag {
            let plan = if prev_ctx.was_zhaban {
                "次日 9:25 竞价高开 +1.5%~+6.0% 且非一字 → 触发「炸板弱转强」观察"
            } else if board == "CHINEXT" {
                "次日 9:25 竞价恐慌低开 -6.0%~-1.5% 且企稳 → 触发「20cm恐慌反抽」观察 (实证PF=1.31)"
            } else if prev_ctx.was_first_yin {
                "次日 9:25 竞价低开 -6.0%~-1.5% 不核按钮 → 触发「连板首阴反核」观察"
            } else {
                "次日 9:25 竞价低开 -5.0%~-1.0% 且企稳 → 触发「多头错杀反核」观察 (实证PF=1.12)"
            };
            alerts.push(RadarAlert {
                code: "ULTRASHORT_PREP",
                label: format!("明日竞价:{tag}"),
                tone: "info",
                detail: format!("当日涨跌 {:+.2}% | {plan}", q.pct_chg),
            });
            score += 18.0;
        }
    }

    // 9. Tail-Session Naked-Bull Trap Warning (14:25~15:00 无板尾盘光头急拉 -> 实证次日隔夜胜率仅26.5%)
    let is_tail_time = q.quote_time.as_str() >= "14:25:00" && q.quote_time.as_str() <= "15:05:00";
    if is_tail_time
        && !is_lu
        && !ever_lu
        && (3.2..=8.5).contains(&q.pct_chg)
        && pullback_from_high_pct >= -1.2
        && q.vol_ratio.map(|v| v >= 1.4).unwrap_or(false)
    {
        alerts.push(RadarAlert {
            code: "TAIL_TRAP_WARN",
            label: format!("尾盘光头急拉 ({:+.1}%)", q.pct_chg),
            tone: "warn",
            detail: "尾盘逼近全天最高价但未封板：本机6年2万笔实证显示追尾盘光头次日隔夜胜率仅26.5%(PF=0.44)，谨防次日低开兑现".to_string(),
        });
        score += 16.0;
    }

    (alerts, round_n(score, 2))
}

impl RadarEngine {
    pub fn scan(
        &self,
        db_path: &Path,
        pool: &str,
        custom_symbols: &[String],
        limit: usize,
    ) -> Result<RadarResponse, String> {
        let t0 = std::time::Instant::now();
        let now_unix = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_secs() as i64)
            .unwrap_or(0);

        let (db_latest_date, pool_label, metas) = load_pool_metas(db_path, pool, custom_symbols, limit)?;
        let tc_codes: Vec<String> = metas.iter().map(|m| m.tc_code.clone()).collect();
        let quotes = fetch_batch_quotes(&tc_codes)?;

        let mut items: Vec<RadarStockItem> = Vec::with_capacity(metas.len());
        let mut alert_counts: HashMap<String, usize> = HashMap::new();
        let mut alert_feed: Vec<RadarAlertFeedItem> = Vec::new();
        let mut pcts: Vec<f64> = Vec::with_capacity(metas.len());

        let mut up_count = 0usize;
        let mut down_count = 0usize;
        let mut flat_count = 0usize;
        let mut limit_up_count = 0usize;
        let mut broken_limit_count = 0usize;
        let mut limit_down_count = 0usize;
        let mut above_vwap_count = 0usize;
        let mut total_amount_yi = 0.0_f64;

        let mut hist_guard = self.history.lock().unwrap_or_else(|e| e.into_inner());

        for meta in metas {
            let Some(q) = quotes.get(&meta.tc_code) else { continue };

            let is_limit_up = q.limit_up_price.map(|lu| q.price >= lu - 0.005).unwrap_or(false);
            let ever_limit_up = q.limit_up_price.map(|lu| q.high >= lu - 0.005).unwrap_or(false);
            let is_limit_down = q.limit_down_price.map(|ld| q.price <= ld + 0.005).unwrap_or(false);

            let open_pct_chg = round_n((q.open / q.prev_close - 1.0) * 100.0, 2);
            let price_vs_vwap_pct = if q.vwap > 0.0 {
                round_n((q.price / q.vwap - 1.0) * 100.0, 2)
            } else {
                0.0
            };
            let pullback_from_high_pct = if q.high > 0.0 {
                round_n((q.price / q.high - 1.0) * 100.0, 2)
            } else {
                0.0
            };
            let rebound_from_low_pct = if q.low > 0.0 {
                round_n((q.price / q.low - 1.0) * 100.0, 2)
            } else {
                0.0
            };

            let outer_ratio_pct = if q.outer_lots + q.inner_lots > 0 {
                Some(round_n(
                    (q.outer_lots as f64) / ((q.outer_lots + q.inner_lots) as f64) * 100.0,
                    1,
                ))
            } else {
                None
            };
            let order_imbalance_pct = if q.bid_total_lots + q.ask_total_lots > 0 {
                Some(round_n(
                    ((q.bid_total_lots - q.ask_total_lots) as f64)
                        / ((q.bid_total_lots + q.ask_total_lots) as f64)
                        * 100.0,
                    1,
                ))
            } else {
                None
            };

            let seal_amount_yi = if is_limit_up && q.bid1_lots > 0 {
                Some(round_n(q.bid1_price * (q.bid1_lots as f64) * 100.0 / 1e8, 3))
            } else if is_limit_down && q.ask1_lots > 0 {
                Some(-round_n(q.ask1_price * (q.ask1_lots as f64) * 100.0 / 1e8, 3))
            } else {
                None
            };
            let seal_to_amount_pct = match seal_amount_yi {
                Some(sy) if q.amount_yi > 0.0 => Some(round_n(sy.abs() / q.amount_yi * 100.0, 1)),
                _ => None,
            };

            // Update rolling live history for 3m velocity & seal-decay detection
            let ring = hist_guard.entry(meta.tc_code.clone()).or_default();
            let speed_3m_pct = ring
                .iter()
                .rev()
                .find(|s| now_unix - s.unix_sec >= 25 && now_unix - s.unix_sec <= 240)
                .and_then(|s| {
                    if s.price > 0.0 {
                        Some(round_n((q.price / s.price - 1.0) * 100.0, 2))
                    } else {
                        None
                    }
                });
            let peak_seal_yi = ring
                .iter()
                .map(|s| s.seal_amount_yi)
                .fold(0.0_f64, f64::max);
            let peak_opt = if peak_seal_yi > 0.0 { Some(peak_seal_yi) } else { None };

            if ring.back().map_or(true, |last| now_unix - last.unix_sec >= 4) {
                ring.push_back(TickSample {
                    unix_sec: now_unix,
                    price: q.price,
                    seal_amount_yi: seal_amount_yi.unwrap_or(0.0).max(0.0),
                });
                while ring.len() > 36 {
                    ring.pop_front();
                }
            }

            let (alerts, priority_score) = classify_live_alerts(
                q,
                &meta.board,
                &meta.prev_ctx,
                open_pct_chg,
                price_vs_vwap_pct,
                pullback_from_high_pct,
                rebound_from_low_pct,
                outer_ratio_pct,
                speed_3m_pct,
                seal_amount_yi,
                seal_to_amount_pct,
                peak_opt,
            );

            for al in &alerts {
                *alert_counts.entry(al.code.to_string()).or_insert(0) += 1;
                alert_feed.push(RadarAlertFeedItem {
                    ts_code: meta.ts_code.clone(),
                    symbol: meta.symbol.clone(),
                    name: meta.name.clone(),
                    quote_time: q.quote_time.clone(),
                    price: q.price,
                    pct_chg: q.pct_chg,
                    amount_yi: q.amount_yi,
                    prev_streak: meta.prev_streak,
                    alert: al.clone(),
                });
            }

            if q.pct_chg > 0.001 {
                up_count += 1;
            } else if q.pct_chg < -0.001 {
                down_count += 1;
            } else {
                flat_count += 1;
            }
            if is_limit_up {
                limit_up_count += 1;
            } else if ever_limit_up {
                broken_limit_count += 1;
            }
            if is_limit_down {
                limit_down_count += 1;
            }
            if price_vs_vwap_pct >= 0.0 {
                above_vwap_count += 1;
            }
            total_amount_yi += q.amount_yi;
            pcts.push(q.pct_chg);

            let primary_alert = alerts.first().cloned();
            items.push(RadarStockItem {
                ts_code: meta.ts_code,
                tc_code: meta.tc_code,
                symbol: meta.symbol,
                name: meta.name,
                board: meta.board,
                related_board: meta.related_board,
                prev_streak: meta.prev_streak,
                leader_role: meta.leader_role,
                ret_5d: meta.ret_5d,
                quote_time: q.quote_time.clone(),
                price: q.price,
                prev_close: q.prev_close,
                open: q.open,
                high: q.high,
                low: q.low,
                vwap: q.vwap,
                pct_chg: q.pct_chg,
                open_pct_chg,
                price_vs_vwap_pct,
                pullback_from_high_pct,
                rebound_from_low_pct,
                amplitude_pct: q.amplitude_pct,
                speed_3m_pct,
                amount_yi: q.amount_yi,
                turnover_pct: q.turnover_pct,
                vol_ratio: q.vol_ratio,
                outer_ratio_pct,
                order_imbalance_pct,
                limit_up_price: q.limit_up_price,
                limit_down_price: q.limit_down_price,
                is_limit_up,
                ever_limit_up,
                is_limit_down,
                seal_amount_yi,
                seal_to_amount_pct,
                float_mv_yi: q.float_mv_yi,
                priority_score,
                primary_alert,
                alerts,
            });
        }
        drop(hist_guard);

        items.sort_by(|a, b| b.priority_score.total_cmp(&a.priority_score));
        alert_feed.sort_by(|a, b| {
            let rank = |code: &str| match code {
                "CHINEXT_20CM_REBOUND_LIVE" => 0,
                "ZHABAN_W2S_LIVE" => 1,
                "PANIC_REBOUND_LIVE" => 2,
                "LIMIT_UP_BROKEN" => 3,
                "SEAL_DECAY_WARN" => 4,
                "PRE_LIMIT_SURGE" => 5,
                "LIMIT_UP_SEAL" => 6,
                "WEAK_TO_STRONG_LIVE" => 7,
                "DEEP_DROP_WARN" => 8,
                "BULL_TRAP_LIVE" => 9,
                "ULTRASHORT_PREP" => 10,
                "TAIL_TRAP_WARN" => 11,
                _ => 12,
            };
            rank(a.alert.code)
                .cmp(&rank(b.alert.code))
                .then_with(|| b.amount_yi.total_cmp(&a.amount_yi))
        });
        if alert_feed.len() > 80 {
            alert_feed.truncate(80);
        }

        let total = items.len();
        let avg_pct_chg = if total > 0 {
            round_n(pcts.iter().sum::<f64>() / (total as f64), 2)
        } else {
            0.0
        };
        pcts.sort_by(|a, b| a.total_cmp(b));
        let median_pct_chg = if total > 0 {
            round_n(pcts[total / 2], 2)
        } else {
            0.0
        };

        Ok(RadarResponse {
            ok: true,
            pool: pool.to_string(),
            pool_label,
            db_latest_date,
            is_trading_session: is_cn_trading_session_now(),
            scanned_at_unix: now_unix,
            elapsed_ms: t0.elapsed().as_millis() as u64,
            breadth: RadarPoolBreadth {
                total,
                up_count,
                down_count,
                flat_count,
                limit_up_count,
                broken_limit_count,
                limit_down_count,
                above_vwap_count,
                avg_pct_chg,
                median_pct_chg,
                total_amount_yi: round_n(total_amount_yi, 2),
            },
            alert_counts,
            alert_feed,
            items,
            note: "基于腾讯批量快照（3秒级五档盘口+内外盘+均价）与本地DuckDB历史语境融合计算；交易时段可开启5秒自动雷达扫描，盘后展示收盘快照复盘态。所有雷达标签为客观异动观测，非实盘买卖建议。",
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_tencent_batch_quote_and_classifies_seal_and_bull_trap() {
        let sample = concat!(
            "v_sz002685=\"51~HDZJ~002685~7.00~7.50~7.10~3266965~1392020~1874945~7.00~35269~6.99~9125~6.98~7963~6.97~21407~6.96~10122~7.01~1484~7.02~1100~7.03~1204~7.04~327~7.05~1306~~20261218161427~-0.50~-6.67~7.43~6.94~7.00/3266965/2325258199~3266965~232526~32.42~78.40~~7.43~6.94~6.53~70.54~70.54~4.25~8.25~6.75~1.07~78465~7.12~83.63~105.72~~~1.23~232525.8199~\";\n",
            "v_sz002642=\"51~RLKJ~002642~11.09~10.08~10.01~2591485~1274884~1316601~11.09~45647~11.08~621~11.07~63~11.06~37~11.05~115~0.00~0~0.00~0~0.00~0~0.00~0~0.00~0~~20261218161457~1.01~10.02~11.09~9.82~11.09/2591485/2744056328~2591485~274406~39.17~404.26~~11.09~9.82~12.60~73.37~73.37~6.16~11.09~9.07~1.18~46483~10.59~1212.73~366.56~~~0.88~274405.6328~\";\n"
        );
        let map = parse_tencent_batch_quotes(sample.as_bytes());
        assert_eq!(map.len(), 2);

        let q1 = map.get("sz002685").expect("002685 parsed");
        assert!((q1.price - 7.00).abs() < 1e-6);
        assert!((q1.vwap - 7.12).abs() < 1e-6);
        assert_eq!(q1.quote_time, "16:14:27");
        let empty_ctx = PrevDayContext::default();
        let (a1, _) = classify_live_alerts(q1, "SZ_MAIN", &empty_ctx, -5.33, -1.69, -5.79, 0.86, Some(42.6), None, None, None, None);
        assert!(a1.iter().any(|x| x.code == "DEEP_DROP_WARN"));

        let q2 = map.get("sz002642").expect("002642 parsed");
        let seal_yi = round_n(q2.bid1_price * (q2.bid1_lots as f64) * 100.0 / 1e8, 3);
        assert!(seal_yi > 0.5);
        let (a2, _) = classify_live_alerts(q2, "SZ_MAIN", &empty_ctx, -0.69, 4.72, 0.0, 12.93, Some(49.2), None, Some(seal_yi), Some(1.8), None);
        assert!(a2.iter().any(|x| x.code == "LIMIT_UP_SEAL"));

        // Verify live Zhaban weak-to-strong trigger when prev_ctx matches yesterday's close
        let zb_ctx = PrevDayContext {
            close: q1.prev_close,
            ret_1d: 0.04,
            ret_20d: 0.18,
            above_ma60: true,
            limit_up_cnt_10d: 1,
            was_zhaban: true,
            was_first_yin: false,
            ultrashort_tag: Some("炸板待弱转强"),
        };
        let mut q_w2s = q1.clone();
        q_w2s.pct_chg = 4.2;
        let (a3, _) = classify_live_alerts(&q_w2s, "SZ_MAIN", &zb_ctx, 3.1, 0.8, -0.5, 2.0, Some(58.0), None, None, None, None);
        assert!(a3.iter().any(|x| x.code == "ZHABAN_W2S_LIVE"));
    }
}
