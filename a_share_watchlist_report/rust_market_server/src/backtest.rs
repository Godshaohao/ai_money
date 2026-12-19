use std::collections::{BTreeMap, HashMap};
use std::path::Path;
use std::time::Instant;

use rayon::prelude::*;
use serde::Serialize;

use crate::db::{open_readonly, table_exists};

#[derive(Debug, Clone, Copy, Serialize)]
pub struct BacktestCosts {
    pub commission_rate: f64,
    pub stamp_duty_rate: f64,
    pub slippage_rate: f64,
    pub round_trip_cost_pct: f64,
}

impl Default for BacktestCosts {
    fn default() -> Self {
        let c = 0.00025;
        let s = 0.0005;
        let sl = 0.0010;
        let rt = (2.0 * c + s + 2.0 * sl) * 100.0;
        Self {
            commission_rate: c,
            stamp_duty_rate: s,
            slippage_rate: sl,
            round_trip_cost_pct: (rt * 1000.0).round() / 1000.0,
        }
    }
}

impl BacktestCosts {
    /// Conservative ETF / Index timing round-trip cost (no stamp duty in A-share ETFs: 0.025%*2 + 0.05%*2 = 0.15%)
    pub fn etf_index() -> Self {
        let c = 0.00025;
        let s = 0.0;
        let sl = 0.0005;
        let rt = (2.0 * c + s + 2.0 * sl) * 100.0;
        Self {
            commission_rate: c,
            stamp_duty_rate: s,
            slippage_rate: sl,
            round_trip_cost_pct: (rt * 1000.0).round() / 1000.0,
        }
    }
}

#[derive(Debug, Clone, Serialize)]
pub struct StrategyMeta {
    pub id: &'static str,
    pub name: &'static str,
    pub category: &'static str,
    pub description: &'static str,
}

pub enum StrategyKind {
    /// Standard per-stock WHERE predicate directly on stock_factors_daily (sf), stock_basic (sb), stock_status_snapshot (ss)
    StockSimple(&'static str),
    /// Per-stock SQL CTE that produces (trade_date, ts_code) signal keys with causal window functions (4 params: warm_start, eff_end, start_date, eff_end)
    StockCustomCte(&'static str),
    /// Ultra-short causal 9:25 auction-gap triggered strategy: SQL produces candidate (trade_date, ts_code) on day T (2 params: start_date, eff_end),
    /// and T+1 9:25 open gap (hfq_open[T+1]/hfq_close[T]-1) must fall in [min_gap, max_gap] to place order at T+1 open.
    StockAuctionGap {
        sql: &'static str,
        min_gap: f64,
        max_gap: f64,
        note: &'static str,
    },
    /// Guangda Securities RSRS modified slope timing on CSI 300 (000300.SH)
    RsrsTiming,
    /// Industry board R^2-weighted 20d log-slope momentum rotation on board_daily
    BoardMomentumRotation,
}

pub fn strategy_spec(id: &str) -> Option<(StrategyMeta, StrategyKind)> {
    match id {
        "pullback_low_absorb" => Some((
            StrategyMeta {
                id: "pullback_low_absorb",
                name: "强势趋势低吸回踩",
                category: "波段低吸",
                description: "20日强趋势(百分位>=80%) + 站上MA60 + MA20上行 + 缩量回踩[-12%,-4%] + 5日均额>=3亿",
            },
            StrategyKind::StockSimple(
                "sf.ret_20d_pct_rank >= 0.80 AND sf.above_ma60 = TRUE AND sf.ma20_slope_5d > 0.005 \
                 AND sf.drawdown_from_20d_high BETWEEN -0.12 AND -0.04 AND sf.vol_ratio_5d <= 0.85 \
                 AND sf.amount_ma5 >= 3e8 AND sf.is_limit_up = FALSE AND sf.is_limit_down = FALSE \
                 AND COALESCE(ss.is_st, sb.is_st, FALSE) = FALSE",
            ),
        )),
        "breakout_momentum" => Some((
            StrategyMeta {
                id: "breakout_momentum",
                name: "放量20日新高突破",
                category: "形态突破",
                description: "突破前20日最高价 + MA5/20/60多头 + 放量(量比>=1.5) + 成交额>=5亿 + 非涨停",
            },
            StrategyKind::StockSimple(
                "sf.breakout_20d = TRUE AND sf.above_ma5 = TRUE AND sf.above_ma20 = TRUE AND sf.above_ma60 = TRUE \
                 AND sf.vol_ratio_5d >= 1.5 AND sf.amount >= 5e8 AND sf.is_limit_up = FALSE \
                 AND COALESCE(ss.is_st, sb.is_st, FALSE) = FALSE",
            ),
        )),
        "first_to_second" => Some((
            StrategyMeta {
                id: "first_to_second",
                name: "首板接力 (一进二)",
                category: "短线战法",
                description: "T日非ST、非一字首板涨停(成交额>=2亿)，T+1开盘非涨停时介入",
            },
            StrategyKind::StockSimple(
                "sf.streak_limit_up = 1 AND sf.body_ratio IS NOT NULL AND sf.amount >= 2e8 \
                 AND COALESCE(ss.is_st, sb.is_st, FALSE) = FALSE",
            ),
        )),
        "second_to_third" => Some((
            StrategyMeta {
                id: "second_to_third",
                name: "二板接力 (二进三)",
                category: "短线战法",
                description: "T日非ST二连板涨停(成交额>=3亿)，T+1开盘非涨停时介入",
            },
            StrategyKind::StockSimple(
                "sf.streak_limit_up = 2 AND sf.amount >= 3e8 AND COALESCE(ss.is_st, sb.is_st, FALSE) = FALSE",
            ),
        )),
        "pocket_pivot_rps" => Some((
            StrategyMeta {
                id: "pocket_pivot_rps",
                name: "陶博士 RPS + 口袋支点",
                category: "动量启动",
                description: "120日/60日RPS>=85% + MA20>MA60多头 + 放量收阳且当日成交量>近10日全部下跌日最大量 + 成交额>=3亿",
            },
            StrategyKind::StockCustomCte(
                "WITH win AS (
                    SELECT
                        sf.trade_date,
                        sf.ts_code,
                        sf.volume,
                        sf.amount,
                        sf.close,
                        sf.ret_1d,
                        sf.ret_60d,
                        sf.ret_120d,
                        sf.ret_20d_pct_rank,
                        sf.ma20,
                        sf.ma60,
                        sf.above_ma20,
                        sf.above_ma60,
                        sf.drawdown_from_20d_high,
                        sf.is_limit_up,
                        COALESCE(ss.is_st, sb.is_st, FALSE) AS is_st,
                        MAX(CASE WHEN sf.ret_1d < 0 THEN sf.volume ELSE 0 END) OVER (
                            PARTITION BY sf.ts_code ORDER BY sf.trade_date ROWS BETWEEN 10 PRECEDING AND 1 PRECEDING
                        ) AS max_down_vol_10d
                    FROM stock_factors_daily sf
                    LEFT JOIN stock_basic sb ON sb.ts_code = sf.ts_code
                    LEFT JOIN stock_status_snapshot ss ON ss.ts_code = sf.ts_code AND ss.snapshot_date = sf.trade_date
                    WHERE sf.trade_date BETWEEN ? AND ?
                ),
                ranked AS (
                    SELECT
                        *,
                        PERCENT_RANK() OVER (PARTITION BY trade_date ORDER BY ret_120d) AS rps_120,
                        PERCENT_RANK() OVER (PARTITION BY trade_date ORDER BY ret_60d) AS rps_60
                    FROM win
                    WHERE trade_date BETWEEN ? AND ?
                )
                SELECT trade_date, ts_code
                FROM ranked
                WHERE is_st = FALSE
                  AND (rps_120 >= 0.85 OR rps_60 >= 0.85)
                  AND COALESCE(ret_20d_pct_rank, 0) >= 0.70
                  AND above_ma20 = TRUE AND above_ma60 = TRUE AND ma20 > ma60
                  AND ret_1d >= 0.025 AND is_limit_up = FALSE
                  AND max_down_vol_10d > 0 AND volume > max_down_vol_10d
                  AND drawdown_from_20d_high >= -0.10
                  AND close <= ma20 * 1.15
                  AND amount >= 3e8",
            ),
        )),
        "vcp_breakout" => Some((
            StrategyMeta {
                id: "vcp_breakout",
                name: "Minervini VCP 波动收缩突破",
                category: "形态突破",
                description: "Stage2多头(MA20>MA60>MA120) + 52周高位(pos250>=70%) + 10日波动率较20日收缩<78% + 放量突破20日高点",
            },
            StrategyKind::StockSimple(
                "sf.above_ma20 = TRUE AND sf.above_ma60 = TRUE AND sf.ma20 > sf.ma60 AND sf.ma60 > sf.ma120 \
                 AND sf.ma20_slope_5d > 0 AND COALESCE(sf.pos_250d, 0) >= 0.70 \
                 AND sf.volatility_10d IS NOT NULL AND sf.volatility_20d > 0 \
                 AND sf.volatility_10d < sf.volatility_20d * 0.78 \
                 AND sf.breakout_20d = TRUE AND sf.ret_1d >= 0.02 AND sf.is_limit_up = FALSE \
                 AND sf.vol_ratio_5d >= 1.35 AND sf.amount >= 3e8 \
                 AND COALESCE(ss.is_st, sb.is_st, FALSE) = FALSE",
            ),
        )),
        "limit_up_pullback" => Some((
            StrategyMeta {
                id: "limit_up_pullback",
                name: "涨停回马枪 / 龙头首阴低吸",
                category: "短线战法",
                description: "近10日曾涨停 + 缩量回调(量比<=0.80)距20日高点[-15%,-5%] + 站上MA20且近MA10支撑 + 5日均额>=3亿",
            },
            StrategyKind::StockSimple(
                "sf.limit_up_cnt_10d >= 1 AND sf.is_limit_up = FALSE AND sf.is_limit_down = FALSE \
                 AND sf.drawdown_from_20d_high BETWEEN -0.15 AND -0.05 \
                 AND sf.vol_ratio_5d <= 0.80 AND sf.above_ma20 = TRUE \
                 AND sf.ma10 IS NOT NULL AND sf.close >= sf.ma10 * 0.98 \
                 AND sf.amount_ma5 >= 3e8 AND COALESCE(ss.is_st, sb.is_st, FALSE) = FALSE",
            ),
        )),
        "short_term_reversal" => Some((
            StrategyMeta {
                id: "short_term_reversal",
                name: "5日超跌缩量反转",
                category: "均值回归",
                description: "中期站上MA60 + 5日跌幅全市场后10%且<=-8% + 当日收阳或长下影企稳 + 5日均额>=3亿",
            },
            StrategyKind::StockCustomCte(
                "WITH ranked AS (
                    SELECT
                        sf.trade_date,
                        sf.ts_code,
                        sf.ret_1d,
                        sf.ret_5d,
                        sf.above_ma60,
                        sf.amount_ma5,
                        sf.is_limit_up,
                        sf.is_limit_down,
                        sf.lower_shadow_ratio,
                        COALESCE(ss.is_st, sb.is_st, FALSE) AS is_st,
                        PERCENT_RANK() OVER (PARTITION BY sf.trade_date ORDER BY sf.ret_5d) AS ret5_rank
                    FROM stock_factors_daily sf
                    LEFT JOIN stock_basic sb ON sb.ts_code = sf.ts_code
                    LEFT JOIN stock_status_snapshot ss ON ss.ts_code = sf.ts_code AND ss.snapshot_date = sf.trade_date
                    WHERE sf.trade_date BETWEEN ? AND ?
                )
                SELECT trade_date, ts_code
                FROM ranked
                WHERE trade_date BETWEEN ? AND ?
                  AND is_st = FALSE
                  AND above_ma60 = TRUE
                  AND ret5_rank <= 0.10
                  AND ret_5d <= -0.08
                  AND (ret_1d >= 0.0 OR COALESCE(lower_shadow_ratio, 0) >= 0.45)
                  AND is_limit_up = FALSE AND is_limit_down = FALSE
                  AND amount_ma5 >= 3e8",
            ),
        )),
        "rsrs_timing" => Some((
            StrategyMeta {
                id: "rsrs_timing",
                name: "光大金工 RSRS 修正斜率择时",
                category: "大盘择时",
                description: "沪深300(000300.SH) 18日High~Low斜率经600日标准化×R²；>0.7次日开盘做多，<-0.7次日开盘空仓(0.15%ETF摩擦)",
            },
            StrategyKind::RsrsTiming,
        )),
        "board_momentum_rotation" => Some((
            StrategyMeta {
                id: "board_momentum_rotation",
                name: "行业板块 R² 加权斜率轮动",
                category: "动量轮动",
                description: "TDX一级行业20日对数价格年化斜率×R²，每hold_days日切换至正动量Top3行业(T+1开盘建仓，0.30%保守摩擦)",
            },
            StrategyKind::BoardMomentumRotation,
        )),
        "chinext_20cm_panic_rebound" => Some((
            StrategyMeta {
                id: "chinext_20cm_panic_rebound",
                name: "20cm 创业板强势股恐慌低开反抽",
                category: "超短战法",
                description: "创业板300强势基因(近10日涨停或20日涨>=20%且站上MA60)+T日急跌<=-5%+T+1竞价恐慌低开[-6%,-1.5%]承接(建议H=1隔日超短)",
            },
            StrategyKind::StockAuctionGap {
                sql: "SELECT sf.trade_date, sf.ts_code
                      FROM stock_factors_daily sf
                      LEFT JOIN stock_basic sb ON sb.ts_code = sf.ts_code
                      LEFT JOIN stock_status_snapshot ss ON ss.ts_code = sf.ts_code AND ss.snapshot_date = sf.trade_date
                      WHERE sf.trade_date BETWEEN ? AND ?
                        AND COALESCE(ss.is_st, sb.is_st, FALSE) = FALSE
                        AND sf.board = 'CHINEXT'
                        AND (sf.limit_up_cnt_10d >= 1 OR sf.ret_20d >= 0.20)
                        AND sf.ret_1d <= -0.05
                        AND sf.is_limit_down = FALSE
                        AND sf.above_ma60 = TRUE
                        AND sf.amount_ma5 >= 3e8",
                min_gap: -0.060,
                max_gap: -0.015,
                note: "严格因果 9:25 竞价低开 [-6.0%, -1.5%] 触发 · 推荐持仓 H=1 隔日超短",
            },
        )),
        "bull_crash_open_rebound" => Some((
            StrategyMeta {
                id: "bull_crash_open_rebound",
                name: "多头趋势急杀隔夜错杀反抽",
                category: "超短战法",
                description: "中期多头(站上MA60且20日涨幅前30%)+T日非跌停急杀<=-6%+T+1竞价低开[-5%,-1%]逆势承接(建议H=1隔日超短)",
            },
            StrategyKind::StockAuctionGap {
                sql: "SELECT sf.trade_date, sf.ts_code
                      FROM stock_factors_daily sf
                      LEFT JOIN stock_basic sb ON sb.ts_code = sf.ts_code
                      LEFT JOIN stock_status_snapshot ss ON ss.ts_code = sf.ts_code AND ss.snapshot_date = sf.trade_date
                      WHERE sf.trade_date BETWEEN ? AND ?
                        AND COALESCE(ss.is_st, sb.is_st, FALSE) = FALSE
                        AND sf.above_ma60 = TRUE
                        AND sf.ret_20d_pct_rank >= 0.70
                        AND sf.ret_1d <= -0.06
                        AND sf.is_limit_down = FALSE
                        AND sf.amount_ma5 >= 3e8",
                min_gap: -0.050,
                max_gap: -0.010,
                note: "严格因果 9:25 竞价低开 [-5.0%, -1.0%] 触发 · 推荐持仓 H=1 隔日超短",
            },
        )),
        "ice_point_anti_nuclear" => Some((
            StrategyMeta {
                id: "ice_point_anti_nuclear",
                name: "情绪冰点强势股反核低吸",
                category: "超短战法",
                description: "全市场情绪冰点(亏钱效应>=55或上涨家数<=25%)+近10日涨停基因且MA60上+T日跌<=-4%+T+1竞价低开[-5%,-1%]博弈冰点修复",
            },
            StrategyKind::StockAuctionGap {
                sql: "SELECT sf.trade_date, sf.ts_code
                      FROM stock_factors_daily sf
                      LEFT JOIN stock_basic sb ON sb.ts_code = sf.ts_code
                      LEFT JOIN stock_status_snapshot ss ON ss.ts_code = sf.ts_code AND ss.snapshot_date = sf.trade_date
                      LEFT JOIN dragon_feedback_daily df ON df.trade_date = sf.trade_date
                      LEFT JOIN market_metrics_daily mm ON mm.trade_date = sf.trade_date
                      WHERE sf.trade_date BETWEEN ? AND ?
                        AND COALESCE(ss.is_st, sb.is_st, FALSE) = FALSE
                        AND (COALESCE(df.dragon_bearish_index, 0.0) >= 55.0 OR COALESCE(mm.up_ratio, 1.0) <= 0.25)
                        AND sf.limit_up_cnt_10d >= 1
                        AND sf.ret_1d <= -0.04
                        AND sf.is_limit_down = FALSE
                        AND sf.above_ma60 = TRUE
                        AND sf.amount_ma5 >= 3e8",
                min_gap: -0.050,
                max_gap: -0.010,
                note: "严格因果 9:25 竞价低开 [-5.0%, -1.0%] + 情绪冰点共振 · 推荐 H=1",
            },
        )),
        "zhaban_weak_to_strong" => Some((
            StrategyMeta {
                id: "zhaban_weak_to_strong",
                name: "炸板次日竞价弱转强",
                category: "超短战法",
                description: "T日盘中触及涨停但炸板未封(站上MA20/MA60且成交>=3亿)+T+1集合竞价超预期高开[+1.5%,+6.0%](非一字可成交)",
            },
            StrategyKind::StockAuctionGap {
                sql: "SELECT sf.trade_date, sf.ts_code
                      FROM stock_factors_daily sf
                      JOIN daily_bar db ON db.ts_code = sf.ts_code AND db.trade_date = sf.trade_date
                      LEFT JOIN stock_basic sb ON sb.ts_code = sf.ts_code
                      LEFT JOIN stock_status_snapshot ss ON ss.ts_code = sf.ts_code AND ss.snapshot_date = sf.trade_date
                      WHERE sf.trade_date BETWEEN ? AND ?
                        AND COALESCE(ss.is_st, sb.is_st, FALSE) = FALSE
                        AND sf.is_limit_up = FALSE AND sf.is_limit_down = FALSE
                        AND sf.close > 0 AND (1.0 + sf.ret_1d) > 0.1
                        AND db.high >= (sf.close / (1.0 + sf.ret_1d)) * CASE WHEN sf.board = 'CHINEXT' THEN 1.195 ELSE 1.096 END
                        AND sf.above_ma20 = TRUE AND sf.above_ma60 = TRUE
                        AND sf.amount >= 3e8",
                min_gap: 0.015,
                max_gap: 0.060,
                note: "严格因果 9:25 竞价超预期高开 [+1.5%, +6.0%] 触发 · 推荐 H=1 隔日超短",
            },
        )),
        "leader_first_yin_open" => Some((
            StrategyMeta {
                id: "leader_first_yin_open",
                name: "真·连板龙头首阴反核承接",
                category: "超短战法",
                description: "严格2板及以上连板龙头首次断板分歧(非涨跌停、成交>=3亿)+T+1竞价恐慌低开[-6%,-1.5%]博弈高标反抽(强周期对照)",
            },
            StrategyKind::StockAuctionGap {
                sql: "SELECT sf.trade_date, sf.ts_code
                      FROM stock_factors_daily sf
                      LEFT JOIN stock_basic sb ON sb.ts_code = sf.ts_code
                      LEFT JOIN stock_status_snapshot ss ON ss.ts_code = sf.ts_code AND ss.snapshot_date = sf.trade_date
                      WHERE sf.trade_date BETWEEN ? AND ?
                        AND COALESCE(ss.is_st, sb.is_st, FALSE) = FALSE
                        AND sf.prev_streak_limit_up >= 2
                        AND sf.is_limit_up = FALSE AND sf.is_limit_down = FALSE
                        AND sf.ret_1d BETWEEN -0.08 AND 0.02
                        AND sf.amount >= 3e8",
                min_gap: -0.060,
                max_gap: -0.015,
                note: "严格因果 9:25 竞价低开 [-6.0%, -1.5%] 触发 · 游资高标首阴基准对照",
            },
        )),
        _ => None,
    }
}

