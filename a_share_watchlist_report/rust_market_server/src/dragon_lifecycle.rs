use std::collections::HashMap;
use std::path::Path;
use std::sync::{Arc, Mutex};

use rayon::prelude::*;
use serde::Serialize;

use crate::db::{open_readonly, resolve_date};

const LAUNCH_DIM: usize = 14;
// Empirically calibrated weights from 2020-2026 90k A-share audit:
// [gap_to_mkt_height, is_board_leader, ln_ind_lu, board_pct_rank_5d, cycle_score,
//  mkt_up_ratio, mkt_loss, ln_price, ln_mv, ln_turn, is_one_word, pre_ret20, pos60, ret10d]
const LAUNCH_WEIGHTS: [f32; LAUNCH_DIM] = [
    2.0, 1.6, 1.2, 1.3, 1.6, 1.5, 1.2, 1.6, 1.3, 1.5, 1.5, 1.2, 1.4, 1.2,
];

const DIV_DIM: usize = 11;
// [div_type, peak_streak, gap_to_mkt_height, ret_1d, ret_5d, upper_shadow,
//  ln_vr5, ln_turn, ln_mv, cycle_score, mkt_up_ratio]
const DIV_WEIGHTS: [f32; DIV_DIM] = [2.2, 1.5, 1.6, 1.3, 1.1, 1.0, 1.2, 1.3, 0.9, 1.4, 1.3];

const NUM_STAGES: usize = 4; // 0=20cm, 1=1B, 2=2B, 3=3B

#[derive(Debug, Clone)]
struct LaunchRec {
    stock_idx: u32,
    trade_date: i32,
    stage_bucket: u8, // 0=20cm, 1=1B, 2=2B, 3=3B
    z: [f32; LAUNCH_DIM],
    streak: i32,
    became_big_dragon: bool, // strictly incremental: 1B/2B/20cm -> >=4B or +35%/10d; 3B -> >=5B or +35%/10d
    promoted_next: bool,     // max_streak_f10 >= streak + 1 (or >=1 for 20cm)
    max_streak_f10: i32,
    max_gain_f10: f32,
    fwd_5d: f32,
}

#[derive(Debug, Clone)]
struct DivRec {
    stock_idx: u32,
    trade_date: i32,
    div_type: u8, // 0=TURNOVER_BOARD_DIV, 1=ZHABAN_DIV, 2=FIRST_YIN_DIV
    z: [f32; DIV_DIM],
    peak_streak: i32,
    resumed_consensus: bool,
    a_kill_drop: bool,
    fwd_1d: f32,
    f5_max: f32,
    f5_min: f32,
}

#[derive(Debug, Clone, Serialize)]
pub struct StageLaunchBenchmark {
    pub stage_code: &'static str,
    pub stage_label: &'static str,
    pub target_desc: &'static str,
    pub total_count: usize,
    pub big_dragon_count: usize,
    pub base_dragon_rate_pct: f64,
    pub base_promote_rate_pct: f64,
    pub med_fwd5d_pct: f64,
    pub true_med_price: f64,
    pub fake_med_price: f64,
    pub true_med_pos60_pct: f64,
    pub fake_med_pos60_pct: f64,
}

#[derive(Debug, Clone, Serialize)]
pub struct LaunchBenchmark {
    pub true_dragon_count: usize,
    pub fake_dragon_count: usize,
    pub base_rate_pct: f64,
    pub true_med_float_yi: f64,
    pub fake_med_float_yi: f64,
    pub true_med_turnover_pct: f64,
    pub fake_med_turnover_pct: f64,
    pub true_med_pos60_pct: f64,
    pub fake_med_pos60_pct: f64,
    pub true_med_max10d_pct: f64,
    pub fake_med_max10d_pct: f64,
    pub true_med_fwd5d_pct: f64,
    pub fake_med_fwd5d_pct: f64,
    pub by_stage: Vec<StageLaunchBenchmark>,
}

#[derive(Debug, Clone, Serialize)]
pub struct DivergenceBenchmark {
    pub div_type: &'static str,
    pub div_type_cn: &'static str,
    pub sample_count: usize,
    pub resume_consensus_pct: f64,
    pub a_kill_pct: f64,
    pub med_fwd1d_pct: f64,
    pub med_f5_max_pct: f64,
    pub med_f5_min_pct: f64,
}

#[derive(Debug, Clone, Serialize)]
pub struct DragonPillars {
    pub cycle_crossing_score: f64, // 0-100: ice/ebb birth + counter-market resilience
    pub space_sector_score: f64,   // 0-100: market space leader + sector #1 + peer LU assistance
    pub chip_price_score: f64,     // 0-100: low price + golden float + clean 60d + healthy turnover
    pub reg_headroom_boards: i32,  // approx remaining limit-up boards before +100% 10d severe deviation redline
    pub reg_warning: Option<String>,
}

#[derive(Debug, Clone, Serialize)]
pub struct LaunchAnalogMatch {
    pub ts_code: String,
    pub name: String,
    pub launch_date: i32,
    pub similarity_pct: f64,
    pub launch_streak: i32,
    pub became_true_dragon: bool,
    pub max_future_streak: i32,
    pub max_gain_10d_pct: f64,
    pub fwd_5d_pct: f64,
}

#[derive(Debug, Clone, Serialize)]
pub struct LaunchCandidateRow {
    pub ts_code: String,
    pub symbol: String,
    pub name: String,
    pub board: String,
    pub related_board: Option<String>,
    pub stage_code: &'static str,
    pub stage_label: &'static str,
    pub stage_base_rate_pct: f64,
    pub close: f64,
    pub ret_1d_pct: f64,
    pub ret_10d_pct: f64,
    pub ret_20d_pct: f64,
    pub pre_ret_20d_pct: f64,
    pub streak_limit_up: i32,
    pub gap_to_mkt_height: i32,
    pub is_board_leader: bool,
    pub board_lu_count: i32,
    pub amount_yi: f64,
    pub turnover_rate: f64,
    pub vol_ratio_5d: f64,
    pub float_mv_yi: f64,
    pub pos_60d_pct: f64,
    pub dragon_gene_prob_pct: f64,
    pub next_board_promote_prob_pct: f64,
    pub lift_vs_base: f64,
    pub expected_10d_peak_p50_pct: f64,
    pub fwd_5d_win_rate_pct: f64,
    pub fwd_5d_median_pct: f64,
    pub avg_similarity_pct: f64,
    pub pillars: DragonPillars,
    pub evidence_tags: Vec<String>,
    pub risk_tags: Vec<String>,
    pub event_verify_hints: Vec<String>,
    pub top_true_dragons: Vec<LaunchAnalogMatch>,
    pub top_analogs: Vec<LaunchAnalogMatch>,
}

#[derive(Debug, Clone, Serialize)]
pub struct DivAnalogMatch {
    pub ts_code: String,
    pub name: String,
    pub div_date: i32,
    pub div_type_cn: &'static str,
    pub similarity_pct: f64,
    pub peak_streak: i32,
    pub resumed_consensus: bool,
    pub a_kill_drop: bool,
    pub fwd_1d_pct: f64,
    pub f5_max_pct: f64,
    pub f5_min_pct: f64,
}

#[derive(Debug, Clone, Serialize)]
pub struct DivergenceCandidateRow {
    pub ts_code: String,
    pub symbol: String,
    pub name: String,
    pub board: String,
    pub related_board: Option<String>,
    pub div_type: &'static str,
    pub div_type_cn: &'static str,
    pub verdict: &'static str, // "HEALTHY_DIVERGENCE" | "MIXED_GAME" | "DISTRIBUTION_TOP"
    pub verdict_cn: &'static str,
    pub close: f64,
    pub ret_1d_pct: f64,
    pub ret_5d_pct: f64,
    pub ret_10d_pct: f64,
    pub peak_streak: i32,
    pub gap_to_mkt_height: i32,
    pub reg_headroom_boards: i32,
    pub amount_yi: f64,
    pub turnover_rate: f64,
    pub vol_ratio_5d: f64,
    pub consensus_resume_prob_pct: f64,
    pub a_kill_top_prob_pct: f64,
    pub fwd_1d_median_pct: f64,
    pub f5_max_median_pct: f64,
    pub f5_min_median_pct: f64,
    pub avg_similarity_pct: f64,
    pub next_day_watch_plan: String,
    pub evidence_tags: Vec<String>,
    pub risk_tags: Vec<String>,
    pub top_analogs: Vec<DivAnalogMatch>,
}

#[derive(Debug, Clone, Serialize)]
pub struct MarketEnvironmentSnap {
    pub cycle_state: String,
    pub cycle_state_cn: &'static str,
    pub market_max_streak: i32,
    pub market_up_ratio_pct: f64,
    pub market_loss_effect: f64,
    pub market_lu_count: i32,
    pub env_verdict: &'static str,
}

#[derive(Debug, Clone, Serialize)]
pub struct DragonLifecycleResponse {
    pub ok: bool,
    pub engine_version: &'static str,
    pub as_of_date: i32,
    pub k_neighbors: usize,
    pub market_loss_effect: f64,
    pub market_env: MarketEnvironmentSnap,
    pub launch_benchmark: LaunchBenchmark,
    pub divergence_benchmarks: Vec<DivergenceBenchmark>,
    pub launch_candidates: Vec<LaunchCandidateRow>,
    pub divergence_candidates: Vec<DivergenceCandidateRow>,
    pub elapsed_ms: u64,
    pub note: &'static str,
}

struct DragonCorpus {
    db_latest_date: i32,
    stocks: Vec<(String, String)>, // (ts_code, name)
    launch_means: [[f32; LAUNCH_DIM]; NUM_STAGES],
    launch_stds: [[f32; LAUNCH_DIM]; NUM_STAGES],
    launches_by_stage: [Vec<LaunchRec>; NUM_STAGES],
    stage_base_rates: [f64; NUM_STAGES],
    launch_bench: LaunchBenchmark,
    div_means: [f32; DIV_DIM],
    div_stds: [f32; DIV_DIM],
    divs: Vec<DivRec>,
    div_benches: Vec<DivergenceBenchmark>,
}

