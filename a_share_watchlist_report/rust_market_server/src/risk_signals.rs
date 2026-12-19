use std::path::Path;

use serde::Serialize;

use crate::db::{open_readonly, table_exists};
use crate::linkage::compute_latest_ar_snapshot;

#[derive(Debug, Clone, Serialize)]
pub struct MarketMajorSignal {
    pub code: &'static str,
    pub category: &'static str, // "DIVERGENCE" | "MARGIN" | "LINKAGE" | "SENTIMENT" | "LIQUIDITY"
    pub severity: &'static str, // "critical" | "warn" | "good" | "info"
    pub title: String,
    pub metric_badge: String,
    pub detail: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct MarginHistoryPoint {
    pub trade_date: i32,
    pub margin_balance_yi: f64,
    pub margin_buy_yi: f64,
    pub margin_buy_share_pct: Option<f64>,
    pub avg_maintenance_ratio: Option<f64>,
    pub margin_zscore_60d: Option<f64>,
}

#[derive(Debug, Clone, Serialize)]
pub struct MarginMarketOverview {
    pub as_of_date: i32,
    pub margin_balance_yi: f64,
    pub short_balance_yi: f64,
    pub margin_buy_yi: f64,
    pub margin_buy_share_pct: Option<f64>,
    pub avg_maintenance_ratio: Option<f64>,
    pub debt_investor_wan: Option<f64>,
    pub margin_balance_chg_1d_yi: Option<f64>,
    pub margin_balance_chg_5d_yi: Option<f64>,
    pub margin_zscore_60d: Option<f64>,
    pub margin_pct_rank_250d: Option<f64>,
    pub leverage_regime: &'static str,
    pub series: Vec<MarginHistoryPoint>,
}

#[derive(Debug, Clone, Serialize)]
pub struct MarginRiskStockRow {
    pub ts_code: String,
    pub symbol: String,
    pub name: String,
    pub board: String,
    pub margin_date: i32,
    pub close: f64,
    pub ret_5d_pct: f64,
    pub ret_20d_pct: Option<f64>,
    pub margin_balance_yi: f64,
    pub margin_buy_yi: f64,
    pub margin_net_buy_5d_yi: f64,
    pub margin_to_float_mv_pct: Option<f64>,
    pub margin_buy_to_amount_pct: Option<f64>,
    pub below_ma20: bool,
    pub risk_tag: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct RiskSignalsResponse {
    pub ok: bool,
    pub as_of_date: i32,
    pub ar_current: Option<f64>,
    pub ar_zscore: Option<f64>,
    pub ar_regime: Option<&'static str>,
    pub major_signals: Vec<MarketMajorSignal>,
    pub margin_market: Option<MarginMarketOverview>,
    pub margin_trap_stocks: Vec<MarginRiskStockRow>,
    pub margin_crowded_stocks: Vec<MarginRiskStockRow>,
    pub elapsed_ms: u64,
    pub note: &'static str,
}

fn r2(v: f64) -> f64 {
    (v * 100.0).round() / 100.0
}

pub fn query_risk_signals(db_path: &Path) -> Result<RiskSignalsResponse, String> {
    let t0 = std::time::Instant::now();
    let con = open_readonly(db_path)?;

    let as_of_date: i32 = con
        .query_row("SELECT MAX(trade_date) FROM market_metrics_daily", [], |r| r.get(0))
        .map_err(|e| format!("market_metrics_daily max date failed: {e}"))?;

    let mut major_signals: Vec<MarketMajorSignal> = Vec::new();

    // 1. Index vs Breadth Divergence + Liquidity Extreme + Sentiment Check
    let mut m_stmt = con
        .prepare(
            "SELECT m.trade_date, m.up_ratio, m.above_ma20_ratio, m.total_amount, m.amount_ma20,
                    m.limit_up_count, m.limit_down_count, m.prev_limit_up_next_ret,
                    df.dragon_bearish_index, df.dragon_regime_cn, df.a_kill_count
             FROM market_metrics_daily m
             LEFT JOIN dragon_feedback_daily df ON df.trade_date = m.trade_date
             WHERE m.trade_date <= ?
             ORDER BY m.trade_date DESC
             LIMIT 10",
        )
        .map_err(|e| format!("risk market metrics prepare failed: {e}"))?;

    struct MRow {
        dt: i32,
        up_ratio: f64,
        above_ma20: f64,
        amt: f64,
        amt_ma20: f64,
        zt: i32,
        dt_cnt: i32,
        prev_zt_ret: f64,
        loss_idx: Option<f64>,
        loss_regime: Option<String>,
        akill: Option<i32>,
    }

    let m_rows: Vec<MRow> = m_stmt
        .query_map([as_of_date], |r| {
            Ok(MRow {
                dt: r.get(0)?,
                up_ratio: r.get::<_, Option<f64>>(1)?.unwrap_or(0.5),
                above_ma20: r.get::<_, Option<f64>>(2)?.unwrap_or(0.5),
                amt: r.get::<_, Option<f64>>(3)?.unwrap_or(0.0),
                amt_ma20: r.get::<_, Option<f64>>(4)?.unwrap_or(0.0),
                zt: r.get::<_, Option<i32>>(5)?.unwrap_or(0),
                dt_cnt: r.get::<_, Option<i32>>(6)?.unwrap_or(0),
                prev_zt_ret: r.get::<_, Option<f64>>(7)?.unwrap_or(0.0),
                loss_idx: r.get(8)?,
                loss_regime: r.get(9)?,
                akill: r.get(10)?,
            })
        })
        .map_err(|e| format!("risk market metrics query failed: {e}"))?
        .flatten()
        .collect();

    // CSI 300 5d return
    let idx_ret_5d: Option<f64> = if table_exists(&con, "index_daily") {
        con.prepare(
            "SELECT close FROM index_daily
             WHERE ts_code = '000300.SH' AND trade_date <= ?
             ORDER BY trade_date DESC LIMIT 6",
        )
        .ok()
        .and_then(|mut s| {
            let cs: Vec<f64> = s.query_map([as_of_date], |r| r.get::<_, f64>(0)).ok()?.flatten().collect();
            if cs.len() >= 6 && cs[5] > 0.0 {
                Some((cs[0] / cs[5] - 1.0) * 100.0)
            } else {
                None
            }
        })
    } else {
        None
    };

    if let (Some(lat), Some(prev5)) = (m_rows.first(), m_rows.get(5)) {
        let breadth_chg = (lat.above_ma20 - prev5.above_ma20) * 100.0;
        if let Some(ir5) = idx_ret_5d {
            if ir5 >= 0.8 && breadth_chg <= -6.0 {
                major_signals.push(MarketMajorSignal {
                    code: "INDEX_BREADTH_BEAR_DIV",
                    category: "DIVERGENCE",
                    severity: "critical",
                    title: "大盘指数-市场广度顶背离预警（赚指数不赚钱）".to_string(),
                    metric_badge: format!("沪深300 {:+.2}% · MA20广度 {:+.1}%", ir5, breadth_chg),
                    detail: format!(
                        "近5日沪深300上涨 {:+.2}%，但全市场站上MA20个股占比反降 {:.1} 个百分点至 {:.1}%，权重护盘掩盖题材失血，警惕补跌风险。",
                        ir5,
                        breadth_chg,
                        lat.above_ma20 * 100.0
                    ),
                });
            } else if ir5 <= -1.2 && breadth_chg >= 4.0 && lat.prev_zt_ret > 0.0 {
                major_signals.push(MarketMajorSignal {
                    code: "SENTIMENT_BULL_DIV",
                    category: "DIVERGENCE",
                    severity: "good",
                    title: "情绪先行底背离观察（大盘弱但广度/接力回暖）".to_string(),
                    metric_badge: format!("沪深300 {:+.2}% · 昨板次日 {:+.2}%", ir5, lat.prev_zt_ret * 100.0),
                    detail: format!(
                        "近5日沪深300回调 {:+.2}%，但MA20广度逆势回升 {:+.1}%、昨日涨停今日均收益 {:+.2}%，短线资金已先于指数试探修复。",
                        ir5,
                        breadth_chg,
                        lat.prev_zt_ret * 100.0
                    ),
                });
            }
        }

        // Loss effect / Nuclear button alert
        if let Some(li) = lat.loss_idx {
            if li >= 65.0 {
                major_signals.push(MarketMajorSignal {
                    code: "LOSS_EFFECT_EXTREME",
                    category: "SENTIMENT",
                    severity: "critical",
                    title: format!("短线情绪进入【{}】高危区间", lat.loss_regime.as_deref().unwrap_or("重度亏钱效应")),
                    metric_badge: format!("亏钱效应 {:.1} · A杀 {}只 · 跌停 {}只", li, lat.akill.unwrap_or(0), lat.dt_cnt),
                    detail: format!(
                        "最新交易日({}) 亏钱效应指数达 {:.1}，全市场 A 杀个股 {} 只、跌停 {} 只、涨停 {} 只，严格控制追高接力仓位。",
                        lat.dt, li, lat.akill.unwrap_or(0), lat.dt_cnt, lat.zt
                    ),
                });
            } else if li <= 25.0 && lat.up_ratio >= 0.60 {
                major_signals.push(MarketMajorSignal {
                    code: "SENTIMENT_STRONG_BULL",
                    category: "SENTIMENT",
                    severity: "good",
                    title: "强正反馈赚钱效应窗口".to_string(),
                    metric_badge: format!("亏钱效应 {:.1} · 上涨占比 {:.0}%", li, lat.up_ratio * 100.0),
                    detail: format!(
                        "亏钱效应低至 {:.1}，上涨个股占比 {:.1}%，涨停 {} 只，容错率较高。",
                        li, lat.up_ratio * 100.0, lat.zt
                    ),
                });
            }
        }

        // Liquidity extreme check
        if lat.amt_ma20 > 0.0 {
            let amt_ratio = lat.amt / lat.amt_ma20;
            let amt_trillion = lat.amt / 1e12;
            if amt_ratio >= 1.35 {
                major_signals.push(MarketMajorSignal {
                    code: "LIQUIDITY_CLIMAX",
                    category: "LIQUIDITY",
                    severity: "warn",
                    title: "全市场放巨量异动（超20日均量35%+）".to_string(),
                    metric_badge: format!("{:.2}万亿 ({:.2}x 20日均)", amt_trillion, amt_ratio),
                    detail: "全市场成交额显著放量，高位需防多空剧烈分歧与筹码松动，低位则观察增量资金拐点。".to_string(),
                });
            } else if amt_ratio <= 0.72 {
                major_signals.push(MarketMajorSignal {
                    code: "LIQUIDITY_DRY",
                    category: "LIQUIDITY",
                    severity: "info",
                    title: "全市场缩量至地量区间（低于20日均量28%+）".to_string(),
                    metric_badge: format!("{:.2}万亿 ({:.2}x 20日均)", amt_trillion, amt_ratio),
                    detail: "市场交投显著萎缩，存量轮动下追高易回落，需等待放量方向选择。".to_string(),
                });
            }
        }
    }

    // 2. Systemic Linkage Absorption Ratio check
    let ar_snap = compute_latest_ar_snapshot(db_path);
    if let Some(ref ar) = ar_snap {
        if ar.ar_zscore >= 1.5 || ar.ar_current >= 0.84 {
            major_signals.push(MarketMajorSignal {
                code: "SYSTEMIC_AR_WARN",
                category: "LINKAGE",
                severity: "critical",
                title: "板块系统性吸收率 (PCA AR) 飙升警告".to_string(),
                metric_badge: format!("AR {:.1}% · Z={:+.2} · 均相关 {:.2}", ar.ar_current * 100.0, ar.ar_zscore, ar.avg_corr_current),
                detail: format!(
                    "全市场Top30活跃行业PCA吸收率达 {:.1}%（Z-Score {:+.2}），板块高度同质化抱团/齐跌，系统脆弱性上升。",
                    ar.ar_current * 100.0,
                    ar.ar_zscore
                ),
            });
        } else if ar.ar_current <= 0.58 {
            major_signals.push(MarketMajorSignal {
                code: "SYSTEMIC_AR_HEALTHY",
                category: "LINKAGE",
                severity: "info",
                title: "板块联动处于健康分化轮动区间".to_string(),
                metric_badge: format!("AR {:.1}% · 均相关 {:.2}", ar.ar_current * 100.0, ar.avg_corr_current),
                detail: "行业主成分解释度较低，市场呈现结构性主线轮动而非泥沙俱下，利于精选高Alpha板块。".to_string(),
            });
        }
    }

    // 3. Market-Wide Margin Financing Risk Dashboard
    let margin_market = if table_exists(&con, "margin_market_daily") {
        con.prepare(
            "SELECT mm.trade_date, mm.margin_balance_yi, mm.short_balance_yi, mm.margin_buy_yi,
                    mm.avg_maintenance_ratio, mm.debt_investor_count,
                    mm.margin_balance_chg_1d_yi, mm.margin_balance_chg_5d_yi,
                    mm.margin_zscore_60d, mm.margin_pct_rank_250d,
                    m.total_amount
             FROM margin_market_daily mm
             LEFT JOIN market_metrics_daily m ON m.trade_date = mm.trade_date
             ORDER BY mm.trade_date DESC
             LIMIT 60",
        )
        .ok()
        .and_then(|mut s| {
            let mut raw_rows: Vec<(
                i32,
                f64,
                f64,
                f64,
                Option<f64>,
                Option<f64>,
                Option<f64>,
                Option<f64>,
                Option<f64>,
                Option<f64>,
                Option<f64>,
            )> = s
                .query_map([], |r| {
                    Ok((
                        r.get(0)?,
                        r.get::<_, Option<f64>>(1)?.unwrap_or(0.0),
                        r.get::<_, Option<f64>>(2)?.unwrap_or(0.0),
                        r.get::<_, Option<f64>>(3)?.unwrap_or(0.0),
                        r.get(4)?,
                        r.get(5)?,
                        r.get(6)?,
                        r.get(7)?,
                        r.get(8)?,
                        r.get(9)?,
                        r.get(10)?,
                    ))
                })
                .ok()?
                .flatten()
                .collect();
            let lat = raw_rows.first()?.clone();
            raw_rows.reverse();

            let series: Vec<MarginHistoryPoint> = raw_rows
                .iter()
                .map(|row| {
                    let share = row.10.filter(|&a| a > 0.0).map(|a| r2(row.3 / (a / 1e8) * 100.0));
                    MarginHistoryPoint {
                        trade_date: row.0,
                        margin_balance_yi: r2(row.1),
                        margin_buy_yi: r2(row.3),
                        margin_buy_share_pct: share,
                        avg_maintenance_ratio: row.4.map(r2),
                        margin_zscore_60d: row.8.map(r2),
                    }
                })
                .collect();

            let lat_share = lat.10.filter(|&a| a > 0.0).map(|a| r2(lat.3 / (a / 1e8) * 100.0));
            let maint = lat.4.map(r2);
            let z60 = lat.8.map(r2);
            let pct250 = lat.9.map(r2);
            let chg5 = lat.7.map(r2);

            let leverage_regime = if maint.map(|m| m < 220.0).unwrap_or(false) {
                "担保比例偏低·防强平踩踏"
            } else if z60.map(|z| z >= 2.0).unwrap_or(false) || lat_share.map(|p| p >= 10.5).unwrap_or(false) {
                "融资盘杠杆过热拥挤"
            } else if chg5.map(|c| c <= -250.0).unwrap_or(false) {
                "融资盘快速去杠杆撤退"
            } else if pct250.map(|p| p >= 85.0).unwrap_or(false) {
                "两融余额高位运行"
            } else {
                "杠杆情绪平稳健康"
            };

            // Emit Margin Major Warnings
            if let Some(m_val) = maint {
                if m_val < 235.0 {
                    major_signals.push(MarketMajorSignal {
                        code: "MARGIN_COLLATERAL_WARN",
                        category: "MARGIN",
                        severity: if m_val < 215.0 { "critical" } else { "warn" },
                        title: format!("两融平均维持担保比例收窄 ({m_val:.1}%)"),
                        metric_badge: format!("担保比例 {:.1}% · 余额 {:.0}亿", m_val, lat.1),
                        detail: "官方全市场平均维持担保比例逼近警戒带，若市场继续回调易触发融资盘被动平仓多杀多。".to_string(),
                    });
                }
            }
            if z60.map(|z| z >= 1.8).unwrap_or(false) || lat_share.map(|s| s >= 10.0).unwrap_or(false) {
                major_signals.push(MarketMajorSignal {
                    code: "MARGIN_OVERHEAT",
                    category: "MARGIN",
                    severity: "warn",
                    title: "两融杠杆资金过热拥挤预警".to_string(),
                    metric_badge: format!(
                        "余额 {:.0}亿 (Z={:+.2}) · 买入占成交 {}",
                        lat.1,
                        z60.unwrap_or(0.0),
                        lat_share.map(|x| format!("{x:.1}%")).unwrap_or_else(|| "—".to_string())
                    ),
                    detail: format!(
                        "截至 {} 全市场融资余额达 {:.1} 亿元（近1年 {:.0}% 分位），杠杆情绪高企，一旦题材分歧易放大回调波动。",
                        lat.0,
                        lat.1,
                        pct250.unwrap_or(0.0)
                    ),
                });
            }
            if let Some(c5) = chg5 {
                if c5 <= -200.0 {
                    major_signals.push(MarketMajorSignal {
                        code: "MARGIN_DELEVERAGE",
                        category: "MARGIN",
                        severity: "critical",
                        title: format!("融资盘 5 日大幅净流出 ({c5:+.1}亿)"),
                        metric_badge: format!("5日净变动 {c5:+.1}亿 · 1日 {:+.1}亿", lat.6.unwrap_or(0.0)),
                        detail: "杠杆资金连续撤退去杠杆，对高弹性题材与高融资占比个股构成持续抛压。".to_string(),
                    });
                }
            }

            Some(MarginMarketOverview {
                as_of_date: lat.0,
                margin_balance_yi: r2(lat.1),
                short_balance_yi: r2(lat.2),
                margin_buy_yi: r2(lat.3),
                margin_buy_share_pct: lat_share,
                avg_maintenance_ratio: maint,
                debt_investor_wan: lat.5.map(|v| r2(v / 10_000.0)),
                margin_balance_chg_1d_yi: lat.6.map(r2),
                margin_balance_chg_5d_yi: chg5,
                margin_zscore_60d: z60,
                margin_pct_rank_250d: pct250,
                leverage_regime,
                series,
            })
        })
    } else {
        None
    };

    // 4. Stock-Level Margin Trap Risk & High Leverage Crowding Tables
    let mut margin_trap_stocks: Vec<MarginRiskStockRow> = Vec::new();
    let mut margin_crowded_stocks: Vec<MarginRiskStockRow> = Vec::new();

    if table_exists(&con, "margin_stock_daily") {
        let base_sql = "
            WITH ranked AS (
                SELECT ts_code, symbol, name, trade_date, margin_balance, margin_buy,
                       ROW_NUMBER() OVER (PARTITION BY ts_code ORDER BY trade_date DESC) AS rn_desc,
                       ROW_NUMBER() OVER (PARTITION BY ts_code ORDER BY trade_date ASC) AS rn_asc
                FROM margin_stock_daily
            ),
            lat_m AS (
                SELECT ts_code, symbol, name, trade_date AS margin_date,
                       margin_balance, margin_buy
                FROM ranked WHERE rn_desc = 1
            ),
            old_m AS (
                SELECT ts_code, margin_balance AS old_balance
                FROM ranked WHERE rn_asc = 1
            ),
            lat_f AS (
                SELECT sf.ts_code, sf.close, sf.ret_5d, sf.ret_20d, sf.amount, sf.float_mv,
                       sf.above_ma20, COALESCE(sb.board, '') AS board, COALESCE(sb.name, lm.name) AS stock_name
                FROM stock_factors_daily sf
                JOIN stock_basic sb ON sb.ts_code = sf.ts_code
                JOIN lat_m lm ON lm.ts_code = sf.ts_code
                WHERE sf.trade_date = ?
                  AND COALESCE(sb.is_st, FALSE) = FALSE
            )
            SELECT lm.ts_code, lm.symbol, lf.stock_name, lf.board, lm.margin_date,
                   lf.close, COALESCE(lf.ret_5d, 0.0), lf.ret_20d,
                   lm.margin_balance / 1e8 AS mb_yi,
                   COALESCE(lm.margin_buy, 0.0) / 1e8 AS buy_yi,
                   (lm.margin_balance - COALESCE(om.old_balance, lm.margin_balance)) / 1e8 AS net5_yi,
                   CASE WHEN lf.float_mv > 0 THEN lm.margin_balance / lf.float_mv * 100.0 ELSE NULL END AS mb_fmv_pct,
                   CASE WHEN lf.amount > 0 THEN COALESCE(lm.margin_buy, 0.0) / lf.amount * 100.0 ELSE NULL END AS buy_amt_pct,
                   NOT COALESCE(lf.above_ma20, TRUE) AS below_ma20
            FROM lat_m lm
            JOIN lat_f lf ON lf.ts_code = lm.ts_code
            LEFT JOIN old_m om ON om.ts_code = lm.ts_code
        ";

        // 4a. Trap list: 5d margin net inflow > 0.10亿 while 5d return <= -5% (leveraged buyers trapped!)
        let trap_sql = format!(
            "{base_sql}
             WHERE (lm.margin_balance - COALESCE(om.old_balance, lm.margin_balance)) / 1e8 >= 0.10
               AND COALESCE(lf.ret_5d, 0.0) <= -0.05
               AND lm.margin_balance / 1e8 >= 0.8
             ORDER BY (COALESCE(lf.ret_5d, 0.0) * (lm.margin_balance - COALESCE(om.old_balance, lm.margin_balance)) / 1e8) ASC
             LIMIT 20"
        );
        if let Ok(mut st) = con.prepare(&trap_sql) {
            if let Ok(iter) = st.query_map([as_of_date], |r| {
                let ret5 = r.get::<_, f64>(6)? * 100.0;
                let net5 = r.get::<_, f64>(10)?;
                let below = r.get::<_, bool>(13)?;
                let tag = if below && ret5 <= -8.0 {
                    "融资逆势抄底深套·破MA20".to_string()
                } else {
                    "融资逆势加仓被套".to_string()
                };
                Ok(MarginRiskStockRow {
                    ts_code: r.get(0)?,
                    symbol: r.get(1)?,
                    name: r.get(2)?,
                    board: r.get(3)?,
                    margin_date: r.get(4)?,
                    close: r2(r.get(5)?),
                    ret_5d_pct: r2(ret5),
                    ret_20d_pct: r.get::<_, Option<f64>>(7)?.map(|v| r2(v * 100.0)),
                    margin_balance_yi: r2(r.get(8)?),
                    margin_buy_yi: r2(r.get(9)?),
                    margin_net_buy_5d_yi: r2(net5),
                    margin_to_float_mv_pct: r.get::<_, Option<f64>>(11)?.map(r2),
                    margin_buy_to_amount_pct: r.get::<_, Option<f64>>(12)?.map(r2),
                    below_ma20: below,
                    risk_tag: tag,
                })
            }) {
                margin_trap_stocks = iter.flatten().collect();
            }
        }

        // 4b. High Leverage Crowding list: top margin_balance / float_mv %
        let crowd_sql = format!(
            "{base_sql}
             WHERE lf.float_mv > 1e9
               AND lm.margin_balance / lf.float_mv * 100.0 >= 4.0
               AND lm.margin_balance / 1e8 >= 1.0
             ORDER BY mb_fmv_pct DESC
             LIMIT 20"
        );
        if let Ok(mut st) = con.prepare(&crowd_sql) {
            if let Ok(iter) = st.query_map([as_of_date], |r| {
                let fmv_pct = r.get::<_, Option<f64>>(11)?.map(r2);
                let ret5 = r.get::<_, f64>(6)? * 100.0;
                let below = r.get::<_, bool>(13)?;
                let tag = if fmv_pct.unwrap_or(0.0) >= 8.0 && ret5 < 0.0 {
                    "高杠杆拥挤+回调风险".to_string()
                } else if fmv_pct.unwrap_or(0.0) >= 8.0 {
                    "极高杠杆拥挤".to_string()
                } else {
                    "高融资占比标的".to_string()
                };
                Ok(MarginRiskStockRow {
                    ts_code: r.get(0)?,
                    symbol: r.get(1)?,
                    name: r.get(2)?,
                    board: r.get(3)?,
                    margin_date: r.get(4)?,
                    close: r2(r.get(5)?),
                    ret_5d_pct: r2(ret5),
                    ret_20d_pct: r.get::<_, Option<f64>>(7)?.map(|v| r2(v * 100.0)),
                    margin_balance_yi: r2(r.get(8)?),
                    margin_buy_yi: r2(r.get(9)?),
                    margin_net_buy_5d_yi: r2(r.get(10)?),
                    margin_to_float_mv_pct: fmv_pct,
                    margin_buy_to_amount_pct: r.get::<_, Option<f64>>(12)?.map(r2),
                    below_ma20: below,
                    risk_tag: tag,
                })
            }) {
                margin_crowded_stocks = iter.flatten().collect();
            }
        }
    }

    // Sort major signals: critical -> warn -> good -> info
    major_signals.sort_by_key(|s| match s.severity {
        "critical" => 0,
        "warn" => 1,
        "good" => 2,
        _ => 3,
    });

    Ok(RiskSignalsResponse {
        ok: true,
        as_of_date,
        ar_current: ar_snap.as_ref().map(|a| a.ar_current),
        ar_zscore: ar_snap.as_ref().map(|a| a.ar_zscore),
        ar_regime: ar_snap.as_ref().map(|a| a.ar_regime),
        major_signals,
        margin_market,
        margin_trap_stocks,
        margin_crowded_stocks,
        elapsed_ms: t0.elapsed().as_millis() as u64,
        note: "重大预警融合全市场指数-广度背离、官方中证金融两融维持担保比例、沪深个股两融明细(T+1官方口径)与PCA板块吸收率，仅作客观风险研究参考。",
    })
}