pub fn all_strategy_ids() -> [&'static str; 15] {
    [
        "chinext_20cm_panic_rebound",
        "bull_crash_open_rebound",
        "ice_point_anti_nuclear",
        "zhaban_weak_to_strong",
        "leader_first_yin_open",
        "rsrs_timing",
        "board_momentum_rotation",
        "pocket_pivot_rps",
        "vcp_breakout",
        "limit_up_pullback",
        "short_term_reversal",
        "pullback_low_absorb",
        "breakout_momentum",
        "first_to_second",
        "second_to_third",
    ]
}

pub fn list_strategies() -> Vec<StrategyMeta> {
    all_strategy_ids()
        .into_iter()
        .filter_map(|id| strategy_spec(id).map(|(m, _)| m))
        .collect()
}

#[derive(Debug, Clone)]
pub struct SignalRow {
    pub signal_date: i32,
    pub expected_entry_date: i32,
    pub ts_code: String,
    pub cycle_state: String,
    pub loss_regime: String,
}

#[derive(Debug, Clone)]
pub struct SymbolBars {
    pub dates: Vec<i32>,
    pub hfq_open: Vec<f64>,
    pub hfq_close: Vec<f64>,
    pub unbuyable_open: Vec<bool>,
    pub one_word_ld: Vec<bool>,
}

#[derive(Debug, Clone)]
pub struct TradeResult {
    pub signal_date: i32,
    pub cycle_state: String,
    pub loss_regime: String,
    pub net_ret: f64,
}

#[derive(Debug, Clone, Serialize)]
pub struct ReturnSummary {
    pub trades: usize,
    pub win_rate_pct: Option<f64>,
    pub mean_net_ret_pct: Option<f64>,
    pub median_net_ret_pct: Option<f64>,
    pub profit_factor: Option<f64>,
    pub max_loss_pct: Option<f64>,
    pub max_gain_pct: Option<f64>,
    pub std_ret_pct: Option<f64>,
    pub sharpe_per_trade: Option<f64>,
}