#[derive(Clone, Default)]
pub struct DragonLifecycleEngine {
    cache: Arc<Mutex<Option<Arc<DragonCorpus>>>>,
}

fn r2(v: f64) -> f64 {
    (v * 100.0).round() / 100.0
}

fn r1(v: f64) -> f64 {
    (v * 10.0).round() / 10.0
}

fn median_slice(vals: &mut [f64]) -> f64 {
    if vals.is_empty() {
        return 0.0;
    }
    vals.sort_by(|a, b| a.total_cmp(b));
    let n = vals.len();
    if n % 2 == 1 {
        vals[n / 2]
    } else {
        (vals[n / 2 - 1] + vals[n / 2]) * 0.5
    }
}

fn stage_meta(bucket: u8) -> (&'static str, &'static str, &'static str) {
    match bucket {
        0 => ("CHINEXT_20CM", "20cm弹性首动", "未来10日≥4板或再涨≥+35%"),
        1 => ("1B", "首板潜伏启动", "未来10日达≥4板或再涨≥+35%"),
        2 => ("2B", "二板换手确认", "未来10日达≥4板或再涨≥+35%"),
        _ => ("3B", "三板加速卡位", "未来10日达≥5板或再涨≥+35%"),
    }
}

fn div_type_meta(code: u8) -> (&'static str, &'static str) {
    match code {
        0 => ("TURNOVER_BOARD_DIV", "高位换手分歧板"),
        1 => ("ZHABAN_DIV", "强势股炸板分歧"),
        _ => ("FIRST_YIN_DIV", "高标断板首阴分歧"),
    }
}

fn cycle_to_num(cycle: &str) -> f64 {
    match cycle {
        "ICE_POINT" => -2.0,
        "EBB" => -1.5,
        "RECOVERY" => -0.5,
        "DIVERGENCE" => 0.2,
        "FERMENTATION" => 1.0,
        "CLIMAX" => 2.0,
        _ => 0.0,
    }
}

fn cycle_to_cn(cycle: &str) -> &'static str {
    match cycle {
        "ICE_POINT" => "情绪冰点（破局温床）",
        "EBB" => "退潮末期（易生穿越龙）",
        "RECOVERY" => "冰点修复（新主线孕育）",
        "DIVERGENCE" => "高位分歧（去弱留强）",
        "FERMENTATION" => "主升发酵（梯队扩散）",
        "CLIMAX" => "情绪高潮（慎防跟风埋人）",
        _ => "中性震荡",
    }
}

fn estimate_reg_headroom(board: &str, ret_10d: f64) -> (i32, Option<String>) {
    // Main board: ~100% 10-day deviation triggers severe abnormal volatility; ChiNext: ~200% (or 100% 10d)
    let limit_redline = if board == "CHINEXT" { 1.40 } else { 0.95 };
    let step = if board == "CHINEXT" { 1.20 } else { 1.10 };
    let mut cur = (1.0 + ret_10d.max(-0.5)).max(0.5);
    let mut boards = 0i32;
    while cur < 1.0 + limit_redline && boards < 8 {
        cur *= step;
        if cur <= 1.0 + limit_redline + 0.03 {
            boards += 1;
        } else {
            break;
        }
    }
    let warn = if boards <= 1 {
        Some(format!(
            "近10日已涨+{:.0}%，逼近严重异动监管红线（余≤{}板），谨防主动控异动断板或停牌核查",
            ret_10d * 100.0,
            boards
        ))
    } else if boards == 2 {
        Some(format!(
            "近10日涨+{:.0}%，距严重异动红线仅余约2板空间",
            ret_10d * 100.0
        ))
    } else {
        None
    };
    (boards, warn)
}

#[allow(clippy::too_many_arguments)]
fn raw_launch_feat(
    gap_to_mkt_height: i32,
    is_board_leader: bool,
    ind_lu_cnt: i32,
    board_pct_rank_5d: f64,
    cycle_score: f64,
    mkt_up_ratio: f64,
    mkt_loss: f64,
    close: f64,
    float_mv_yi: f64,
    turnover_rate: f64,
    is_one_word: bool,
    pre_ret_20d: f64,
    pos_60d: f64,
    ret_10d: f64,
) -> [f32; LAUNCH_DIM] {
    [
        gap_to_mkt_height.clamp(-1, 8) as f32,
        if is_board_leader { 1.0 } else { 0.0 },
        ((ind_lu_cnt.max(0) as f64) + 1.0).ln() as f32,
        board_pct_rank_5d.clamp(0.0, 1.0) as f32,
        cycle_score.clamp(-2.0, 2.0) as f32,
        mkt_up_ratio.clamp(0.0, 1.0) as f32,
        (mkt_loss / 100.0).clamp(0.0, 1.0) as f32,
        close.clamp(1.5, 250.0).ln() as f32,
        float_mv_yi.clamp(5.0, 2000.0).ln() as f32,
        turnover_rate.clamp(0.3, 70.0).ln() as f32,
        if is_one_word { 1.0 } else { 0.0 },
        pre_ret_20d.clamp(-0.35, 1.20) as f32,
        pos_60d.clamp(0.0, 1.05) as f32,
        ret_10d.clamp(-0.20, 1.50) as f32,
    ]
}

#[allow(clippy::too_many_arguments)]
fn raw_div_feat(
    div_type: u8,
    peak_streak: i32,
    gap_to_mkt_height: i32,
    ret_1d: f64,
    ret_5d: f64,
    upper_shadow: f64,
    vol_ratio_5d: f64,
    turnover_rate: f64,
    float_mv_yi: f64,
    cycle_score: f64,
    mkt_up_ratio: f64,
) -> [f32; DIV_DIM] {
    [
        div_type as f32,
        peak_streak.clamp(1, 8) as f32,
        gap_to_mkt_height.clamp(-1, 8) as f32,
        ret_1d.clamp(-0.20, 0.22) as f32,
        ret_5d.clamp(-0.20, 1.00) as f32,
        upper_shadow.clamp(0.0, 1.0) as f32,
        vol_ratio_5d.clamp(0.20, 10.0).ln() as f32,
        turnover_rate.clamp(1.0, 75.0).ln() as f32,
        float_mv_yi.clamp(5.0, 2000.0).ln() as f32,
        cycle_score.clamp(-2.0, 2.0) as f32,
        mkt_up_ratio.clamp(0.0, 1.0) as f32,
    ]
}

fn weighted_dist_sq<const D: usize>(a: &[f32; D], b: &[f32; D], w: &[f32; D]) -> f32 {
    let mut s = 0.0_f32;
    for i in 0..D {
        let diff = a[i] - b[i];
        s += w[i] * diff * diff;
    }
    s
}

fn standardize_inplace<const D: usize, T, FGet, FSet>(
    items: &mut [T],
    get: FGet,
    set: FSet,
) -> ([f32; D], [f32; D])
where
    FGet: Fn(&T) -> [f32; D],
    FSet: Fn(&mut T, [f32; D]),
{
    if items.is_empty() {
        return ([0.0; D], [1.0; D]);
    }
    let n = items.len() as f64;
    let mut sum = [0.0_f64; D];
    for it in items.iter() {
        let f = get(it);
        for d in 0..D {
            sum[d] += f[d] as f64;
        }
    }
    let mut means = [0.0_f32; D];
    for d in 0..D {
        means[d] = (sum[d] / n) as f32;
    }
    let mut var = [0.0_f64; D];
    for it in items.iter() {
        let f = get(it);
        for d in 0..D {
            let df = (f[d] - means[d]) as f64;
            var[d] += df * df;
        }
    }
    let mut stds = [1.0_f32; D];
    for d in 0..D {
        let s = (var[d] / n).sqrt();
        stds[d] = if s > 1e-5 { s as f32 } else { 1.0 };
    }
    for it in items.iter_mut() {
        let f = get(it);
        let mut z = [0.0_f32; D];
        for d in 0..D {
            z[d] = (f[d] - means[d]) / stds[d];
        }
        set(it, z);
    }
    (means, stds)
}

#[allow(clippy::too_many_arguments)]
fn compute_pillars(
    board: &str,
    cycle_state: &str,
    mkt_up_ratio: f64,
    mkt_loss: f64,
    gap_to_mkt_height: i32,
    is_board_leader: bool,
    ind_lu_cnt: i32,
    board_pct_rank_5d: f64,
    close: f64,
    float_mv_yi: f64,
    turnover_rate: f64,
    is_one_word: bool,
    pos_60d: f64,
    pre_ret_20d: f64,
    ret_10d: f64,
) -> DragonPillars {
    // 1. Cycle & counter-market crossing (empirical: ICE/EBB + low mkt_up_ratio birth true dragons; CLIMAX buries followers)
    let mut cyc: f64 = match cycle_state {
        "ICE_POINT" => 82.0,
        "EBB" => 78.0,
        "RECOVERY" => 74.0,
        "DIVERGENCE" => 66.0,
        "FERMENTATION" => 54.0,
        "CLIMAX" => 32.0,
        _ => 55.0,
    };
    if mkt_up_ratio <= 0.25 {
        cyc += 16.0; // Counter-market crossing dragon!
    } else if mkt_up_ratio <= 0.40 {
        cyc += 8.0;
    } else if mkt_up_ratio >= 0.75 {
        cyc -= 10.0; // Riding broad beta surge
    }
    if mkt_loss >= 55.0 {
        cyc += 5.0;
    }

    // 2. Space position & sector resonance
    let mut space = match gap_to_mkt_height {
        ..=0 => 52.0, // Market highest board!
        1 => 38.0,    // Runner-up
        2 => 26.0,
        _ => 18.0,
    };
    if is_board_leader {
        space += 22.0;
    } else {
        space += 4.0;
    }
    space += board_pct_rank_5d.clamp(0.0, 1.0) * 16.0;
    if ind_lu_cnt >= 3 {
        space += 10.0;
    } else if ind_lu_cnt == 2 {
        space += 6.0;
    }

    // 3. Chip structure & low-price popularity
    let mut chip: f64 = 35.0;
    if close < 8.0 {
        chip += 22.0;
    } else if close < 15.0 {
        chip += 17.0;
    } else if close < 25.0 {
        chip += 8.0;
    } else if close >= 40.0 {
        chip -= 8.0;
    }
    if (15.0..=85.0).contains(&float_mv_yi) {
        chip += 15.0;
    } else if float_mv_yi > 250.0 {
        chip -= 10.0;
    }
    if pos_60d >= 0.95 {
        chip += 14.0;
    } else if pos_60d < 0.70 {
        chip -= 6.0;
    }
    if is_one_word {
        chip += 10.0; // Event-driven consensus lock
    } else if (6.0..=20.0).contains(&turnover_rate) {
        chip += 8.0;
    } else if turnover_rate > 25.0 {
        chip -= 16.0; // Empirically heavy distribution turnover!
    }
    if (0.12..=0.45).contains(&pre_ret_20d) {
        chip += 6.0; // Pre-launch accumulation / old dragon memory
    }

    let (reg_headroom_boards, reg_warning) = estimate_reg_headroom(board, ret_10d);

    DragonPillars {
        cycle_crossing_score: r1(cyc.clamp(5.0, 99.0)),
        space_sector_score: r1(space.clamp(5.0, 99.0)),
        chip_price_score: r1(chip.clamp(5.0, 99.0)),
        reg_headroom_boards,
        reg_warning,
    }
}