#[derive(Debug, Clone, Serialize)]
pub struct ExecutionAudit {
    pub total_signals: usize,
    pub filled_trades: usize,
    pub blocked_limit_up_open: usize,
    pub blocked_suspended: usize,
    pub blocked_no_exit_horizon: usize,
    pub delayed_limit_down_exits: usize,
    pub fill_rate_pct: f64,
}

#[derive(Debug, Clone, Serialize)]
pub struct HorizonSweepPoint {
    pub hold_days: usize,
    pub filled_trades: usize,
    pub win_rate_pct: Option<f64>,
    pub mean_net_ret_pct: Option<f64>,
    pub median_net_ret_pct: Option<f64>,
    pub profit_factor: Option<f64>,
    pub sharpe_per_trade: Option<f64>,
}

#[derive(Debug, Clone, Serialize)]
pub struct BacktestResponse {
    pub ok: bool,
    pub engine: &'static str,
    pub strategy: String,
    pub strategy_name: String,
    pub category: String,
    pub description: String,
    pub extra_note: Option<String>,
    pub start_date: i32,
    pub end_date: i32,
    pub hold_days: usize,
    pub oos_split_date: i32,
    pub max_loss_effect: Option<f64>,
    pub costs: BacktestCosts,
    pub execution_audit: ExecutionAudit,
    pub overall: ReturnSummary,
    pub in_sample: ReturnSummary,
    pub out_of_sample: ReturnSummary,
    pub by_market_cycle: BTreeMap<String, ReturnSummary>,
    pub by_loss_regime: BTreeMap<String, ReturnSummary>,
    pub horizon_sweep: Vec<HorizonSweepPoint>,
    pub elapsed_ms: u128,
}

#[derive(Debug, Clone, Serialize)]
pub struct ArenaStrategyRow {
    pub strategy: String,
    pub strategy_name: String,
    pub category: String,
    pub description: String,
    pub extra_note: Option<String>,
    pub round_trip_cost_pct: f64,
    pub total_signals: usize,
    pub filled_trades: usize,
    pub fill_rate_pct: f64,
    pub blocked_limit_up_open: usize,
    pub overall: ReturnSummary,
    pub in_sample: ReturnSummary,
    pub out_of_sample: ReturnSummary,
    pub elapsed_ms: u128,
}

#[derive(Debug, Clone, Serialize)]
pub struct BacktestCompareResponse {
    pub ok: bool,
    pub engine: &'static str,
    pub start_date: i32,
    pub end_date: i32,
    pub hold_days: usize,
    pub oos_split_date: i32,
    pub max_loss_effect: Option<f64>,
    pub strategies: Vec<ArenaStrategyRow>,
    pub total_elapsed_ms: u128,
}

fn round_n(v: f64, digits: i32) -> f64 {
    let m = 10_f64.powi(digits);
    (v * m).round() / m
}

pub fn summarize_returns(rets: &[f64]) -> ReturnSummary {
    if rets.is_empty() {
        return ReturnSummary {
            trades: 0,
            win_rate_pct: None,
            mean_net_ret_pct: None,
            median_net_ret_pct: None,
            profit_factor: None,
            max_loss_pct: None,
            max_gain_pct: None,
            std_ret_pct: None,
            sharpe_per_trade: None,
        };
    }

    let n = rets.len();
    let mut sum = 0.0;
    let mut wins = 0usize;
    let mut gross_win = 0.0;
    let mut gross_loss = 0.0;
    let mut min_r = f64::INFINITY;
    let mut max_r = f64::NEG_INFINITY;

    for &r in rets {
        sum += r;
        if r > 0.0 {
            wins += 1;
            gross_win += r;
        } else if r < 0.0 {
            gross_loss += -r;
        }
        if r < min_r {
            min_r = r;
        }
        if r > max_r {
            max_r = r;
        }
    }

    let mean = sum / (n as f64);
    let mut sorted = rets.to_vec();
    sorted.sort_by(|a, b| a.total_cmp(b));
    let median = if n % 2 == 1 {
        sorted[n / 2]
    } else {
        0.5 * (sorted[n / 2 - 1] + sorted[n / 2])
    };

    let std = if n > 1 {
        let var = rets.iter().map(|r| (r - mean).powi(2)).sum::<f64>() / ((n - 1) as f64);
        var.sqrt()
    } else {
        0.0
    };

    let pf = if gross_loss > 1e-12 {
        Some(round_n(gross_win / gross_loss, 3))
    } else if gross_win > 0.0 {
        Some(999.0)
    } else {
        None
    };

    let sharpe = if std > 1e-12 {
        Some(round_n(mean / std, 3))
    } else {
        None
    };

    ReturnSummary {
        trades: n,
        win_rate_pct: Some(round_n((wins as f64) / (n as f64) * 100.0, 2)),
        mean_net_ret_pct: Some(round_n(mean * 100.0, 3)),
        median_net_ret_pct: Some(round_n(median * 100.0, 3)),
        profit_factor: pf,
        max_loss_pct: Some(round_n(min_r * 100.0, 2)),
        max_gain_pct: Some(round_n(max_r * 100.0, 2)),
        std_ret_pct: Some(round_n(std * 100.0, 3)),
        sharpe_per_trade: sharpe,
    }
}

pub fn simulate_signals(
    signals: &[SignalRow],
    sym_bars: &HashMap<String, SymbolBars>,
    hold_days: usize,
    costs: BacktestCosts,
    max_exit_delay_days: usize,
) -> (Vec<TradeResult>, ExecutionAudit) {
    simulate_signals_ex(signals, sym_bars, hold_days, costs, max_exit_delay_days, None)
}

pub fn simulate_signals_ex(
    signals: &[SignalRow],
    sym_bars: &HashMap<String, SymbolBars>,
    hold_days: usize,
    costs: BacktestCosts,
    max_exit_delay_days: usize,
    open_gap_range: Option<(f64, f64)>,
) -> (Vec<TradeResult>, ExecutionAudit) {
    let buy_mult = 1.0 + costs.commission_rate + costs.slippage_rate;
    let sell_mult = 1.0 - costs.commission_rate - costs.stamp_duty_rate - costs.slippage_rate;

    let mut triggered_signals = 0usize;
    let mut blocked_suspended = 0usize;
    let mut blocked_limit_up = 0usize;
    let mut blocked_no_exit_horizon = 0usize;
    let mut delayed_limit_down_exits = 0usize;
    let mut trades = Vec::with_capacity(signals.len());

    for sig in signals {
        let Some(bars) = sym_bars.get(&sig.ts_code) else {
            if open_gap_range.is_none() {
                triggered_signals += 1;
                blocked_suspended += 1;
            }
            continue;
        };

        let Ok(pos) = bars.dates.binary_search(&sig.expected_entry_date) else {
            if open_gap_range.is_none() {
                triggered_signals += 1;
                blocked_suspended += 1;
            }
            continue;
        };

        // Strictly causal 9:25 auction gap gating (observed at T+1 9:25 BEFORE placing open order)
        if let Some((min_gap, max_gap)) = open_gap_range {
            if pos == 0 || bars.dates[pos - 1] != sig.signal_date {
                continue;
            }
            let prev_c = bars.hfq_close[pos - 1];
            let open_p = bars.hfq_open[pos];
            if prev_c <= 0.0 || open_p <= 0.0 || !prev_c.is_finite() || !open_p.is_finite() {
                continue;
            }
            let gap = open_p / prev_c - 1.0;
            if gap < min_gap || gap > max_gap {
                continue;
            }
        }

        triggered_signals += 1;

        if bars.unbuyable_open[pos] {
            blocked_limit_up += 1;
            continue;
        }

        let entry_price = bars.hfq_open[pos];
        if entry_price <= 0.0 || !entry_price.is_finite() {
            blocked_suspended += 1;
            continue;
        }

        let mut exit_idx = pos + hold_days;
        if exit_idx >= bars.dates.len() {
            blocked_no_exit_horizon += 1;
            continue;
        }

        let mut delay_used = 0usize;
        while exit_idx < bars.dates.len()
            && bars.one_word_ld[exit_idx]
            && delay_used < max_exit_delay_days
        {
            exit_idx += 1;
            delay_used += 1;
        }
        if exit_idx >= bars.dates.len() {
            blocked_no_exit_horizon += 1;
            continue;
        }
        if delay_used > 0 {
            delayed_limit_down_exits += 1;
        }

        let exit_price = bars.hfq_close[exit_idx];
        let net_ret = (exit_price * sell_mult) / (entry_price * buy_mult) - 1.0;

        trades.push(TradeResult {
            signal_date: sig.signal_date,
            cycle_state: sig.cycle_state.clone(),
            loss_regime: sig.loss_regime.clone(),
            net_ret,
        });
    }

    let evaluable = triggered_signals.saturating_sub(blocked_no_exit_horizon);
    let fill_rate_pct = if evaluable > 0 {
        round_n((trades.len() as f64) / (evaluable as f64) * 100.0, 2)
    } else {
        0.0
    };

    let audit = ExecutionAudit {
        total_signals: triggered_signals,
        filled_trades: trades.len(),
        blocked_limit_up_open: blocked_limit_up,
        blocked_suspended,
        blocked_no_exit_horizon,
        delayed_limit_down_exits,
        fill_rate_pct,
    };

    (trades, audit)
}

fn build_breakdowns(
    trades: &[TradeResult],
    oos_split_date: i32,
) -> (
    ReturnSummary,
    ReturnSummary,
    ReturnSummary,
    BTreeMap<String, ReturnSummary>,
    BTreeMap<String, ReturnSummary>,
) {
    let all_rets: Vec<f64> = trades.iter().map(|t| t.net_ret).collect();
    let is_rets: Vec<f64> = trades
        .iter()
        .filter(|t| t.signal_date < oos_split_date)
        .map(|t| t.net_ret)
        .collect();
    let oos_rets: Vec<f64> = trades
        .iter()
        .filter(|t| t.signal_date >= oos_split_date)
        .map(|t| t.net_ret)
        .collect();

    let mut cyc_groups: BTreeMap<String, Vec<f64>> = BTreeMap::new();
    let mut loss_groups: BTreeMap<String, Vec<f64>> = BTreeMap::new();
    for t in trades {
        cyc_groups.entry(t.cycle_state.clone()).or_default().push(t.net_ret);
        loss_groups.entry(t.loss_regime.clone()).or_default().push(t.net_ret);
    }

    (
        summarize_returns(&all_rets),
        summarize_returns(&is_rets),
        summarize_returns(&oos_rets),
        cyc_groups.into_iter().map(|(k, v)| (k, summarize_returns(&v))).collect(),
        loss_groups.into_iter().map(|(k, v)| (k, summarize_returns(&v))).collect(),
    )
}

fn ols_slope_r2(xs: &[f64], ys: &[f64]) -> Option<(f64, f64)> {
    let n = xs.len();
    if n < 3 || n != ys.len() {
        return None;
    }
    let nf = n as f64;
    let mx = xs.iter().sum::<f64>() / nf;
    let my = ys.iter().sum::<f64>() / nf;
    let mut sxx = 0.0;
    let mut syy = 0.0;
    let mut sxy = 0.0;
    for i in 0..n {
        let dx = xs[i] - mx;
        let dy = ys[i] - my;
        sxx += dx * dx;
        syy += dy * dy;
        sxy += dx * dy;
    }
    if sxx <= 1e-12 || syy <= 1e-12 {
        return None;
    }
    let beta = sxy / sxx;
    let r2 = ((sxy * sxy) / (sxx * syy)).clamp(0.0, 1.0);
    Some((beta, r2))
}

/// Guangda Securities RSRS modified slope timing strategy on CSI 300 (000300.SH)
fn run_rsrs_timing_backtest(
    db_path: &Path,
    meta: StrategyMeta,
    start_date: i32,
    eff_end: i32,
    hold_days: usize,
    oos_split_date: i32,
    max_loss_effect: Option<f64>,
    run_sweep: bool,
    t0: Instant,
) -> Result<BacktestResponse, String> {
    let con = open_readonly(db_path)?;
    let costs = BacktestCosts::etf_index();
    let buy_mult = 1.0 + costs.commission_rate + costs.slippage_rate;
    let sell_mult = 1.0 - costs.commission_rate - costs.stamp_duty_rate - costs.slippage_rate;

    // Pull full HS300 history up to eff_end so 600-day Z-Score window is strictly warm before start_date
    let has_cycle = table_exists(&con, "market_cycle_daily");
    let has_df = table_exists(&con, "dragon_feedback_daily");
    let sql = format!(
        "SELECT i.trade_date, i.open, i.high, i.low, i.close, {}, {}, {}
         FROM index_daily i
         {} {}
         WHERE i.ts_code = '000300.SH' AND i.trade_date <= ?
         ORDER BY i.trade_date",
        if has_cycle { "COALESCE(mc.cycle_state, 'UNKNOWN')" } else { "'UNKNOWN'" },
        if has_df { "COALESCE(df.dragon_regime, 'UNKNOWN')" } else { "'UNKNOWN'" },
        if has_df { "COALESCE(df.dragon_bearish_index, 0.0)" } else { "0.0" },
        if has_cycle { "LEFT JOIN market_cycle_daily mc ON mc.trade_date = i.trade_date" } else { "" },
        if has_df { "LEFT JOIN dragon_feedback_daily df ON df.trade_date = i.trade_date" } else { "" },
    );

    let mut stmt = con.prepare(&sql).map_err(|e| format!("RSRS prepare error: {e}"))?;
    let rows: Vec<(i32, f64, f64, f64, f64, String, String, f64)> = stmt
        .query_map([eff_end], |r| {
            Ok((
                r.get(0)?,
                r.get(1)?,
                r.get(2)?,
                r.get(3)?,
                r.get(4)?,
                r.get(5)?,
                r.get(6)?,
                r.get(7)?,
            ))
        })
        .map_err(|e| format!("RSRS query error: {e}"))?
        .collect::<Result<Vec<_>, _>>()
        .map_err(|e| format!("RSRS row error: {e}"))?;

    let n = rows.len();
    let reg_n = 18usize;
    let z_m = 600usize;
    let mut betas: Vec<Option<f64>> = vec![None; n];
    let mut r2s: Vec<Option<f64>> = vec![None; n];
    let mut rsrs_mod: Vec<Option<f64>> = vec![None; n];

    let lows: Vec<f64> = rows.iter().map(|r| r.3).collect();
    let highs: Vec<f64> = rows.iter().map(|r| r.2).collect();

    for i in (reg_n - 1)..n {
        if let Some((b, r2)) = ols_slope_r2(&lows[i + 1 - reg_n..=i], &highs[i + 1 - reg_n..=i]) {
            betas[i] = Some(b);
            r2s[i] = Some(r2);
        }
    }

    for i in 0..n {
        if i + 1 < z_m {
            continue;
        }
        let (Some(b), Some(r2)) = (betas[i], r2s[i]) else { continue };
        let mut vals = Vec::with_capacity(z_m);
        for item in &betas[i + 1 - z_m..=i] {
            if let Some(v) = item {
                vals.push(*v);
            }
        }
        if vals.len() < 200 {
            continue;
        }
        let mean = vals.iter().sum::<f64>() / (vals.len() as f64);
        let var = vals.iter().map(|v| (v - mean).powi(2)).sum::<f64>() / ((vals.len() - 1) as f64);
        let std = var.sqrt();
        if std > 1e-12 {
            rsrs_mod[i] = Some(((b - mean) / std) * r2);
        }
    }

    // Event-driven timing simulation: buy at T+1 open when rsrs_mod > buy_th, sell at T+1 open when rsrs_mod < sell_th
    let sim_threshold = |th: f64| -> (Vec<TradeResult>, f64, f64, f64) {
        let mut trades = Vec::new();
        let mut in_pos = false;
        let mut entry_price = 0.0;
        let mut entry_sig_date = 0;
        let mut entry_cycle = String::new();
        let mut entry_loss = String::new();
        let mut equity = 1.0_f64;
        let mut peak_eq = 1.0_f64;
        let mut max_dd = 0.0_f64;
        let mut first_close = None;
        let mut last_close = None;

        for i in 0..n.saturating_sub(1) {
            let dt = rows[i].0;
            if dt < start_date {
                continue;
            }
            if first_close.is_none() {
                first_close = Some(rows[i].4);
            }
            last_close = Some(rows[i].4);

            let Some(score) = rsrs_mod[i] else { continue };
            let next_open = rows[i + 1].1;
            if !in_pos && score > th {
                if let Some(cap) = max_loss_effect {
                    if rows[i].7 > cap {
                        continue;
                    }
                }
                in_pos = true;
                entry_price = next_open;
                entry_sig_date = dt;
                entry_cycle = rows[i].5.clone();
                entry_loss = rows[i].6.clone();
            } else if in_pos && score < -th {
                let net_ret = (next_open * sell_mult) / (entry_price * buy_mult) - 1.0;
                equity *= 1.0 + net_ret;
                peak_eq = peak_eq.max(equity);
                max_dd = max_dd.min(equity / peak_eq - 1.0);
                trades.push(TradeResult {
                    signal_date: entry_sig_date,
                    cycle_state: entry_cycle.clone(),
                    loss_regime: entry_loss.clone(),
                    net_ret,
                });
                in_pos = false;
            }
        }
        // Mark-to-market close at end if still holding
        if in_pos {
            if let Some(lc) = last_close {
                let net_ret = (lc * sell_mult) / (entry_price * buy_mult) - 1.0;
                equity *= 1.0 + net_ret;
                peak_eq = peak_eq.max(equity);
                max_dd = max_dd.min(equity / peak_eq - 1.0);
                trades.push(TradeResult {
                    signal_date: entry_sig_date,
                    cycle_state: entry_cycle,
                    loss_regime: entry_loss,
                    net_ret,
                });
            }
        }
        let bh = match (first_close, last_close) {
            (Some(a), Some(b)) if a > 0.0 => (b / a - 1.0) * 100.0,
            _ => 0.0,
        };
        (trades, (equity - 1.0) * 100.0, max_dd * 100.0, bh)
    };

    let (trades, cum_ret_pct, max_dd_pct, bh_pct) = sim_threshold(0.70);
    let latest_rsrs = rsrs_mod.last().and_then(|v| *v).unwrap_or(0.0);
    let latest_stance = if latest_rsrs > 0.70 {
        "多头触发(>0.7)"
    } else if latest_rsrs < -0.70 {
        "空仓避险(<-0.7)"
    } else {
        "持有观望区(-0.7~0.7)"
    };
    let extra_note = Some(format!(
        "最新沪深300 RSRS修正分={:.3}（{}）｜ 策略累计净收益 {:+.2}%（最大回撤 {:.2}%）vs 沪深300买入持有 {:+.2}%",
        latest_rsrs, latest_stance, cum_ret_pct, max_dd_pct, bh_pct
    ));

    let (overall, in_sample, out_of_sample, by_market_cycle, by_loss_regime) =
        build_breakdowns(&trades, oos_split_date);

    // For RSRS timing, sweep standard fixed holding days [5, 10, 20, 40, 60] after each >0.7 trigger
    let horizon_sweep = if run_sweep {
        let mut trigger_indices = Vec::new();
        for i in 1..n.saturating_sub(1) {
            if rows[i].0 < start_date {
                continue;
            }
            if let (Some(prev), Some(curr)) = (rsrs_mod[i - 1], rsrs_mod[i]) {
                if prev <= 0.70 && curr > 0.70 {
                    if let Some(cap) = max_loss_effect {
                        if rows[i].7 > cap {
                            continue;
                        }
                    }
                    trigger_indices.push(i);
                }
            }
        }
        [5usize, 10, 20, 40, 60]
            .par_iter()
            .map(|&h| {
                let rets: Vec<f64> = trigger_indices
                    .iter()
                    .filter_map(|&i| {
                        let entry = i + 1;
                        let exit = entry + h;
                        if exit < n && rows[entry].1 > 0.0 {
                            Some((rows[exit].4 * sell_mult) / (rows[entry].1 * buy_mult) - 1.0)
                        } else {
                            None
                        }
                    })
                    .collect();
                let s = summarize_returns(&rets);
                HorizonSweepPoint {
                    hold_days: h,
                    filled_trades: s.trades,
                    win_rate_pct: s.win_rate_pct,
                    mean_net_ret_pct: s.mean_net_ret_pct,
                    median_net_ret_pct: s.median_net_ret_pct,
                    profit_factor: s.profit_factor,
                    sharpe_per_trade: s.sharpe_per_trade,
                }
            })
            .collect()
    } else {
        Vec::new()
    };

    Ok(BacktestResponse {
        ok: true,
        engine: "rust-rayon-duckdb",
        strategy: meta.id.to_string(),
        strategy_name: meta.name.to_string(),
        category: meta.category.to_string(),
        description: meta.description.to_string(),
        extra_note,
        start_date,
        end_date: eff_end,
        hold_days,
        oos_split_date,
        max_loss_effect,
        costs,
        execution_audit: ExecutionAudit {
            total_signals: trades.len(),
            filled_trades: trades.len(),
            blocked_limit_up_open: 0,
            blocked_suspended: 0,
            blocked_no_exit_horizon: 0,
            delayed_limit_down_exits: 0,
            fill_rate_pct: if trades.is_empty() { 0.0 } else { 100.0 },
        },
        overall,
        in_sample,
        out_of_sample,
        by_market_cycle,
        by_loss_regime,
        horizon_sweep,
        elapsed_ms: t0.elapsed().as_millis(),
    })
}