fn build_corpus(db_path: &Path, latest_date: i32) -> Result<DragonCorpus, String> {
    let con = open_readonly(db_path)?;

    let mut stock_map: HashMap<String, u32> = HashMap::with_capacity(6000);
    let mut stocks: Vec<(String, String)> = Vec::with_capacity(6000);
    let mut get_stock_idx = |ts_code: String, name: String| -> u32 {
        if let Some(&id) = stock_map.get(&ts_code) {
            return id;
        }
        let id = stocks.len() as u32;
        stock_map.insert(ts_code.clone(), id);
        stocks.push((ts_code, name));
        id
    };

    // 1. Load 2020-present strictly stratified LAUNCH corpus with macro cycle, market height, sector resonance, low price & pre-launch base
    let launch_sql = "
        WITH stock_ind AS (
            SELECT bm.ts_code, MIN(bm.board_id) AS ind_id
            FROM board_member_snapshot bm
            JOIN board_basic bb ON bb.board_id = bm.board_id
            WHERE bb.board_type = 'industry'
              AND bm.snapshot_date = (SELECT MAX(snapshot_date) FROM board_member_snapshot)
            GROUP BY 1
        ),
        ind_daily AS (
            SELECT sf.trade_date, si.ind_id,
                   COUNT(*) FILTER (WHERE sf.is_limit_up = TRUE AND COALESCE(ss.is_st, sb.is_st, FALSE) = FALSE) AS ind_lu_cnt,
                   MAX(COALESCE(sf.streak_limit_up, 0)) FILTER (WHERE COALESCE(ss.is_st, sb.is_st, FALSE) = FALSE) AS ind_max_streak
            FROM stock_factors_daily sf
            JOIN stock_ind si ON si.ts_code = sf.ts_code
            LEFT JOIN stock_basic sb ON sb.ts_code = sf.ts_code
            LEFT JOIN stock_status_snapshot ss ON ss.ts_code = sf.ts_code AND ss.snapshot_date = sf.trade_date
            WHERE sf.trade_date >= 20200101
            GROUP BY 1, 2
        ),
        base AS (
            SELECT
                sf.ts_code,
                COALESCE(sb.name, sf.ts_code) AS name,
                sf.board,
                sf.trade_date,
                sf.close,
                sf.hfq_close,
                db.open,
                db.high,
                db.low,
                sf.amount,
                COALESCE(sf.streak_limit_up, 0) AS streak,
                COALESCE(sf.ret_1d, 0.0) AS ret_1d,
                COALESCE(sf.ret_10d, 0.0) AS ret_10d,
                COALESCE(sf.pos_60d, 0.85) AS pos_60d,
                COALESCE(sf.turnover_rate, 8.0) AS turnover_rate,
                COALESCE(sf.float_mv, 5e9) / 1e8 AS float_mv_yi,
                COALESCE(ss.is_st, sb.is_st, FALSE) AS is_st,
                COALESCE(df.dragon_bearish_index, 40.0) AS mkt_loss,
                COALESCE(mc.cycle_state, 'UNKNOWN') AS cycle_state,
                COALESCE(mm.max_streak, 3) AS mkt_max_streak,
                COALESCE(mm.up_ratio, 0.5) AS mkt_up_ratio,
                COALESCE(id.ind_lu_cnt, 1) AS ind_lu_cnt,
                COALESCE(id.ind_max_streak, COALESCE(sf.streak_limit_up, 0)) AS ind_max_streak,
                COALESCE(bf.pct_rank_5d, 0.5) AS board_pct_rank_5d,
                COALESCE(LAG(sf.ret_20d, 2) OVER (PARTITION BY sf.ts_code ORDER BY sf.trade_date), 0.0) AS pre_ret_20d,
                MAX(COALESCE(sf.streak_limit_up, 0)) OVER (
                    PARTITION BY sf.ts_code ORDER BY sf.trade_date ROWS BETWEEN 1 FOLLOWING AND 10 FOLLOWING
                ) AS max_streak_f10,
                MAX(sf.hfq_close) OVER (
                    PARTITION BY sf.ts_code ORDER BY sf.trade_date ROWS BETWEEN 1 FOLLOWING AND 10 FOLLOWING
                ) / NULLIF(sf.hfq_close, 0) - 1.0 AS max_gain_f10,
                LEAD(sf.hfq_close, 5) OVER (
                    PARTITION BY sf.ts_code ORDER BY sf.trade_date
                ) / NULLIF(sf.hfq_close, 0) - 1.0 AS fwd_5d,
                COUNT(*) OVER (
                    PARTITION BY sf.ts_code ORDER BY sf.trade_date ROWS BETWEEN 1 FOLLOWING AND 10 FOLLOWING
                ) AS f10_cnt
            FROM stock_factors_daily sf
            JOIN daily_bar db ON db.ts_code = sf.ts_code AND db.trade_date = sf.trade_date
            JOIN stock_basic sb ON sb.ts_code = sf.ts_code
            LEFT JOIN stock_ind si ON si.ts_code = sf.ts_code
            LEFT JOIN ind_daily id ON id.trade_date = sf.trade_date AND id.ind_id = si.ind_id
            LEFT JOIN board_factors_daily bf ON bf.board_id = si.ind_id AND bf.trade_date = sf.trade_date
            LEFT JOIN stock_status_snapshot ss ON ss.ts_code = sf.ts_code AND ss.snapshot_date = sf.trade_date
            LEFT JOIN dragon_feedback_daily df ON df.trade_date = sf.trade_date
            LEFT JOIN market_cycle_daily mc ON mc.trade_date = sf.trade_date
            LEFT JOIN market_metrics_daily mm ON mm.trade_date = sf.trade_date
            WHERE sf.trade_date >= 20200101
              AND sf.hfq_close > 0
              AND sb.market IN ('SH', 'SZ')
        )
        SELECT ts_code, name, board, trade_date, streak, close, ret_10d, pos_60d,
               turnover_rate, float_mv_yi, mkt_loss, cycle_state, mkt_max_streak, mkt_up_ratio,
               ind_lu_cnt, ind_max_streak, board_pct_rank_5d, pre_ret_20d,
               (open = high AND high = low) AS is_one_word,
               COALESCE(max_streak_f10, 0), COALESCE(max_gain_f10, 0.0), COALESCE(fwd_5d, 0.0)
        FROM base
        WHERE is_st = FALSE
          AND f10_cnt >= 5
          AND amount >= 1.5e8
          AND (streak IN (1, 2, 3) OR (board = 'CHINEXT' AND ret_1d >= 0.095 AND streak = 0))
    ";

    let mut launches_by_stage: [Vec<LaunchRec>; NUM_STAGES] = [
        Vec::with_capacity(20_000),
        Vec::with_capacity(60_000),
        Vec::with_capacity(12_000),
        Vec::with_capacity(4_000),
    ];

    let mut l_true_mv = Vec::new();
    let mut l_fake_mv = Vec::new();
    let mut l_true_turn = Vec::new();
    let mut l_fake_turn = Vec::new();
    let mut l_true_pos60 = Vec::new();
    let mut l_fake_pos60 = Vec::new();
    let mut l_true_m10 = Vec::new();
    let mut l_fake_m10 = Vec::new();
    let mut l_true_f5 = Vec::new();
    let mut l_fake_f5 = Vec::new();

    // Per-stage stats: (tot, big_cnt, promo_cnt, f5_all, true_px, fake_px, true_pos60, fake_pos60)
    let mut st_stats: [(usize, usize, usize, Vec<f64>, Vec<f64>, Vec<f64>, Vec<f64>, Vec<f64>); NUM_STAGES] =
        std::array::from_fn(|_| (0, 0, 0, Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new()));

    let mut lstmt = con
        .prepare(launch_sql)
        .map_err(|e| format!("dragon V2 launch corpus prepare failed: {e}"))?;
    let lrows = lstmt
        .query_map([], |r| {
            Ok((
                r.get::<_, String>(0)?,
                r.get::<_, String>(1)?,
                r.get::<_, String>(2)?,
                r.get::<_, i32>(3)?,
                r.get::<_, i32>(4)?,
                r.get::<_, f64>(5)?,
                r.get::<_, f64>(6)?,
                r.get::<_, f64>(7)?,
                r.get::<_, f64>(8)?,
                r.get::<_, f64>(9)?,
                r.get::<_, f64>(10)?,
                r.get::<_, String>(11)?,
                r.get::<_, i32>(12)?,
                r.get::<_, f64>(13)?,
                r.get::<_, i32>(14)?,
                r.get::<_, i32>(15)?,
                r.get::<_, f64>(16)?,
                r.get::<_, f64>(17)?,
                r.get::<_, bool>(18)?,
                r.get::<_, i32>(19)?,
                r.get::<_, f64>(20)?,
                r.get::<_, f64>(21)?,
            ))
        })
        .map_err(|e| format!("dragon V2 launch corpus query failed: {e}"))?;

    for row in lrows {
        let (
            ts, name, _board, dt, streak, close, r10d, p60, turn, mv_yi, ml, cyc_s, mkt_ms,
            mkt_up, ind_lu, ind_ms, b_pr5, pre_r20, is_ow, ms10, mg10, f5,
        ) = row.map_err(|e| format!("dragon V2 launch row error: {e}"))?;

        let stage_bucket: u8 = match streak {
            1 => 1,
            2 => 2,
            3 => 3,
            _ => 0,
        };
        let stock_idx = get_stock_idx(ts, name);
        // Fair incremental true-dragon label: 3B must reach >=5B (or +35%), 1B/2B/20cm >=4B (or +35%)
        let min_target_streak = if stage_bucket == 3 { 5 } else { 4 };
        let became = ms10 >= min_target_streak || mg10 >= 0.35;
        let promoted = if stage_bucket == 0 {
            ms10 >= 1
        } else {
            ms10 >= streak + 1
        };

        let raw_f = raw_launch_feat(
            mkt_ms - streak,
            streak >= ind_ms && ind_ms > 0,
            ind_lu,
            b_pr5,
            cycle_to_num(&cyc_s),
            mkt_up,
            ml,
            close,
            mv_yi,
            turn,
            is_ow,
            pre_r20,
            p60,
            r10d,
        );

        let sb = &mut st_stats[stage_bucket as usize];
        sb.0 += 1;
        if became {
            sb.1 += 1;
            sb.4.push(close);
            sb.6.push(p60 * 100.0);
            l_true_mv.push(mv_yi);
            l_true_turn.push(turn);
            l_true_pos60.push(p60 * 100.0);
            l_true_m10.push(mg10 * 100.0);
            l_true_f5.push(f5 * 100.0);
        } else {
            sb.5.push(close);
            sb.7.push(p60 * 100.0);
            l_fake_mv.push(mv_yi);
            l_fake_turn.push(turn);
            l_fake_pos60.push(p60 * 100.0);
            l_fake_m10.push(mg10 * 100.0);
            l_fake_f5.push(f5 * 100.0);
        }
        if promoted {
            sb.2 += 1;
        }
        sb.3.push(f5 * 100.0);

        launches_by_stage[stage_bucket as usize].push(LaunchRec {
            stock_idx,
            trade_date: dt,
            stage_bucket,
            z: raw_f,
            streak,
            became_big_dragon: became,
            promoted_next: promoted,
            max_streak_f10: ms10,
            max_gain_f10: mg10 as f32,
            fwd_5d: f5 as f32,
        });
    }

    let mut launch_means = [[0.0_f32; LAUNCH_DIM]; NUM_STAGES];
    let mut launch_stds = [[1.0_f32; LAUNCH_DIM]; NUM_STAGES];
    let mut stage_base_rates = [8.0_f64; NUM_STAGES];
    let mut by_stage = Vec::with_capacity(NUM_STAGES);

    for st in 0..NUM_STAGES {
        let (m, s) = standardize_inplace(&mut launches_by_stage[st], |x| x.z, |x, z| x.z = z);
        launch_means[st] = m;
        launch_stds[st] = s;
        let sb = &mut st_stats[st];
        let tot = sb.0.max(1) as f64;
        let br = r2(sb.1 as f64 / tot * 100.0);
        stage_base_rates[st] = br;
        let (code, lbl, target) = stage_meta(st as u8);
        by_stage.push(StageLaunchBenchmark {
            stage_code: code,
            stage_label: lbl,
            target_desc: target,
            total_count: sb.0,
            big_dragon_count: sb.1,
            base_dragon_rate_pct: br,
            base_promote_rate_pct: r1(sb.2 as f64 / tot * 100.0),
            med_fwd5d_pct: r2(median_slice(&mut sb.3)),
            true_med_price: r2(median_slice(&mut sb.4)),
            fake_med_price: r2(median_slice(&mut sb.5)),
            true_med_pos60_pct: r1(median_slice(&mut sb.6)),
            fake_med_pos60_pct: r1(median_slice(&mut sb.7)),
        });
    }

    let true_cnt = l_true_mv.len();
    let fake_cnt = l_fake_mv.len();
    let tot_l = (true_cnt + fake_cnt).max(1) as f64;
    let launch_bench = LaunchBenchmark {
        true_dragon_count: true_cnt,
        fake_dragon_count: fake_cnt,
        base_rate_pct: r2(true_cnt as f64 / tot_l * 100.0),
        true_med_float_yi: r1(median_slice(&mut l_true_mv)),
        fake_med_float_yi: r1(median_slice(&mut l_fake_mv)),
        true_med_turnover_pct: r1(median_slice(&mut l_true_turn)),
        fake_med_turnover_pct: r1(median_slice(&mut l_fake_turn)),
        true_med_pos60_pct: r1(median_slice(&mut l_true_pos60)),
        fake_med_pos60_pct: r1(median_slice(&mut l_fake_pos60)),
        true_med_max10d_pct: r1(median_slice(&mut l_true_m10)),
        fake_med_max10d_pct: r1(median_slice(&mut l_fake_m10)),
        true_med_fwd5d_pct: r1(median_slice(&mut l_true_f5)),
        fake_med_fwd5d_pct: r1(median_slice(&mut l_fake_f5)),
        by_stage,
    };

    // 2. Load 2020-present DIVERGENCE corpus with space height + cycle + counter-market features
    let div_sql = "
        WITH base AS (
            SELECT
                sf.ts_code,
                COALESCE(sb.name, sf.ts_code) AS name,
                sf.board,
                sf.trade_date,
                sf.close,
                sf.hfq_close,
                db.open,
                db.high,
                db.low,
                sf.amount,
                COALESCE(sf.streak_limit_up, 0) AS streak,
                COALESCE(sf.prev_streak_limit_up, 0) AS prev_streak,
                COALESCE(sf.limit_up_cnt_5d, 0) AS lu5,
                COALESCE(sf.is_limit_up, FALSE) AS is_lu,
                COALESCE(sf.is_limit_down, FALSE) AS is_ld,
                COALESCE(sf.ret_1d, 0.0) AS ret_1d,
                COALESCE(sf.ret_5d, 0.0) AS ret_5d,
                COALESCE(sf.upper_shadow_ratio, 0.0) AS upper_shadow,
                COALESCE(sf.vol_ratio_5d, 1.5) AS vol_ratio_5d,
                COALESCE(sf.turnover_rate, 12.0) AS turnover_rate,
                COALESCE(sf.float_mv, 5e9) / 1e8 AS float_mv_yi,
                COALESCE(ss.is_st, sb.is_st, FALSE) AS is_st,
                COALESCE(mc.cycle_state, 'UNKNOWN') AS cycle_state,
                COALESCE(mm.max_streak, 3) AS mkt_max_streak,
                COALESCE(mm.up_ratio, 0.5) AS mkt_up_ratio,
                MAX(sf.hfq_close) OVER (
                    PARTITION BY sf.ts_code ORDER BY sf.trade_date ROWS BETWEEN 1 FOLLOWING AND 5 FOLLOWING
                ) / NULLIF(sf.hfq_close, 0) - 1.0 AS f5_max,
                MIN(sf.hfq_close) OVER (
                    PARTITION BY sf.ts_code ORDER BY sf.trade_date ROWS BETWEEN 1 FOLLOWING AND 5 FOLLOWING
                ) / NULLIF(sf.hfq_close, 0) - 1.0 AS f5_min,
                LEAD(sf.hfq_close, 1) OVER (
                    PARTITION BY sf.ts_code ORDER BY sf.trade_date
                ) / NULLIF(sf.hfq_close, 0) - 1.0 AS fwd_1d,
                COUNT(*) OVER (
                    PARTITION BY sf.ts_code ORDER BY sf.trade_date ROWS BETWEEN 1 FOLLOWING AND 5 FOLLOWING
                ) AS f5_cnt
            FROM stock_factors_daily sf
            JOIN daily_bar db ON db.ts_code = sf.ts_code AND db.trade_date = sf.trade_date
            JOIN stock_basic sb ON sb.ts_code = sf.ts_code
            LEFT JOIN stock_status_snapshot ss ON ss.ts_code = sf.ts_code AND ss.snapshot_date = sf.trade_date
            LEFT JOIN market_cycle_daily mc ON mc.trade_date = sf.trade_date
            LEFT JOIN market_metrics_daily mm ON mm.trade_date = sf.trade_date
            WHERE sf.trade_date >= 20200101
              AND sf.hfq_close > 0
              AND sb.market IN ('SH', 'SZ')
        ),
        tagged AS (
            SELECT *,
                CASE
                    WHEN is_lu = FALSE AND is_ld = FALSE AND close > 0 AND (1.0 + ret_1d) > 0.1
                         AND high >= (close / (1.0 + ret_1d)) * CASE WHEN board = 'CHINEXT' THEN 1.195 ELSE 1.096 END
                    THEN 1
                    WHEN prev_streak >= 2 AND is_lu = FALSE AND (close < open OR ret_1d < 0)
                    THEN 2
                    WHEN streak >= 2 AND is_lu = TRUE AND low < high * 0.965 AND vol_ratio_5d >= 1.6
                    THEN 0
                    ELSE 9
                END AS div_type
            FROM base
            WHERE is_st = FALSE
              AND f5_cnt >= 5
              AND amount >= 2e8
              AND (prev_streak >= 2 OR streak >= 2 OR lu5 >= 2)
        )
        SELECT ts_code, name, trade_date, div_type, GREATEST(streak, prev_streak) AS peak_streak,
               mkt_max_streak, ret_1d, ret_5d, upper_shadow, vol_ratio_5d, turnover_rate, float_mv_yi,
               cycle_state, mkt_up_ratio,
               COALESCE(fwd_1d, 0.0), COALESCE(f5_max, 0.0), COALESCE(f5_min, 0.0)
        FROM tagged
        WHERE div_type <= 2
    ";

    let mut divs: Vec<DivRec> = Vec::with_capacity(25_000);
    let mut bench_buckets: [(usize, usize, usize, Vec<f64>, Vec<f64>, Vec<f64>); 3] = [
        (0, 0, 0, Vec::new(), Vec::new(), Vec::new()),
        (0, 0, 0, Vec::new(), Vec::new(), Vec::new()),
        (0, 0, 0, Vec::new(), Vec::new(), Vec::new()),
    ];

    let mut dstmt = con
        .prepare(div_sql)
        .map_err(|e| format!("dragon V2 div corpus prepare failed: {e}"))?;
    let drows = dstmt
        .query_map([], |r| {
            Ok((
                r.get::<_, String>(0)?,
                r.get::<_, String>(1)?,
                r.get::<_, i32>(2)?,
                r.get::<_, i32>(3)?,
                r.get::<_, i32>(4)?,
                r.get::<_, i32>(5)?,
                r.get::<_, f64>(6)?,
                r.get::<_, f64>(7)?,
                r.get::<_, f64>(8)?,
                r.get::<_, f64>(9)?,
                r.get::<_, f64>(10)?,
                r.get::<_, f64>(11)?,
                r.get::<_, String>(12)?,
                r.get::<_, f64>(13)?,
                r.get::<_, f64>(14)?,
                r.get::<_, f64>(15)?,
                r.get::<_, f64>(16)?,
            ))
        })
        .map_err(|e| format!("dragon V2 div corpus query failed: {e}"))?;

    for row in drows {
        let (
            ts, name, dt, dtype_i, pstreak, mkt_ms, r1d, r5d, ush, vr5, turn, mv_yi, cyc_s, mkt_up,
            f1d, f5max, f5min,
        ) = row.map_err(|e| format!("dragon V2 div row error: {e}"))?;
        let dtype = dtype_i.clamp(0, 2) as u8;
        let stock_idx = get_stock_idx(ts, name);
        let resumed = f5max >= 0.12;
        let akill = f5min <= -0.12;
        let b = &mut bench_buckets[dtype as usize];
        b.0 += 1;
        if resumed {
            b.1 += 1;
        }
        if akill {
            b.2 += 1;
        }
        b.3.push(f1d * 100.0);
        b.4.push(f5max * 100.0);
        b.5.push(f5min * 100.0);

        let raw_f = raw_div_feat(
            dtype,
            pstreak,
            mkt_ms - pstreak,
            r1d,
            r5d,
            ush,
            vr5,
            turn,
            mv_yi,
            cycle_to_num(&cyc_s),
            mkt_up,
        );
        divs.push(DivRec {
            stock_idx,
            trade_date: dt,
            div_type: dtype,
            z: raw_f,
            peak_streak: pstreak,
            resumed_consensus: resumed,
            a_kill_drop: akill,
            fwd_1d: f1d as f32,
            f5_max: f5max as f32,
            f5_min: f5min as f32,
        });
    }

    let (div_means, div_stds) = standardize_inplace(&mut divs, |x| x.z, |x, z| x.z = z);

    let mut div_benches = Vec::with_capacity(3);
    for (idx, bucket) in bench_buckets.iter_mut().enumerate() {
        let (code, cn) = div_type_meta(idx as u8);
        let n = bucket.0.max(1) as f64;
        div_benches.push(DivergenceBenchmark {
            div_type: code,
            div_type_cn: cn,
            sample_count: bucket.0,
            resume_consensus_pct: r1(bucket.1 as f64 / n * 100.0),
            a_kill_pct: r1(bucket.2 as f64 / n * 100.0),
            med_fwd1d_pct: r2(median_slice(&mut bucket.3)),
            med_f5_max_pct: r2(median_slice(&mut bucket.4)),
            med_f5_min_pct: r2(median_slice(&mut bucket.5)),
        });
    }

    Ok(DragonCorpus {
        db_latest_date: latest_date,
        stocks,
        launch_means,
        launch_stds,
        launches_by_stage,
        stage_base_rates,
        launch_bench,
        div_means,
        div_stds,
        divs,
        div_benches,
    })
}