/// Industry board R^2-weighted 20d log-slope momentum rotation on TDX primary industries
fn run_board_rotation_backtest(
    db_path: &Path,
    meta: StrategyMeta,
    start_date: i32,
    eff_end: i32,
    hold_days: usize,
    oos_split_date: i32,
    max_loss_effect: Option<f64>,
    run_sweep: bool,
    t0: Instant,
) -> Result<BacktestResponse, String> {
    let con = open_readonly(db_path)?;
    let costs = BacktestCosts::default(); // Conservative 0.30% basket cost
    let buy_mult = 1.0 + costs.commission_rate + costs.slippage_rate;
    let sell_mult = 1.0 - costs.commission_rate - costs.stamp_duty_rate - costs.slippage_rate;

    // Fetch trading calendar & regimes from 35 trading days before start_date
    let warm_start: i32 = con
        .query_row(
            "SELECT COALESCE(MIN(trade_date), ?) FROM (
                SELECT DISTINCT trade_date FROM board_daily WHERE trade_date < ? ORDER BY trade_date DESC LIMIT 35
            )",
            [start_date, start_date],
            |r| r.get(0),
        )
        .unwrap_or(start_date);

    let has_cycle = table_exists(&con, "market_cycle_daily");
    let has_df = table_exists(&con, "dragon_feedback_daily");

    let mut reg_map: HashMap<i32, (String, String, f64)> = HashMap::new();
    let reg_sql = format!(
        "SELECT mm.trade_date, {}, {}, {}
         FROM market_metrics_daily mm {} {}
         WHERE mm.trade_date BETWEEN ? AND ?",
        if has_cycle { "COALESCE(mc.cycle_state, 'UNKNOWN')" } else { "'UNKNOWN'" },
        if has_df { "COALESCE(df.dragon_regime, 'UNKNOWN')" } else { "'UNKNOWN'" },
        if has_df { "COALESCE(df.dragon_bearish_index, 0.0)" } else { "0.0" },
        if has_cycle { "LEFT JOIN market_cycle_daily mc ON mc.trade_date = mm.trade_date" } else { "" },
        if has_df { "LEFT JOIN dragon_feedback_daily df ON df.trade_date = mm.trade_date" } else { "" },
    );
    let mut rstmt = con.prepare(&reg_sql).map_err(|e| format!("rot regime prepare: {e}"))?;
    for item in rstmt
        .query_map([warm_start, eff_end], |r| {
            Ok((r.get::<_, i32>(0)?, r.get::<_, String>(1)?, r.get::<_, String>(2)?, r.get::<_, f64>(3)?))
        })
        .map_err(|e| format!("rot regime query: {e}"))?
    {
        let (dt, cyc, lr, idx) = item.map_err(|e| format!("rot regime row: {e}"))?;
        reg_map.insert(dt, (cyc, lr, idx));
    }

    // Load TDX primary industry boards OHLC
    let mut bstmt = con
        .prepare(
            "SELECT bd.ts_code, bb.name, bd.trade_date, bd.open, bd.close
             FROM board_daily bd
             JOIN board_basic bb ON bb.board_id = bd.ts_code
             WHERE bb.board_type = 'industry'
               AND bd.trade_date BETWEEN ? AND ?
             ORDER BY bd.ts_code, bd.trade_date",
        )
        .map_err(|e| format!("rot boards prepare: {e}"))?;

    struct BoardSeries {
        name: String,
        dates: Vec<i32>,
        opens: Vec<f64>,
        closes: Vec<f64>,
        scores: Vec<Option<f64>>,
    }

    let mut boards: HashMap<String, BoardSeries> = HashMap::new();
    let mut cal_set: std::collections::BTreeSet<i32> = std::collections::BTreeSet::new();

    for item in bstmt
        .query_map([warm_start, eff_end], |r| {
            Ok((
                r.get::<_, String>(0)?,
                r.get::<_, String>(1)?,
                r.get::<_, i32>(2)?,
                r.get::<_, f64>(3)?,
                r.get::<_, f64>(4)?,
            ))
        })
        .map_err(|e| format!("rot boards query: {e}"))?
    {
        let (bid, name, dt, o, c) = item.map_err(|e| format!("rot boards row: {e}"))?;
        cal_set.insert(dt);
        let e = boards.entry(bid).or_insert_with(|| BoardSeries {
            name,
            dates: Vec::new(),
            opens: Vec::new(),
            closes: Vec::new(),
            scores: Vec::new(),
        });
        e.dates.push(dt);
        e.opens.push(o);
        e.closes.push(c);
    }

    // Compute 20-day R^2-weighted log-price annualized slope in parallel across all industry boards
    let xs: Vec<f64> = (0..20).map(|i| i as f64).collect();
    let board_vec: Vec<(String, BoardSeries)> = boards
        .into_par_iter()
        .map(|(bid, mut bs)| {
            let m = bs.closes.len();
            let mut scores = vec![None; m];
            let mut ys = vec![0.0_f64; 20];
            for i in 19..m {
                let mut ok = true;
                for k in 0..20 {
                    let c = bs.closes[i + 1 - 20 + k];
                    if c <= 0.0 {
                        ok = false;
                        break;
                    }
                    ys[k] = c.ln();
                }
                if !ok {
                    continue;
                }
                if let Some((slope, r2)) = ols_slope_r2(&xs, &ys) {
                    let ann = (slope * 250.0).exp() - 1.0;
                    scores[i] = Some(ann * r2);
                }
            }
            bs.scores = scores;
            (bid, bs)
        })
        .collect();

    let cal_dates: Vec<i32> = cal_set.into_iter().filter(|&d| d >= start_date && d <= eff_end).collect();
    // Build fast per-date lookup of (board_id, board_name, score, pos_in_board)
    let mut by_date: HashMap<i32, Vec<(usize, f64)>> = HashMap::with_capacity(cal_dates.len());
    for (b_idx, (_, bs)) in board_vec.iter().enumerate() {
        for (p, &dt) in bs.dates.iter().enumerate() {
            if dt >= start_date {
                if let Some(sc) = bs.scores[p] {
                    by_date.entry(dt).or_default().push((b_idx, sc));
                }
            }
        }
    }

    let sim_rot = |step_h: usize| -> Vec<TradeResult> {
        let mut trades = Vec::new();
        let mut idx = 0usize;
        while idx + 1 + step_h < cal_dates.len() {
            let sig_dt = cal_dates[idx];
            let entry_dt = cal_dates[idx + 1];
            let (cyc, lreg, lidx) = reg_map
                .get(&sig_dt)
                .cloned()
                .unwrap_or_else(|| ("UNKNOWN".to_string(), "UNKNOWN".to_string(), 0.0));
            if let Some(cap) = max_loss_effect {
                if lidx > cap {
                    idx += step_h;
                    continue;
                }
            }
            if let Some(cands) = by_date.get(&sig_dt) {
                let mut pos_cands: Vec<(usize, f64)> =
                    cands.iter().copied().filter(|&(_, sc)| sc > 0.0).collect();
                pos_cands.sort_by(|a, b| b.1.total_cmp(&a.1));
                for &(b_idx, _) in pos_cands.iter().take(3) {
                    let bs = &board_vec[b_idx].1;
                    if let Ok(ep) = bs.dates.binary_search(&entry_dt) {
                        let ex = ep + step_h;
                        if ex < bs.dates.len() && bs.opens[ep] > 0.0 {
                            let net_ret = (bs.closes[ex] * sell_mult) / (bs.opens[ep] * buy_mult) - 1.0;
                            trades.push(TradeResult {
                                signal_date: sig_dt,
                                cycle_state: cyc.clone(),
                                loss_regime: lreg.clone(),
                                net_ret,
                            });
                        }
                    }
                }
            }
            idx += step_h;
        }
        trades
    };

    let trades = sim_rot(hold_days);
    let (overall, in_sample, out_of_sample, by_market_cycle, by_loss_regime) =
        build_breakdowns(&trades, oos_split_date);

    // Latest Top 3 positive-momentum industries on eff_end
    let latest_top3 = by_date
        .get(&eff_end)
        .map(|cands| {
            let mut v = cands.clone();
            v.sort_by(|a, b| b.1.total_cmp(&a.1));
            v.iter()
                .take(3)
                .map(|&(b_idx, sc)| format!("{}({:.2})", board_vec[b_idx].1.name, sc))
                .collect::<Vec<_>>()
                .join(" / ")
        })
        .unwrap_or_else(|| "无".to_string());
    let extra_note = Some(format!("最新交易日({eff_end}) R²加权动量Top3行业：{latest_top3}"));

    let horizon_sweep = if run_sweep {
        [1usize, 2, 3, 5, 10]
            .par_iter()
            .map(|&h| {
                let tr = sim_rot(h);
                let rets: Vec<f64> = tr.iter().map(|t| t.net_ret).collect();
                let s = summarize_returns(&rets);
                HorizonSweepPoint {
                    hold_days: h,
                    filled_trades: s.trades,
                    win_rate_pct: s.win_rate_pct,
                    mean_net_ret_pct: s.mean_net_ret_pct,
                    median_net_ret_pct: s.median_net_ret_pct,
                    profit_factor: s.profit_factor,
                    sharpe_per_trade: s.sharpe_per_trade,
                }
            })
            .collect()
    } else {
        Vec::new()
    };

    Ok(BacktestResponse {
        ok: true,
        engine: "rust-rayon-duckdb",
        strategy: meta.id.to_string(),
        strategy_name: meta.name.to_string(),
        category: meta.category.to_string(),
        description: meta.description.to_string(),
        extra_note,
        start_date,
        end_date: eff_end,
        hold_days,
        oos_split_date,
        max_loss_effect,
        costs,
        execution_audit: ExecutionAudit {
            total_signals: trades.len(),
            filled_trades: trades.len(),
            blocked_limit_up_open: 0,
            blocked_suspended: 0,
            blocked_no_exit_horizon: 0,
            delayed_limit_down_exits: 0,
            fill_rate_pct: if trades.is_empty() { 0.0 } else { 100.0 },
        },
        overall,
        in_sample,
        out_of_sample,
        by_market_cycle,
        by_loss_regime,
        horizon_sweep,
        elapsed_ms: t0.elapsed().as_millis(),
    })
}

pub fn run_rust_backtest(
    db_path: &Path,
    strategy: &str,
    start_date: i32,
    end_date: Option<i32>,
    hold_days: usize,
    oos_split_date: i32,
    max_loss_effect: Option<f64>,
    run_sweep: bool,
) -> Result<BacktestResponse, String> {
    if hold_days < 1 {
        return Err("hold_days must be >= 1 (A-share T+1 rule forbids same-day sell)".to_string());
    }
    let (meta, kind) = strategy_spec(strategy)
        .ok_or_else(|| format!("Unknown strategy '{strategy}'"))?;

    let t0 = Instant::now();
    let con = open_readonly(db_path)?;
    let eff_end: i32 = match end_date {
        Some(d) => d,
        None => con
            .query_row("SELECT MAX(trade_date) FROM stock_factors_daily", [], |r| r.get::<_, Option<i32>>(0))
            .map_err(|e| format!("Failed to read max trade_date: {e}"))?
            .ok_or_else(|| "stock_factors_daily is empty".to_string())?,
    };
    drop(con);

    match kind {
        StrategyKind::RsrsTiming => {
            return run_rsrs_timing_backtest(
                db_path, meta, start_date, eff_end, hold_days, oos_split_date, max_loss_effect, run_sweep, t0,
            );
        }
        StrategyKind::BoardMomentumRotation => {
            return run_board_rotation_backtest(
                db_path, meta, start_date, eff_end, hold_days, oos_split_date, max_loss_effect, run_sweep, t0,
            );
        }
        StrategyKind::StockSimple(_) | StrategyKind::StockCustomCte(_) | StrategyKind::StockAuctionGap { .. } => {}
    }

    let costs = BacktestCosts::default();
    let con = open_readonly(db_path)?;

    let mut cal_stmt = con
        .prepare("SELECT DISTINCT trade_date FROM daily_bar WHERE trade_date >= ? ORDER BY trade_date")
        .map_err(|e| format!("Calendar prepare error: {e}"))?;
    let cal_dates: Vec<i32> = cal_stmt
        .query_map([start_date], |r| r.get::<_, i32>(0))
        .map_err(|e| format!("Calendar query error: {e}"))?
        .collect::<Result<Vec<_>, _>>()
        .map_err(|e| format!("Calendar read error: {e}"))?;

    let mut next_cal_map: HashMap<i32, i32> = HashMap::with_capacity(cal_dates.len());
    for pair in cal_dates.windows(2) {
        next_cal_map.insert(pair[0], pair[1]);
    }

    let has_cycle = table_exists(&con, "market_cycle_daily");
    let has_df = table_exists(&con, "dragon_feedback_daily");
    let cycle_join = if has_cycle {
        "LEFT JOIN market_cycle_daily mc ON mc.trade_date = sig.trade_date"
    } else {
        "LEFT JOIN (SELECT CAST(NULL AS INTEGER) AS trade_date, CAST('UNKNOWN' AS VARCHAR) AS cycle_state WHERE FALSE) mc ON FALSE"
    };
    let df_join = if has_df {
        "LEFT JOIN dragon_feedback_daily df ON df.trade_date = sig.trade_date"
    } else {
        "LEFT JOIN (SELECT CAST(NULL AS INTEGER) AS trade_date, CAST('UNKNOWN' AS VARCHAR) AS dragon_regime, CAST(0.0 AS DOUBLE) AS dragon_bearish_index WHERE FALSE) df ON FALSE"
    };

    let warm_start: i32 = con
        .query_row(
            "SELECT COALESCE(MIN(trade_date), ?) FROM (
                SELECT DISTINCT trade_date FROM stock_factors_daily WHERE trade_date < ? ORDER BY trade_date DESC LIMIT 15
            )",
            [start_date, start_date],
            |r| r.get(0),
        )
        .unwrap_or(start_date);

    let (sig_sql, uses_warm_params, open_gap_range, extra_note) = match kind {
        StrategyKind::StockSimple(where_sql) => (
            format!(
                "WITH sig AS (
                    SELECT sf.trade_date, sf.ts_code
                    FROM stock_factors_daily sf
                    LEFT JOIN stock_basic sb ON sb.ts_code = sf.ts_code
                    LEFT JOIN stock_status_snapshot ss ON ss.ts_code = sf.ts_code AND ss.snapshot_date = sf.trade_date
                    WHERE sf.trade_date BETWEEN ? AND ? AND ({where_sql})
                )
                SELECT sig.trade_date, sig.ts_code, COALESCE(mc.cycle_state, 'UNKNOWN'),
                       COALESCE(df.dragon_regime, 'UNKNOWN'), COALESCE(df.dragon_bearish_index, 0.0)
                FROM sig {cycle_join} {df_join}
                ORDER BY sig.trade_date, sig.ts_code"
            ),
            false,
            None,
            None,
        ),
        StrategyKind::StockCustomCte(cte_sql) => (
            format!(
                "WITH sig AS ({cte_sql})
                SELECT sig.trade_date, sig.ts_code, COALESCE(mc.cycle_state, 'UNKNOWN'),
                       COALESCE(df.dragon_regime, 'UNKNOWN'), COALESCE(df.dragon_bearish_index, 0.0)
                FROM sig {cycle_join} {df_join}
                ORDER BY sig.trade_date, sig.ts_code"
            ),
            true,
            None,
            None,
        ),
        StrategyKind::StockAuctionGap { sql, min_gap, max_gap, note } => (
            format!(
                "WITH sig AS ({sql})
                SELECT sig.trade_date, sig.ts_code, COALESCE(mc.cycle_state, 'UNKNOWN'),
                       COALESCE(df.dragon_regime, 'UNKNOWN'), COALESCE(df.dragon_bearish_index, 0.0)
                FROM sig {cycle_join} {df_join}
                ORDER BY sig.trade_date, sig.ts_code"
            ),
            false,
            Some((min_gap, max_gap)),
            Some(note.to_string()),
        ),
        _ => unreachable!(),
    };

    let mut sig_stmt = con.prepare(&sig_sql).map_err(|e| format!("Signal prepare error: {e}"))?;
    let mut signals: Vec<SignalRow> = Vec::new();
    let mut raw_total_signals = 0usize;
    let mut sig_sym_set: std::collections::HashSet<String> = std::collections::HashSet::new();

    let extract_row = |r: &duckdb::Row<'_>| {
        Ok((
            r.get::<_, i32>(0)?,
            r.get::<_, String>(1)?,
            r.get::<_, String>(2)?,
            r.get::<_, String>(3)?,
            r.get::<_, f64>(4)?,
        ))
    };

    let raw_sig_rows: Vec<(i32, String, String, String, f64)> = if uses_warm_params {
        sig_stmt
            .query_map([warm_start, eff_end, start_date, eff_end], extract_row)
            .map_err(|e| format!("Signal query error: {e}"))?
            .collect::<Result<Vec<_>, _>>()
            .map_err(|e| format!("Signal row error: {e}"))?
    } else {
        sig_stmt
            .query_map([start_date, eff_end], extract_row)
            .map_err(|e| format!("Signal query error: {e}"))?
            .collect::<Result<Vec<_>, _>>()
            .map_err(|e| format!("Signal row error: {e}"))?
    };

    for (signal_date, ts_code, cycle_state, loss_regime, loss_effect_index) in raw_sig_rows {
        if let Some(cap) = max_loss_effect {
            if loss_effect_index > cap {
                continue;
            }
        }
        raw_total_signals += 1;
        if let Some(&expected_entry_date) = next_cal_map.get(&signal_date) {
            sig_sym_set.insert(ts_code.clone());
            signals.push(SignalRow {
                signal_date,
                expected_entry_date,
                ts_code,
                cycle_state,
                loss_regime,
            });
        }
    }

    if signals.is_empty() {
        return Ok(BacktestResponse {
            ok: true,
            engine: "rust-rayon-duckdb",
            strategy: meta.id.to_string(),
            strategy_name: meta.name.to_string(),
            category: meta.category.to_string(),
            description: meta.description.to_string(),
            extra_note: None,
            start_date,
            end_date: eff_end,
            hold_days,
            oos_split_date,
            max_loss_effect,
            costs,
            execution_audit: ExecutionAudit {
                total_signals: raw_total_signals,
                filled_trades: 0,
                blocked_limit_up_open: 0,
                blocked_suspended: 0,
                blocked_no_exit_horizon: 0,
                delayed_limit_down_exits: 0,
                fill_rate_pct: 0.0,
            },
            overall: summarize_returns(&[]),
            in_sample: summarize_returns(&[]),
            out_of_sample: summarize_returns(&[]),
            by_market_cycle: BTreeMap::new(),
            by_loss_regime: BTreeMap::new(),
            horizon_sweep: Vec::new(),
            elapsed_ms: t0.elapsed().as_millis(),
        });
    }

    // Pull candidate symbols' execution bars using an explicit IN list (avoids re-running complex signal CTE!)
    let mut sym_list: Vec<&str> = sig_sym_set.iter().map(String::as_str).collect();
    sym_list.sort_unstable();
    let in_clause = sym_list
        .iter()
        .map(|s| format!("'{}'", s.replace('\'', "")))
        .collect::<Vec<_>>()
        .join(",");

    let bars_sql = format!(
        "WITH raw_bars AS (
            SELECT d.ts_code, d.board, d.trade_date, d.open, d.high, d.low, d.close,
                   COALESCE(a.hfq_factor, 1.0) AS hfq_factor,
                   d.open * COALESCE(a.hfq_factor, 1.0) AS hfq_open,
                   d.close * COALESCE(a.hfq_factor, 1.0) AS hfq_close,
                   LAG(d.close, 1) OVER (PARTITION BY d.ts_code ORDER BY d.trade_date) AS prev_close,
                   LAG(COALESCE(a.hfq_factor, 1.0), 1) OVER (PARTITION BY d.ts_code ORDER BY d.trade_date) AS prev_hfq
            FROM daily_bar d
            LEFT JOIN adj_factor a ON a.ts_code = d.ts_code AND a.trade_date = d.trade_date
            WHERE d.ts_code IN ({in_clause}) AND d.trade_date >= ?
        )
        SELECT ts_code, trade_date, open, high, low, close, hfq_open, hfq_close,
               CASE WHEN prev_close > 0 AND hfq_factor > 0 AND prev_hfq > 0
                    THEN prev_close * (prev_hfq / hfq_factor) ELSE COALESCE(prev_close, 0.0) END AS xr_prev_close,
               CASE WHEN board = 'CHINEXT' AND trade_date >= 20200824 THEN 20.0 ELSE 10.0 END AS limit_pct
        FROM raw_bars
        ORDER BY ts_code, trade_date"
    );

    let mut sym_bars: HashMap<String, SymbolBars> = HashMap::with_capacity(sym_list.len());
    let mut bar_stmt = con.prepare(&bars_sql).map_err(|e| format!("Bars prepare error: {e}"))?;
    let bar_iter = bar_stmt
        .query_map([start_date], |r| {
            Ok((
                r.get::<_, String>(0)?,
                r.get::<_, i32>(1)?,
                r.get::<_, f64>(2)?,
                r.get::<_, f64>(3)?,
                r.get::<_, f64>(4)?,
                r.get::<_, f64>(5)?,
                r.get::<_, f64>(6)?,
                r.get::<_, f64>(7)?,
                r.get::<_, f64>(8)?,
                r.get::<_, f64>(9)?,
            ))
        })
        .map_err(|e| format!("Bars query error: {e}"))?;

    for row in bar_iter {
        let (ts_code, dt, o, h, l, c, hfq_o, hfq_c, xr_prev, lim_pct) =
            row.map_err(|e| format!("Bar row error: {e}"))?;
        let lu_price = if xr_prev > 0.0 {
            round_n(xr_prev * (1.0 + lim_pct / 100.0), 2)
        } else {
            f64::INFINITY
        };
        let ld_price = if xr_prev > 0.0 {
            round_n(xr_prev * (1.0 - lim_pct / 100.0), 2)
        } else {
            -1.0
        };
        let flat_bar = (o - h).abs() <= 1e-6 && (h - l).abs() <= 1e-6;
        let one_word_lu = flat_bar && c >= lu_price - 0.005;
        let open_at_lu = o >= lu_price - 0.005;
        let unbuyable = one_word_lu || open_at_lu;
        let one_word_ld = flat_bar && c <= ld_price + 0.005;

        let entry = sym_bars.entry(ts_code).or_insert_with(|| SymbolBars {
            dates: Vec::new(),
            hfq_open: Vec::new(),
            hfq_close: Vec::new(),
            unbuyable_open: Vec::new(),
            one_word_ld: Vec::new(),
        });
        entry.dates.push(dt);
        entry.hfq_open.push(hfq_o);
        entry.hfq_close.push(hfq_c);
        entry.unbuyable_open.push(unbuyable);
        entry.one_word_ld.push(one_word_ld);
    }

    let (trades, mut audit) = simulate_signals_ex(&signals, &sym_bars, hold_days, costs, 10, open_gap_range);
    if open_gap_range.is_none() {
        audit.total_signals = raw_total_signals;
    }

    let (overall, in_sample, out_of_sample, by_market_cycle, by_loss_regime) =
        build_breakdowns(&trades, oos_split_date);

    let horizon_sweep = if run_sweep {
        [1usize, 2, 3, 5, 10]
            .par_iter()
            .map(|&h| {
                let (h_trades, _) = simulate_signals_ex(&signals, &sym_bars, h, costs, 10, open_gap_range);
                let h_rets: Vec<f64> = h_trades.iter().map(|t| t.net_ret).collect();
                let s = summarize_returns(&h_rets);
                HorizonSweepPoint {
                    hold_days: h,
                    filled_trades: s.trades,
                    win_rate_pct: s.win_rate_pct,
                    mean_net_ret_pct: s.mean_net_ret_pct,
                    median_net_ret_pct: s.median_net_ret_pct,
                    profit_factor: s.profit_factor,
                    sharpe_per_trade: s.sharpe_per_trade,
                }
            })
            .collect()
    } else {
        Vec::new()
    };

    Ok(BacktestResponse {
        ok: true,
        engine: "rust-rayon-duckdb",
        strategy: meta.id.to_string(),
        strategy_name: meta.name.to_string(),
        category: meta.category.to_string(),
        description: meta.description.to_string(),
        extra_note,
        start_date,
        end_date: eff_end,
        hold_days,
        oos_split_date,
        max_loss_effect,
        costs,
        execution_audit: audit,
        overall,
        in_sample,
        out_of_sample,
        by_market_cycle,
        by_loss_regime,
        horizon_sweep,
        elapsed_ms: t0.elapsed().as_millis(),
    })
}