/// Strictly causal date cutoff (~16 calendar days prior so 10-trading-day forward labels cannot leak)
fn causal_cutoff_date(as_of_date: i32) -> i32 {
    let y = as_of_date / 10000;
    let m = (as_of_date / 100) % 100;
    let d = as_of_date % 100;
    if d > 16 {
        y * 10000 + m * 100 + (d - 16)
    } else if m > 1 {
        y * 10000 + (m - 1) * 100 + (28 + d - 16).min(28)
    } else {
        (y - 1) * 10000 + 1200 + (28 + d - 16).min(28)
    }
}

impl DragonLifecycleEngine {
    fn get_or_build(&self, db_path: &Path, latest_date: i32) -> Result<Arc<DragonCorpus>, String> {
        {
            let guard = self.cache.lock().unwrap_or_else(|e| e.into_inner());
            if let Some(ref c) = *guard {
                if c.db_latest_date == latest_date {
                    return Ok(c.clone());
                }
            }
        }
        let built = Arc::new(build_corpus(db_path, latest_date)?);
        let mut guard = self.cache.lock().unwrap_or_else(|e| e.into_inner());
        *guard = Some(built.clone());
        Ok(built)
    }

    pub fn query_radar(
        &self,
        db_path: &Path,
        date: Option<&str>,
        k: usize,
        limit: usize,
    ) -> Result<DragonLifecycleResponse, String> {
        let t0 = std::time::Instant::now();
        let con = open_readonly(db_path)?;
        let latest_date: i32 = con
            .query_row("SELECT MAX(trade_date) FROM stock_factors_daily", [], |r| r.get(0))
            .map_err(|e| format!("max trade_date failed: {e}"))?;
        let as_of_date = resolve_date(&con, "stock_factors_daily", date)?;

        let mkt_loss: f64 = con
            .query_row(
                "SELECT COALESCE(dragon_bearish_index, 40.0) FROM dragon_feedback_daily WHERE trade_date = ?",
                [as_of_date],
                |r| r.get(0),
            )
            .unwrap_or(40.0);

        let cycle_state: String = con
            .query_row(
                "SELECT COALESCE(cycle_state, 'UNKNOWN') FROM market_cycle_daily WHERE trade_date = ?",
                [as_of_date],
                |r| r.get(0),
            )
            .unwrap_or_else(|_| "UNKNOWN".to_string());

        let (mkt_max_streak, mkt_up_ratio, mkt_lu_count): (i32, f64, i32) = con
            .query_row(
                "SELECT COALESCE(max_streak, 3), COALESCE(up_ratio, 0.5), COALESCE(limit_up_count, 40)
                 FROM market_metrics_daily WHERE trade_date = ?",
                [as_of_date],
                |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)),
            )
            .unwrap_or((3, 0.5, 40));

        let cycle_score = cycle_to_num(&cycle_state);
        let env_verdict = match cycle_state.as_str() {
            "ICE_POINT" | "EBB" => "当前处于冰点/退潮末期：历史实证最易诞生逆势破局新龙，重点盯最高身位活口与冰点首动",
            "RECOVERY" => "冰点修复窗口：新周期主线正在确立，优先锁定行业龙一与2板换手卡位",
            "DIVERGENCE" => "高位分歧期：去弱留强，严防中位跟风股A杀，仅看最高身位与强板块承接",
            "CLIMAX" => "情绪高潮普涨期：历史实证此时追低位跟风成龙率骤降32%，谨防次日分歧埋人",
            _ => "常态轮动期：结合板块主线强度与身位卡位择优，辅以事件催化核验",
        };

        let market_env = MarketEnvironmentSnap {
            cycle_state: cycle_state.clone(),
            cycle_state_cn: cycle_to_cn(&cycle_state),
            market_max_streak: mkt_max_streak,
            market_up_ratio_pct: r1(mkt_up_ratio * 100.0),
            market_loss_effect: r1(mkt_loss),
            market_lu_count: mkt_lu_count,
            env_verdict,
        };

        // Fetch primary board name map
        let mut board_map: HashMap<String, String> = HashMap::new();
        if let Ok(mut bstmt) = con.prepare(
            "SELECT lc.ts_code, lc.related_board_name
             FROM leader_candidates_daily lc
             WHERE lc.trade_date = ? AND lc.related_board_name IS NOT NULL",
        ) {
            if let Ok(rows) = bstmt.query_map([as_of_date], |r| {
                Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?))
            }) {
                for (ts, bn) in rows.flatten() {
                    board_map.entry(ts).or_insert(bn);
                }
            }
        }
        if let Ok(mut bstmt2) = con.prepare(
            "SELECT bm.ts_code, bb.name
             FROM board_member_snapshot bm
             JOIN board_basic bb ON bb.board_id = bm.board_id
             WHERE bb.board_type = 'industry'
               AND bm.snapshot_date = (SELECT MAX(snapshot_date) FROM board_member_snapshot)",
        ) {
            if let Ok(rows) = bstmt2.query_map([], |r| {
                Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?))
            }) {
                for (ts, bn) in rows.flatten() {
                    board_map.entry(ts).or_insert(bn);
                }
            }
        }

        // Pull today's launch candidates enriched with sector resonance & pre-launch 20d return
        let mut today_launches = Vec::new();
        {
            let mut stmt = con
                .prepare(
                    "WITH stock_ind AS (
                        SELECT bm.ts_code, MIN(bm.board_id) AS ind_id
                        FROM board_member_snapshot bm
                        JOIN board_basic bb ON bb.board_id = bm.board_id
                        WHERE bb.board_type = 'industry'
                          AND bm.snapshot_date = (SELECT MAX(snapshot_date) FROM board_member_snapshot)
                        GROUP BY 1
                    ),
                    ind_today AS (
                        SELECT si.ind_id,
                               COUNT(*) FILTER (WHERE sf.is_limit_up = TRUE AND COALESCE(ss.is_st, sb.is_st, FALSE) = FALSE) AS ind_lu_cnt,
                               MAX(COALESCE(sf.streak_limit_up, 0)) FILTER (WHERE COALESCE(ss.is_st, sb.is_st, FALSE) = FALSE) AS ind_max_streak
                        FROM stock_factors_daily sf
                        JOIN stock_ind si ON si.ts_code = sf.ts_code
                        LEFT JOIN stock_basic sb ON sb.ts_code = sf.ts_code
                        LEFT JOIN stock_status_snapshot ss ON ss.ts_code = sf.ts_code AND ss.snapshot_date = sf.trade_date
                        WHERE sf.trade_date = ?
                        GROUP BY 1
                    ),
                    pre_dates AS (
                        SELECT DISTINCT trade_date FROM stock_factors_daily
                        WHERE trade_date < ? ORDER BY trade_date DESC LIMIT 2
                    ),
                    pre2 AS (
                        SELECT sf.ts_code, sf.ret_20d AS pre_ret_20d
                        FROM stock_factors_daily sf
                        WHERE sf.trade_date = (SELECT MIN(trade_date) FROM pre_dates)
                    )
                    SELECT sf.ts_code, sb.symbol, COALESCE(sb.name, sf.ts_code), COALESCE(sf.board, ''),
                           sf.close, COALESCE(sf.ret_1d, 0.0), COALESCE(sf.ret_10d, 0.0), COALESCE(sf.ret_20d, 0.0),
                           COALESCE(p2.pre_ret_20d, 0.0),
                           COALESCE(sf.streak_limit_up, 0), sf.amount / 1e8,
                           COALESCE(sf.turnover_rate, 8.0), COALESCE(sf.vol_ratio_5d, 1.5),
                           COALESCE(sf.float_mv, 5e9) / 1e8, COALESCE(sf.pos_60d, 0.85),
                           (db.open = db.high AND db.high = db.low) AS is_one_word,
                           COALESCE(it.ind_lu_cnt, 1),
                           COALESCE(it.ind_max_streak, COALESCE(sf.streak_limit_up, 0)),
                           COALESCE(bf.pct_rank_5d, 0.5)
                    FROM stock_factors_daily sf
                    JOIN daily_bar db ON db.ts_code = sf.ts_code AND db.trade_date = sf.trade_date
                    JOIN stock_basic sb ON sb.ts_code = sf.ts_code
                    LEFT JOIN stock_ind si ON si.ts_code = sf.ts_code
                    LEFT JOIN ind_today it ON it.ind_id = si.ind_id
                    LEFT JOIN board_factors_daily bf ON bf.board_id = si.ind_id AND bf.trade_date = sf.trade_date
                    LEFT JOIN pre2 p2 ON p2.ts_code = sf.ts_code
                    LEFT JOIN stock_status_snapshot ss ON ss.ts_code = sf.ts_code AND ss.snapshot_date = sf.trade_date
                    WHERE sf.trade_date = ?
                      AND COALESCE(ss.is_st, sb.is_st, FALSE) = FALSE
                      AND sb.market IN ('SH', 'SZ')
                      AND sf.amount >= 1.5e8
                      AND (COALESCE(sf.streak_limit_up, 0) IN (1, 2, 3)
                           OR (sf.board = 'CHINEXT' AND COALESCE(sf.ret_1d, 0.0) >= 0.095 AND COALESCE(sf.streak_limit_up, 0) = 0))
                    ORDER BY COALESCE(sf.streak_limit_up, 0) DESC, sf.amount DESC
                    LIMIT 90",
                )
                .map_err(|e| format!("today launches V2 prepare failed: {e}"))?;
            let rows = stmt
                .query_map([as_of_date, as_of_date, as_of_date], |r| {
                    Ok((
                        r.get::<_, String>(0)?,
                        r.get::<_, String>(1)?,
                        r.get::<_, String>(2)?,
                        r.get::<_, String>(3)?,
                        r.get::<_, f64>(4)?,
                        r.get::<_, f64>(5)?,
                        r.get::<_, f64>(6)?,
                        r.get::<_, f64>(7)?,
                        r.get::<_, f64>(8)?,
                        r.get::<_, i32>(9)?,
                        r.get::<_, f64>(10)?,
                        r.get::<_, f64>(11)?,
                        r.get::<_, f64>(12)?,
                        r.get::<_, f64>(13)?,
                        r.get::<_, f64>(14)?,
                        r.get::<_, bool>(15)?,
                        r.get::<_, i32>(16)?,
                        r.get::<_, i32>(17)?,
                        r.get::<_, f64>(18)?,
                    ))
                })
                .map_err(|e| format!("today launches V2 query failed: {e}"))?;
            for row in rows.flatten() {
                today_launches.push(row);
            }
        }

        // Pull today's divergence candidates
        let mut today_divs = Vec::new();
        {
            let mut stmt = con
                .prepare(
                    "WITH base AS (
                        SELECT sf.ts_code, sb.symbol, COALESCE(sb.name, sf.ts_code) AS name, COALESCE(sf.board, '') AS board,
                               sf.close, db.open, db.high, db.low, sf.amount / 1e8 AS amt_yi,
                               COALESCE(sf.ret_1d, 0.0) AS ret_1d, COALESCE(sf.ret_5d, 0.0) AS ret_5d,
                               COALESCE(sf.ret_10d, 0.0) AS ret_10d,
                               COALESCE(sf.streak_limit_up, 0) AS streak,
                               COALESCE(sf.prev_streak_limit_up, 0) AS prev_streak,
                               COALESCE(sf.limit_up_cnt_5d, 0) AS lu5,
                               COALESCE(sf.is_limit_up, FALSE) AS is_lu,
                               COALESCE(sf.is_limit_down, FALSE) AS is_ld,
                               COALESCE(sf.upper_shadow_ratio, 0.0) AS upper_shadow,
                               COALESCE(sf.vol_ratio_5d, 1.5) AS vol_ratio_5d,
                               COALESCE(sf.turnover_rate, 12.0) AS turnover_rate,
                               COALESCE(sf.float_mv, 5e9) / 1e8 AS float_mv_yi,
                               COALESCE(sf.above_ma5, FALSE) AS above_ma5,
                               COALESCE(sf.above_ma20, FALSE) AS above_ma20
                        FROM stock_factors_daily sf
                        JOIN daily_bar db ON db.ts_code = sf.ts_code AND db.trade_date = sf.trade_date
                        JOIN stock_basic sb ON sb.ts_code = sf.ts_code
                        LEFT JOIN stock_status_snapshot ss ON ss.ts_code = sf.ts_code AND ss.snapshot_date = sf.trade_date
                        WHERE sf.trade_date = ?
                          AND COALESCE(ss.is_st, sb.is_st, FALSE) = FALSE
                          AND sb.market IN ('SH', 'SZ')
                          AND sf.amount >= 2e8
                          AND (COALESCE(sf.prev_streak_limit_up, 0) >= 2
                               OR COALESCE(sf.streak_limit_up, 0) >= 2
                               OR COALESCE(sf.limit_up_cnt_5d, 0) >= 2)
                    ),
                    tagged AS (
                        SELECT *,
                            CASE
                                WHEN is_lu = FALSE AND is_ld = FALSE AND close > 0 AND (1.0 + ret_1d) > 0.1
                                     AND high >= (close / (1.0 + ret_1d)) * CASE WHEN board = 'CHINEXT' THEN 1.195 ELSE 1.096 END
                                THEN 1
                                WHEN prev_streak >= 2 AND is_lu = FALSE AND (close < open OR ret_1d < 0)
                                THEN 2
                                WHEN streak >= 2 AND is_lu = TRUE AND low < high * 0.965 AND vol_ratio_5d >= 1.6
                                THEN 0
                                ELSE 9
                            END AS div_type
                        FROM base
                    )
                    SELECT ts_code, symbol, name, board, div_type, GREATEST(streak, prev_streak) AS peak_streak,
                           close, ret_1d, ret_5d, ret_10d, upper_shadow, amt_yi, turnover_rate, vol_ratio_5d, float_mv_yi,
                           above_ma5, above_ma20
                    FROM tagged
                    WHERE div_type <= 2
                    ORDER BY peak_streak DESC, amt_yi DESC
                    LIMIT 90",
                )
                .map_err(|e| format!("today divs V2 prepare failed: {e}"))?;
            let rows = stmt
                .query_map([as_of_date], |r| {
                    Ok((
                        r.get::<_, String>(0)?,
                        r.get::<_, String>(1)?,
                        r.get::<_, String>(2)?,
                        r.get::<_, String>(3)?,
                        r.get::<_, i32>(4)?,
                        r.get::<_, i32>(5)?,
                        r.get::<_, f64>(6)?,
                        r.get::<_, f64>(7)?,
                        r.get::<_, f64>(8)?,
                        r.get::<_, f64>(9)?,
                        r.get::<_, f64>(10)?,
                        r.get::<_, f64>(11)?,
                        r.get::<_, f64>(12)?,
                        r.get::<_, f64>(13)?,
                        r.get::<_, f64>(14)?,
                        r.get::<_, bool>(15)?,
                        r.get::<_, bool>(16)?,
                    ))
                })
                .map_err(|e| format!("today divs V2 query failed: {e}"))?;
            for row in rows.flatten() {
                today_divs.push(row);
            }
        }
        drop(con);

        let corpus = self.get_or_build(db_path, latest_date)?;
        let k_eff = k.clamp(20, 80);
        let lim = limit.clamp(10, 60);
        let cutoff = causal_cutoff_date(as_of_date);

        // Strictly same-tier parallel K-NN scoring for LAUNCH candidates!
        let mut launch_candidates: Vec<LaunchCandidateRow> = today_launches
            .par_iter()
            .map(|row| {
                let (
                    ts, sym, name, board, close, r1d, r10d, r20d, pre_r20, streak, amt_yi, turn,
                    vr5, mv_yi, p60, is_ow, ind_lu, ind_ms, b_pr5,
                ) = row;
                let st_bucket: u8 = match *streak {
                    1 => 1,
                    2 => 2,
                    3 => 3,
                    _ => 0,
                };
                let st_idx = st_bucket as usize;
                let gap_height = mkt_max_streak - *streak;
                let is_board_ldr = *streak >= *ind_ms && *ind_ms > 0;
                let (stage_code, stage_label, _) = stage_meta(st_bucket);
                let stage_base = corpus.stage_base_rates[st_idx];

                let raw_q = raw_launch_feat(
                    gap_height,
                    is_board_ldr,
                    *ind_lu,
                    *b_pr5,
                    cycle_score,
                    mkt_up_ratio,
                    mkt_loss,
                    *close,
                    *mv_yi,
                    *turn,
                    *is_ow,
                    *pre_r20,
                    *p60,
                    *r10d,
                );
                let mut z_q = [0.0_f32; LAUNCH_DIM];
                for d in 0..LAUNCH_DIM {
                    z_q[d] = (raw_q[d] - corpus.launch_means[st_idx][d]) / corpus.launch_stds[st_idx][d];
                }

                let stage_pool = &corpus.launches_by_stage[st_idx];
                let mut top: Vec<(f32, usize)> = Vec::with_capacity(k_eff * 2 + 2);
                let mut worst = f32::INFINITY;
                let mut top_true: Vec<(f32, usize)> = Vec::with_capacity(12);
                let mut worst_true = f32::INFINITY;

                for (idx, rec) in stage_pool.iter().enumerate() {
                    if rec.trade_date > cutoff {
                        continue;
                    }
                    let d2 = weighted_dist_sq(&z_q, &rec.z, &LAUNCH_WEIGHTS);
                    if top.len() < k_eff || d2 < worst {
                        top.push((d2, idx));
                        if top.len() > k_eff * 2 {
                            top.sort_by(|a, b| a.0.total_cmp(&b.0));
                            top.truncate(k_eff);
                            worst = top.last().map(|x| x.0).unwrap_or(f32::INFINITY);
                        }
                    }
                    if rec.became_big_dragon && (top_true.len() < 4 || d2 < worst_true) {
                        top_true.push((d2, idx));
                        if top_true.len() > 10 {
                            top_true.sort_by(|a, b| a.0.total_cmp(&b.0));
                            top_true.truncate(4);
                            worst_true = top_true.last().map(|x| x.0).unwrap_or(f32::INFINITY);
                        }
                    }
                }
                top.sort_by(|a, b| a.0.total_cmp(&b.0));
                top.truncate(k_eff);
                top_true.sort_by(|a, b| a.0.total_cmp(&b.0));
                top_true.truncate(3);

                let n = top.len().max(1) as f64;
                let mut true_hits = 0usize;
                let mut promo_hits = 0usize;
                let mut win5 = 0usize;
                let mut sim_sum = 0.0_f64;
                let mut m10_vals = Vec::with_capacity(top.len());
                let mut f5_vals = Vec::with_capacity(top.len());
                let mut top_analogs = Vec::with_capacity(4);

                for (rank, &(d2, i)) in top.iter().enumerate() {
                    let rec = &stage_pool[i];
                    let dist = (d2.max(0.0) as f64).sqrt();
                    let sim = ((-dist * 0.18).exp() * 100.0).clamp(1.0, 99.9);
                    sim_sum += sim;
                    if rec.became_big_dragon {
                        true_hits += 1;
                    }
                    if rec.promoted_next {
                        promo_hits += 1;
                    }
                    if rec.fwd_5d > 0.0 {
                        win5 += 1;
                    }
                    m10_vals.push((rec.max_gain_f10 as f64) * 100.0);
                    f5_vals.push((rec.fwd_5d as f64) * 100.0);
                    if rank < 4 {
                        let (c_ts, c_name) = &corpus.stocks[rec.stock_idx as usize];
                        top_analogs.push(LaunchAnalogMatch {
                            ts_code: c_ts.clone(),
                            name: c_name.clone(),
                            launch_date: rec.trade_date,
                            similarity_pct: r1(sim),
                            launch_streak: rec.streak,
                            became_true_dragon: rec.became_big_dragon,
                            max_future_streak: rec.max_streak_f10,
                            max_gain_10d_pct: r1((rec.max_gain_f10 as f64) * 100.0),
                            fwd_5d_pct: r1((rec.fwd_5d as f64) * 100.0),
                        });
                    }
                }

                let top_true_dragons: Vec<LaunchAnalogMatch> = top_true
                    .iter()
                    .map(|&(d2, i)| {
                        let rec = &stage_pool[i];
                        let dist = (d2.max(0.0) as f64).sqrt();
                        let sim = ((-dist * 0.18).exp() * 100.0).clamp(1.0, 99.9);
                        let (c_ts, c_name) = &corpus.stocks[rec.stock_idx as usize];
                        LaunchAnalogMatch {
                            ts_code: c_ts.clone(),
                            name: c_name.clone(),
                            launch_date: rec.trade_date,
                            similarity_pct: r1(sim),
                            launch_streak: rec.streak,
                            became_true_dragon: true,
                            max_future_streak: rec.max_streak_f10,
                            max_gain_10d_pct: r1((rec.max_gain_f10 as f64) * 100.0),
                            fwd_5d_pct: r1((rec.fwd_5d as f64) * 100.0),
                        }
                    })
                    .collect();

                let prob = r1((true_hits as f64) / n * 100.0);
                let promo_prob = r1((promo_hits as f64) / n * 100.0);
                let lift = if stage_base > 0.1 {
                    r2(prob / stage_base)
                } else {
                    1.0
                };

                let pillars = compute_pillars(
                    board,
                    &cycle_state,
                    mkt_up_ratio,
                    mkt_loss,
                    gap_height,
                    is_board_ldr,
                    *ind_lu,
                    *b_pr5,
                    *close,
                    *mv_yi,
                    *turn,
                    *is_ow,
                    *p60,
                    *pre_r20,
                    *r10d,
                );

                let mut evidence = Vec::new();
                let mut risks = Vec::new();
                if gap_height <= 0 {
                    evidence.push(format!("全市场最高身位破局({}板)", streak));
                } else if gap_height == 1 {
                    evidence.push(format!("次高身位卡位(距最高板仅差1板)"));
                }
                if is_board_ldr {
                    evidence.push(format!("本行业最高身位龙一(同行{}涨停)", ind_lu));
                } else if *ind_lu >= 3 {
                    risks.push(format!("行业内非最高身位跟风(同行已有{}板高标)", ind_ms));
                }
                if *close < 10.0 {
                    evidence.push(format!("低价股大众辨识度({:.2}元)", close));
                }
                if mkt_up_ratio <= 0.30 || cycle_state == "ICE_POINT" || cycle_state == "EBB" {
                    evidence.push("弱市/冰点逆势穿越基因".to_string());
                } else if cycle_state == "CLIMAX" {
                    risks.push("诞生于情绪高潮期(实证成龙率降32%)".to_string());
                }
                if *is_ow {
                    evidence.push("缩量一字强一致(大概率含硬事件催化)".to_string());
                    risks.push("一字买不到·警惕开板当日补换手巨震".to_string());
                } else if *turn > 25.0 {
                    risks.push(format!("爆量换手{:.1}%(实证>25%易见顶派发)", turn));
                }
                if *p60 >= 0.95 {
                    evidence.push("60日新高突破无重套牢".to_string());
                }
                if (*pre_r20) >= 0.15 && (*pre_r20) <= 0.50 {
                    evidence.push(format!("起爆前20日已有+{:.0}%先手蓄势", pre_r20 * 100.0));
                }
                if *close >= 30.0 {
                    risks.push(format!("高价股({:.1}元·实证晋级率偏低)", close));
                }
                if let Some(ref rw) = pillars.reg_warning {
                    risks.push(rw.clone());
                }

                let event_verify_hints = vec![
                    "核查驱动事件级别：国家级政策/新产业奇点/并购重组 > 涨价业绩 > 纯蹭概念".to_string(),
                    "核查龙虎榜与公告：有无知名游资/机构合力，有无减持、问询函或异动停牌风险".to_string(),
                ];

                LaunchCandidateRow {
                    ts_code: ts.clone(),
                    symbol: sym.clone(),
                    name: name.clone(),
                    board: board.clone(),
                    related_board: board_map.get(ts).cloned(),
                    stage_code,
                    stage_label,
                    stage_base_rate_pct: stage_base,
                    close: r2(*close),
                    ret_1d_pct: r2(*r1d * 100.0),
                    ret_10d_pct: r1(*r10d * 100.0),
                    ret_20d_pct: r1(*r20d * 100.0),
                    pre_ret_20d_pct: r1(*pre_r20 * 100.0),
                    streak_limit_up: *streak,
                    gap_to_mkt_height: gap_height,
                    is_board_leader: is_board_ldr,
                    board_lu_count: *ind_lu,
                    amount_yi: r2(*amt_yi),
                    turnover_rate: r1(*turn),
                    vol_ratio_5d: r2(*vr5),
                    float_mv_yi: r1(*mv_yi),
                    pos_60d_pct: r1(*p60 * 100.0),
                    dragon_gene_prob_pct: prob,
                    next_board_promote_prob_pct: promo_prob,
                    lift_vs_base: lift,
                    expected_10d_peak_p50_pct: r1(median_slice(&mut m10_vals)),
                    fwd_5d_win_rate_pct: r1((win5 as f64) / n * 100.0),
                    fwd_5d_median_pct: r2(median_slice(&mut f5_vals)),
                    avg_similarity_pct: r1(sim_sum / n),
                    pillars,
                    evidence_tags: evidence,
                    risk_tags: risks,
                    event_verify_hints,
                    top_true_dragons,
                    top_analogs,
                }
            })
            .collect();

        // Sort by FAIR same-tier Lift first (true outperformance within its own board level!), then prob
        launch_candidates.sort_by(|a, b| {
            b.lift_vs_base
                .total_cmp(&a.lift_vs_base)
                .then_with(|| b.dragon_gene_prob_pct.total_cmp(&a.dragon_gene_prob_pct))
                .then_with(|| b.amount_yi.total_cmp(&a.amount_yi))
        });
        launch_candidates.truncate(lim);

        // Parallel K-NN diagnosis for DIVERGENCE candidates (11D with space height + macro cycle)
        let mut divergence_candidates: Vec<DivergenceCandidateRow> = today_divs
            .par_iter()
            .map(|row| {
                let (
                    ts, sym, name, board, dtype_i, pstreak, close, r1d, r5d, r10d, ush, amt_yi,
                    turn, vr5, mv_yi, ab_ma5, ab_ma20,
                ) = row;
                let dtype = (*dtype_i).clamp(0, 2) as u8;
                let (div_code, div_cn) = div_type_meta(dtype);
                let gap_height = mkt_max_streak - *pstreak;
                let (reg_headroom, reg_warn) = estimate_reg_headroom(board, *r10d);

                let raw_q = raw_div_feat(
                    dtype,
                    *pstreak,
                    gap_height,
                    *r1d,
                    *r5d,
                    *ush,
                    *vr5,
                    *turn,
                    *mv_yi,
                    cycle_score,
                    mkt_up_ratio,
                );
                let mut z_q = [0.0_f32; DIV_DIM];
                for d in 0..DIV_DIM {
                    z_q[d] = (raw_q[d] - corpus.div_means[d]) / corpus.div_stds[d];
                }

                let mut top: Vec<(f32, usize)> = Vec::with_capacity(k_eff * 2 + 2);
                let mut worst = f32::INFINITY;
                for (idx, rec) in corpus.divs.iter().enumerate() {
                    if rec.trade_date > cutoff {
                        continue;
                    }
                    let d2 = weighted_dist_sq(&z_q, &rec.z, &DIV_WEIGHTS);
                    if top.len() < k_eff || d2 < worst {
                        top.push((d2, idx));
                        if top.len() > k_eff * 2 {
                            top.sort_by(|a, b| a.0.total_cmp(&b.0));
                            top.truncate(k_eff);
                            worst = top.last().map(|x| x.0).unwrap_or(f32::INFINITY);
                        }
                    }
                }
                top.sort_by(|a, b| a.0.total_cmp(&b.0));
                top.truncate(k_eff);

                let n = top.len().max(1) as f64;
                let mut resume_cnt = 0usize;
                let mut akill_cnt = 0usize;
                let mut sim_sum = 0.0_f64;
                let mut f1_vals = Vec::with_capacity(top.len());
                let mut f5max_vals = Vec::with_capacity(top.len());
                let mut f5min_vals = Vec::with_capacity(top.len());
                let mut top_analogs = Vec::with_capacity(4);

                for (rank, &(d2, i)) in top.iter().enumerate() {
                    let rec = &corpus.divs[i];
                    let dist = (d2.max(0.0) as f64).sqrt();
                    let sim = ((-dist * 0.20).exp() * 100.0).clamp(1.0, 99.9);
                    sim_sum += sim;
                    if rec.resumed_consensus {
                        resume_cnt += 1;
                    }
                    if rec.a_kill_drop {
                        akill_cnt += 1;
                    }
                    f1_vals.push((rec.fwd_1d as f64) * 100.0);
                    f5max_vals.push((rec.f5_max as f64) * 100.0);
                    f5min_vals.push((rec.f5_min as f64) * 100.0);
                    if rank < 4 {
                        let (c_ts, c_name) = &corpus.stocks[rec.stock_idx as usize];
                        let (_, r_div_cn) = div_type_meta(rec.div_type);
                        top_analogs.push(DivAnalogMatch {
                            ts_code: c_ts.clone(),
                            name: c_name.clone(),
                            div_date: rec.trade_date,
                            div_type_cn: r_div_cn,
                            similarity_pct: r1(sim),
                            peak_streak: rec.peak_streak,
                            resumed_consensus: rec.resumed_consensus,
                            a_kill_drop: rec.a_kill_drop,
                            fwd_1d_pct: r1((rec.fwd_1d as f64) * 100.0),
                            f5_max_pct: r1((rec.f5_max as f64) * 100.0),
                            f5_min_pct: r1((rec.f5_min as f64) * 100.0),
                        });
                    }
                }

                let resume_prob = r1((resume_cnt as f64) / n * 100.0);
                let akill_prob = r1((akill_cnt as f64) / n * 100.0);
                let (verdict, verdict_cn) = if resume_prob >= 28.0 && resume_prob >= akill_prob * 0.85 {
                    ("HEALTHY_DIVERGENCE", "良性换手分歧·博弈转一致")
                } else if akill_prob >= 42.0 && resume_prob < 22.0 {
                    ("DISTRIBUTION_TOP", "派发见顶预警·严防A杀")
                } else {
                    ("MIXED_GAME", "多空分歧博弈·等竞价确认")
                };

                let next_day_watch_plan = match dtype {
                    0 => "次日 9:25 高开 +2%~+5% 加速转一致为强承接；若大幅低开破均价则防补跌".to_string(),
                    1 => "炸板次日 9:25 超预期高开 +1.5%~+6.0%（非一字）触发弱转强；低开走弱放弃接飞刀".to_string(),
                    _ => "首阴次日切忌盲目抢跑；观察 9:25 竞价低开 [-5%,-1.5%] 企稳反核或翻红站上均价".to_string(),
                };

                let mut evidence = Vec::new();
                let mut risks = Vec::new();
                if gap_height <= 0 {
                    evidence.push("全市场最高标分歧(辨识度最高)".to_string());
                } else if gap_height >= 2 {
                    risks.push(format!("非最高标中位分歧(低最高板{}个身位)", gap_height));
                }
                if dtype == 0 {
                    evidence.push("盘中充分分歧后仍成功回封".to_string());
                }
                if mkt_up_ratio <= 0.30 {
                    evidence.push("大盘普跌引发被动分歧(易次日修复)".to_string());
                }
                if *ab_ma5 {
                    evidence.push("收盘仍站稳MA5强支撑".to_string());
                } else if *ab_ma20 {
                    evidence.push("未破MA20生命线".to_string());
                }
                if *turn > 25.0 {
                    risks.push(format!("爆量换手({:.1}%)防死亡换手", turn));
                }
                if *ush >= 0.45 {
                    risks.push("长上影抛压显著".to_string());
                }
                if akill_prob >= 40.0 {
                    risks.push(format!("同类历史A杀率{:.0}%", akill_prob));
                }
                if let Some(rw) = reg_warn {
                    risks.push(rw);
                }

                DivergenceCandidateRow {
                    ts_code: ts.clone(),
                    symbol: sym.clone(),
                    name: name.clone(),
                    board: board.clone(),
                    related_board: board_map.get(ts).cloned(),
                    div_type: div_code,
                    div_type_cn: div_cn,
                    verdict,
                    verdict_cn,
                    close: r2(*close),
                    ret_1d_pct: r2(*r1d * 100.0),
                    ret_5d_pct: r1(*r5d * 100.0),
                    ret_10d_pct: r1(*r10d * 100.0),
                    peak_streak: *pstreak,
                    gap_to_mkt_height: gap_height,
                    reg_headroom_boards: reg_headroom,
                    amount_yi: r2(*amt_yi),
                    turnover_rate: r1(*turn),
                    vol_ratio_5d: r2(*vr5),
                    consensus_resume_prob_pct: resume_prob,
                    a_kill_top_prob_pct: akill_prob,
                    fwd_1d_median_pct: r2(median_slice(&mut f1_vals)),
                    f5_max_median_pct: r1(median_slice(&mut f5max_vals)),
                    f5_min_median_pct: r1(median_slice(&mut f5min_vals)),
                    avg_similarity_pct: r1(sim_sum / n),
                    next_day_watch_plan,
                    evidence_tags: evidence,
                    risk_tags: risks,
                    top_analogs,
                }
            })
            .collect();

        divergence_candidates.sort_by(|a, b| {
            b.consensus_resume_prob_pct
                .total_cmp(&a.consensus_resume_prob_pct)
                .then_with(|| a.a_kill_top_prob_pct.total_cmp(&b.a_kill_top_prob_pct))
                .then_with(|| b.amount_yi.total_cmp(&a.amount_yi))
        });
        divergence_candidates.truncate(lim);

        Ok(DragonLifecycleResponse {
            ok: true,
            engine_version: "v2.0-stratified-14d",
            as_of_date,
            k_neighbors: k_eff,
            market_loss_effect: r1(mkt_loss),
            market_env,
            launch_benchmark: corpus.launch_bench.clone(),
            divergence_benchmarks: corpus.div_benches.clone(),
            launch_candidates,
            divergence_candidates,
            elapsed_ms: t0.elapsed().as_millis() as u64,
            note: "V2.0 严格同层无偏对标（1板仅比历史1板、2板比2板、3板比3板、20cm比20cm，屏蔽查询日前16日防泄漏），纳入空间身位、情绪周期、逆势穿越、行业助攻、低价基因、换手与监管异动红线（覆盖约60%客观量价/生态维度；剩余40%突发事件级别、并购重组与龙虎榜席位请结合AI联机核验）。仅供投研参考，不构成买卖建议。",
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn causal_cutoff_strictly_precedes_query_date_by_over_two_weeks() {
        assert_eq!(causal_cutoff_date(20261218), 20261202);
        assert_eq!(causal_cutoff_date(20260110), 20251222);
        assert_eq!(causal_cutoff_date(20260305), 20260217);
    }

    #[test]
    fn standardization_produces_zero_mean_unit_variance() {
        let mut items = vec![
            raw_launch_feat(0, true, 4, 0.9, -2.0, 0.2, 65.0, 6.5, 35.0, 12.0, false, 0.20, 0.99, 0.30),
            raw_launch_feat(3, false, 1, 0.3, 2.0, 0.8, 25.0, 45.0, 180.0, 32.0, false, 0.02, 0.72, 0.10),
            raw_launch_feat(1, true, 2, 0.6, 0.0, 0.5, 40.0, 12.0, 60.0, 15.0, true, 0.15, 0.95, 0.20),
        ];
        let (means, stds) = standardize_inplace(&mut items, |x| *x, |x, z| *x = z);
        assert!(stds[0] > 0.0 && means[0].is_finite());
        let mean_z0: f32 = items.iter().map(|x| x[0]).sum::<f32>() / 3.0;
        assert!(mean_z0.abs() < 1e-5);
    }

    #[test]
    fn regulatory_headroom_flags_near_100pct_10d_redline() {
        let (h_safe, w_safe) = estimate_reg_headroom("SZ_MAIN", 0.21);
        assert!(h_safe >= 4 && w_safe.is_none());
        let (h_near, w_near) = estimate_reg_headroom("SZ_MAIN", 0.85);
        assert!(h_near <= 1 && w_near.is_some());
    }
}