/// Helper: load stock execution bars ONCE for all stock strategies in compare mode (8x less RAM & 6x faster!)
fn load_symbol_bars(
    con: &duckdb::Connection,
    start_date: i32,
    sym_filter: Option<&[&str]>,
) -> Result<HashMap<String, SymbolBars>, String> {
    let where_sym = match sym_filter {
        Some(list) if !list.is_empty() => {
            let in_clause = list
                .iter()
                .map(|s| format!("'{}'", s.replace('\'', "")))
                .collect::<Vec<_>>()
                .join(",");
            format!("WHERE d.ts_code IN ({in_clause}) AND d.trade_date >= ?")
        }
        _ => "WHERE d.trade_date >= ?".to_string(),
    };

    let bars_sql = format!(
        "WITH raw_bars AS (
            SELECT d.ts_code, d.board, d.trade_date, d.open, d.high, d.low, d.close,
                   COALESCE(a.hfq_factor, 1.0) AS hfq_factor,
                   d.open * COALESCE(a.hfq_factor, 1.0) AS hfq_open,
                   d.close * COALESCE(a.hfq_factor, 1.0) AS hfq_close,
                   LAG(d.close, 1) OVER (PARTITION BY d.ts_code ORDER BY d.trade_date) AS prev_close,
                   LAG(COALESCE(a.hfq_factor, 1.0), 1) OVER (PARTITION BY d.ts_code ORDER BY d.trade_date) AS prev_hfq
            FROM daily_bar d
            LEFT JOIN adj_factor a ON a.ts_code = d.ts_code AND a.trade_date = d.trade_date
            {where_sym}
        )
        SELECT ts_code, trade_date, open, high, low, close, hfq_open, hfq_close,
               CASE WHEN prev_close > 0 AND hfq_factor > 0 AND prev_hfq > 0
                    THEN prev_close * (prev_hfq / hfq_factor) ELSE COALESCE(prev_close, 0.0) END AS xr_prev_close,
               CASE WHEN board = 'CHINEXT' AND trade_date >= 20200824 THEN 20.0 ELSE 10.0 END AS limit_pct
        FROM raw_bars
        ORDER BY ts_code, trade_date"
    );

    let mut sym_bars: HashMap<String, SymbolBars> = HashMap::with_capacity(5000);
    let mut bar_stmt = con.prepare(&bars_sql).map_err(|e| format!("Bars prepare error: {e}"))?;
    let bar_iter = bar_stmt
        .query_map([start_date], |r| {
            Ok((
                r.get::<_, String>(0)?,
                r.get::<_, i32>(1)?,
                r.get::<_, f64>(2)?,
                r.get::<_, f64>(3)?,
                r.get::<_, f64>(4)?,
                r.get::<_, f64>(5)?,
                r.get::<_, f64>(6)?,
                r.get::<_, f64>(7)?,
                r.get::<_, f64>(8)?,
                r.get::<_, f64>(9)?,
            ))
        })
        .map_err(|e| format!("Bars query error: {e}"))?;

    for row in bar_iter {
        let (ts_code, dt, o, h, l, c, hfq_o, hfq_c, xr_prev, lim_pct) =
            row.map_err(|e| format!("Bar row error: {e}"))?;
        let lu_price = if xr_prev > 0.0 {
            round_n(xr_prev * (1.0 + lim_pct / 100.0), 2)
        } else {
            f64::INFINITY
        };
        let ld_price = if xr_prev > 0.0 {
            round_n(xr_prev * (1.0 - lim_pct / 100.0), 2)
        } else {
            -1.0
        };
        let flat_bar = (o - h).abs() <= 1e-6 && (h - l).abs() <= 1e-6;
        let one_word_lu = flat_bar && c >= lu_price - 0.005;
        let open_at_lu = o >= lu_price - 0.005;
        let unbuyable = one_word_lu || open_at_lu;
        let one_word_ld = flat_bar && c <= ld_price + 0.005;

        let entry = sym_bars.entry(ts_code).or_insert_with(|| SymbolBars {
            dates: Vec::new(),
            hfq_open: Vec::new(),
            hfq_close: Vec::new(),
            unbuyable_open: Vec::new(),
            one_word_ld: Vec::new(),
        });
        entry.dates.push(dt);
        entry.hfq_open.push(hfq_o);
        entry.hfq_close.push(hfq_c);
        entry.unbuyable_open.push(unbuyable);
        entry.one_word_ld.push(one_word_ld);
    }
    Ok(sym_bars)
}

/// Helper: extract signals for one stock strategy on an existing read-only connection
fn fetch_stock_signals(
    con: &duckdb::Connection,
    kind: &StrategyKind,
    start_date: i32,
    eff_end: i32,
    warm_start: i32,
    has_cycle: bool,
    has_df: bool,
    next_cal_map: &HashMap<i32, i32>,
    max_loss_effect: Option<f64>,
) -> Result<(Vec<SignalRow>, usize), String> {
    let cycle_join = if has_cycle {
        "LEFT JOIN market_cycle_daily mc ON mc.trade_date = sig.trade_date"
    } else {
        "LEFT JOIN (SELECT CAST(NULL AS INTEGER) AS trade_date, CAST('UNKNOWN' AS VARCHAR) AS cycle_state WHERE FALSE) mc ON FALSE"
    };
    let df_join = if has_df {
        "LEFT JOIN dragon_feedback_daily df ON df.trade_date = sig.trade_date"
    } else {
        "LEFT JOIN (SELECT CAST(NULL AS INTEGER) AS trade_date, CAST('UNKNOWN' AS VARCHAR) AS dragon_regime, CAST(0.0 AS DOUBLE) AS dragon_bearish_index WHERE FALSE) df ON FALSE"
    };

    let (sig_sql, uses_warm_params) = match kind {
        StrategyKind::StockSimple(where_sql) => (
            format!(
                "WITH sig AS (
                    SELECT sf.trade_date, sf.ts_code
                    FROM stock_factors_daily sf
                    LEFT JOIN stock_basic sb ON sb.ts_code = sf.ts_code
                    LEFT JOIN stock_status_snapshot ss ON ss.ts_code = sf.ts_code AND ss.snapshot_date = sf.trade_date
                    WHERE sf.trade_date BETWEEN ? AND ? AND ({where_sql})
                )
                SELECT sig.trade_date, sig.ts_code, COALESCE(mc.cycle_state, 'UNKNOWN'),
                       COALESCE(df.dragon_regime, 'UNKNOWN'), COALESCE(df.dragon_bearish_index, 0.0)
                FROM sig {cycle_join} {df_join}
                ORDER BY sig.trade_date, sig.ts_code"
            ),
            false,
        ),
        StrategyKind::StockCustomCte(cte_sql) => (
            format!(
                "WITH sig AS ({cte_sql})
                SELECT sig.trade_date, sig.ts_code, COALESCE(mc.cycle_state, 'UNKNOWN'),
                       COALESCE(df.dragon_regime, 'UNKNOWN'), COALESCE(df.dragon_bearish_index, 0.0)
                FROM sig {cycle_join} {df_join}
                ORDER BY sig.trade_date, sig.ts_code"
            ),
            true,
        ),
        StrategyKind::StockAuctionGap { sql, .. } => (
            format!(
                "WITH sig AS ({sql})
                SELECT sig.trade_date, sig.ts_code, COALESCE(mc.cycle_state, 'UNKNOWN'),
                       COALESCE(df.dragon_regime, 'UNKNOWN'), COALESCE(df.dragon_bearish_index, 0.0)
                FROM sig {cycle_join} {df_join}
                ORDER BY sig.trade_date, sig.ts_code"
            ),
            false,
        ),
        _ => return Err("Expected stock strategy".to_string()),
    };

    let mut sig_stmt = con.prepare(&sig_sql).map_err(|e| format!("Signal prepare error: {e}"))?;
    let extract_row = |r: &duckdb::Row<'_>| {
        Ok((
            r.get::<_, i32>(0)?,
            r.get::<_, String>(1)?,
            r.get::<_, String>(2)?,
            r.get::<_, String>(3)?,
            r.get::<_, f64>(4)?,
        ))
    };

    let raw_sig_rows: Vec<(i32, String, String, String, f64)> = if uses_warm_params {
        sig_stmt
            .query_map([warm_start, eff_end, start_date, eff_end], extract_row)
            .map_err(|e| format!("Signal query error: {e}"))?
            .collect::<Result<Vec<_>, _>>()
            .map_err(|e| format!("Signal row error: {e}"))?
    } else {
        sig_stmt
            .query_map([start_date, eff_end], extract_row)
            .map_err(|e| format!("Signal query error: {e}"))?
            .collect::<Result<Vec<_>, _>>()
            .map_err(|e| format!("Signal row error: {e}"))?
    };

    let mut signals = Vec::with_capacity(raw_sig_rows.len());
    let mut raw_total = 0usize;
    for (signal_date, ts_code, cycle_state, loss_regime, loss_effect_index) in raw_sig_rows {
        if let Some(cap) = max_loss_effect {
            if loss_effect_index > cap {
                continue;
            }
        }
        raw_total += 1;
        if let Some(&expected_entry_date) = next_cal_map.get(&signal_date) {
            signals.push(SignalRow {
                signal_date,
                expected_entry_date,
                ts_code,
                cycle_state,
                loss_regime,
            });
        }
    }
    Ok((signals, raw_total))
}

/// Run all 10 registered open-source & L3 strategies using a SINGLE shared bars load + Rayon parallel simulation
pub fn run_all_strategies_compare(
    db_path: &Path,
    start_date: i32,
    end_date: Option<i32>,
    hold_days: usize,
    oos_split_date: i32,
    max_loss_effect: Option<f64>,
) -> Result<BacktestCompareResponse, String> {
    if hold_days < 1 {
        return Err("hold_days must be >= 1".to_string());
    }
    let t0 = Instant::now();
    let con = open_readonly(db_path)?;
    let eff_end: i32 = match end_date {
        Some(d) => d,
        None => con
            .query_row("SELECT MAX(trade_date) FROM stock_factors_daily", [], |r| r.get::<_, Option<i32>>(0))
            .map_err(|e| format!("Failed to read max trade_date: {e}"))?
            .ok_or_else(|| "stock_factors_daily is empty".to_string())?,
    };

    let mut cal_stmt = con
        .prepare("SELECT DISTINCT trade_date FROM daily_bar WHERE trade_date >= ? ORDER BY trade_date")
        .map_err(|e| format!("Calendar prepare error: {e}"))?;
    let cal_dates: Vec<i32> = cal_stmt
        .query_map([start_date], |r| r.get::<_, i32>(0))
        .map_err(|e| format!("Calendar query error: {e}"))?
        .collect::<Result<Vec<_>, _>>()
        .map_err(|e| format!("Calendar read error: {e}"))?;
    let mut next_cal_map: HashMap<i32, i32> = HashMap::with_capacity(cal_dates.len());
    for pair in cal_dates.windows(2) {
        next_cal_map.insert(pair[0], pair[1]);
    }

    let warm_start: i32 = con
        .query_row(
            "SELECT COALESCE(MIN(trade_date), ?) FROM (
                SELECT DISTINCT trade_date FROM stock_factors_daily WHERE trade_date < ? ORDER BY trade_date DESC LIMIT 15
            )",
            [start_date, start_date],
            |r| r.get(0),
        )
        .unwrap_or(start_date);

    let has_cycle = table_exists(&con, "market_cycle_daily");
    let has_df = table_exists(&con, "dragon_feedback_daily");

    // 1. Load all stock execution bars ONCE (shared immutably across all 8 stock strategies!)
    let sym_bars = load_symbol_bars(&con, start_date, None)?;

    // 2. Fetch signal lists for all stock strategies on the single connection
    let mut stock_jobs: Vec<(StrategyMeta, Vec<SignalRow>, usize, Option<(f64, f64)>, Option<&'static str>, u128)> = Vec::new();
    for id in all_strategy_ids() {
        let Some((meta, kind)) = strategy_spec(id) else { continue };
        match &kind {
            StrategyKind::StockSimple(_) | StrategyKind::StockCustomCte(_) | StrategyKind::StockAuctionGap { .. } => {
                let (gap_rng, note) = match kind {
                    StrategyKind::StockAuctionGap { min_gap, max_gap, note, .. } => (Some((min_gap, max_gap)), Some(note)),
                    _ => (None, None),
                };
                let ts = Instant::now();
                let (sigs, raw_total) = fetch_stock_signals(
                    &con,
                    &kind,
                    start_date,
                    eff_end,
                    warm_start,
                    has_cycle,
                    has_df,
                    &next_cal_map,
                    max_loss_effect,
                )?;
                stock_jobs.push((meta, sigs, raw_total, gap_rng, note, ts.elapsed().as_millis()));
            }
            _ => {}
        }
    }
    drop(con);

    // 3. Simulate all stock strategies in parallel with Rayon over the shared &sym_bars
    let costs = BacktestCosts::default();
    let mut strategies: Vec<ArenaStrategyRow> = stock_jobs
        .par_iter()
        .map(|(meta, sigs, raw_total, gap_rng, note, sig_ms)| {
            let t_sim = Instant::now();
            let (trades, mut audit) = simulate_signals_ex(sigs, &sym_bars, hold_days, costs, 10, *gap_rng);
            if gap_rng.is_none() {
                audit.total_signals = *raw_total;
            }
            let (overall, in_sample, out_of_sample, _, _) = build_breakdowns(&trades, oos_split_date);
            ArenaStrategyRow {
                strategy: meta.id.to_string(),
                strategy_name: meta.name.to_string(),
                category: meta.category.to_string(),
                description: meta.description.to_string(),
                extra_note: note.map(|s| s.to_string()),
                round_trip_cost_pct: costs.round_trip_cost_pct,
                total_signals: audit.total_signals,
                filled_trades: audit.filled_trades,
                fill_rate_pct: audit.fill_rate_pct,
                blocked_limit_up_open: audit.blocked_limit_up_open,
                overall,
                in_sample,
                out_of_sample,
                elapsed_ms: sig_ms + t_sim.elapsed().as_millis(),
            }
        })
        .collect();

    // 4. Append the 2 index/board strategies (fast <150ms each)
    for id in ["rsrs_timing", "board_momentum_rotation"] {
        let res = run_rust_backtest(
            db_path,
            id,
            start_date,
            Some(eff_end),
            hold_days,
            oos_split_date,
            max_loss_effect,
            false,
        )?;
        strategies.push(ArenaStrategyRow {
            strategy: res.strategy,
            strategy_name: res.strategy_name,
            category: res.category,
            description: res.description,
            extra_note: res.extra_note,
            round_trip_cost_pct: res.costs.round_trip_cost_pct,
            total_signals: res.execution_audit.total_signals,
            filled_trades: res.execution_audit.filled_trades,
            fill_rate_pct: res.execution_audit.fill_rate_pct,
            blocked_limit_up_open: res.execution_audit.blocked_limit_up_open,
            overall: res.overall,
            in_sample: res.in_sample,
            out_of_sample: res.out_of_sample,
            elapsed_ms: res.elapsed_ms,
        });
    }

    strategies.sort_by(|a, b| {
        b.out_of_sample
            .mean_net_ret_pct
            .unwrap_or(-999.0)
            .total_cmp(&a.out_of_sample.mean_net_ret_pct.unwrap_or(-999.0))
            .then_with(|| {
                b.overall
                    .profit_factor
                    .unwrap_or(-1.0)
                    .total_cmp(&a.overall.profit_factor.unwrap_or(-1.0))
            })
    });

    Ok(BacktestCompareResponse {
        ok: true,
        engine: "rust-rayon-duckdb",
        start_date,
        end_date: eff_end,
        hold_days,
        oos_split_date,
        max_loss_effect,
        strategies,
        total_elapsed_ms: t0.elapsed().as_millis(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn enforces_t_plus_1_limit_locks_and_costs() {
        let mut sym_bars = HashMap::new();
        sym_bars.insert(
            "000001.SZ".to_string(),
            SymbolBars {
                dates: vec![20260101, 20260102, 20260103],
                hfq_open: vec![9.5, 10.0, 10.5],
                hfq_close: vec![10.0, 10.4, 11.0],
                unbuyable_open: vec![false, false, false],
                one_word_ld: vec![false, false, false],
            },
        );
        sym_bars.insert(
            "000002.SZ".to_string(),
            SymbolBars {
                dates: vec![20260101, 20260102, 20260103],
                hfq_open: vec![9.5, 11.0, 12.1],
                hfq_close: vec![10.0, 11.0, 12.1],
                unbuyable_open: vec![false, true, true],
                one_word_ld: vec![false, false, false],
            },
        );
        sym_bars.insert(
            "000003.SZ".to_string(),
            SymbolBars {
                dates: vec![20260101, 20260102, 20260103, 20260104],
                hfq_open: vec![9.5, 10.0, 9.0, 8.2],
                hfq_close: vec![10.0, 9.9, 9.0, 8.0],
                unbuyable_open: vec![false, false, false, false],
                one_word_ld: vec![false, false, true, false],
            },
        );

        let signals = vec![
            SignalRow {
                signal_date: 20260101,
                expected_entry_date: 20260102,
                ts_code: "000001.SZ".to_string(),
                cycle_state: "FERMENTATION".to_string(),
                loss_regime: "BULL_DRAGON".to_string(),
            },
            SignalRow {
                signal_date: 20260101,
                expected_entry_date: 20260102,
                ts_code: "000002.SZ".to_string(),
                cycle_state: "FERMENTATION".to_string(),
                loss_regime: "BULL_DRAGON".to_string(),
            },
            SignalRow {
                signal_date: 20260101,
                expected_entry_date: 20260102,
                ts_code: "000003.SZ".to_string(),
                cycle_state: "BEAR_PRESSURE".to_string(),
                loss_regime: "SEVERE_A_KILL".to_string(),
            },
            SignalRow {
                signal_date: 20260101,
                expected_entry_date: 20260102,
                ts_code: "000004.SZ".to_string(),
                cycle_state: "FERMENTATION".to_string(),
                loss_regime: "BULL_DRAGON".to_string(),
            },
        ];

        let costs = BacktestCosts::default();
        let (trades, audit) = simulate_signals(&signals, &sym_bars, 1, costs, 10);
        assert_eq!(audit.filled_trades, 2);
        assert_eq!(audit.blocked_limit_up_open, 1);
        assert_eq!(audit.blocked_suspended, 1);
        assert_eq!(audit.delayed_limit_down_exits, 1);
        assert!((trades[0].net_ret - 0.096704).abs() < 1e-4);
        assert!((trades[1].net_ret - (-0.202397)).abs() < 1e-4);
    }

    #[test]
    fn ols_slope_and_r2_are_exact_on_linear_series() {
        let xs = vec![1.0, 2.0, 3.0, 4.0, 5.0];
        let ys = vec![3.0, 5.0, 7.0, 9.0, 11.0];
        let (slope, r2) = ols_slope_r2(&xs, &ys).expect("valid ols");
        assert!((slope - 2.0).abs() < 1e-9);
        assert!((r2 - 1.0).abs() < 1e-9);
    }

    #[test]
    fn all_fifteen_strategies_are_registered() {
        assert_eq!(list_strategies().len(), 15);
    }

    #[test]
    fn auction_gap_filter_only_triggers_matching_925_open_gaps() {
        let mut sym_bars = HashMap::new();
        // Gap = (9.70 / 10.0 - 1) = -3.0% -> inside [-6%, -1.5%], should trigger!
        sym_bars.insert(
            "300001.SZ".to_string(),
            SymbolBars {
                dates: vec![20260101, 20260102, 20260103],
                hfq_open: vec![10.5, 9.7, 10.2],
                hfq_close: vec![10.0, 10.1, 10.67],
                unbuyable_open: vec![false, false, false],
                one_word_ld: vec![false, false, false],
            },
        );
        // Gap = (10.30 / 10.0 - 1) = +3.0% -> outside [-6%, -1.5%], should NOT trigger!
        sym_bars.insert(
            "300002.SZ".to_string(),
            SymbolBars {
                dates: vec![20260101, 20260102, 20260103],
                hfq_open: vec![10.5, 10.3, 10.5],
                hfq_close: vec![10.0, 10.4, 10.6],
                unbuyable_open: vec![false, false, false],
                one_word_ld: vec![false, false, false],
            },
        );
        let signals = vec![
            SignalRow {
                signal_date: 20260101,
                expected_entry_date: 20260102,
                ts_code: "300001.SZ".to_string(),
                cycle_state: "FERMENTATION".to_string(),
                loss_regime: "MILD".to_string(),
            },
            SignalRow {
                signal_date: 20260101,
                expected_entry_date: 20260102,
                ts_code: "300002.SZ".to_string(),
                cycle_state: "FERMENTATION".to_string(),
                loss_regime: "MILD".to_string(),
            },
        ];
        let (trades, audit) = simulate_signals_ex(
            &signals,
            &sym_bars,
            1,
            BacktestCosts::default(),
            10,
            Some((-0.06, -0.015)),
        );
        assert_eq!(audit.total_signals, 1);
        assert_eq!(audit.filled_trades, 1);
        assert_eq!(trades.len(), 1);
        assert!(trades[0].net_ret > 0.09);
    }
}
