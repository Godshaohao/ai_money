use std::collections::HashMap;
use std::path::Path;
use std::sync::{Arc, Mutex};

use rayon::prelude::*;
use serde::Serialize;

use crate::db::open_readonly;
use crate::intraday::resolve_tc_code;

const FEAT_DIM: usize = 7;
// Weights emphasizing multi-horizon return shape + drawdown + turnover + market sentiment regime
const FEAT_WEIGHTS: [f32; FEAT_DIM] = [1.4, 1.5, 1.3, 0.9, 1.2, 0.85, 1.0];

#[derive(Debug, Clone)]
struct AnalogRecord {
    stock_idx: u32,
    trade_date: i32,
    z_feats: [f32; FEAT_DIM],
    raw_ret_1d: f32,
    raw_ret_5d: f32,
    raw_ret_20d: f32,
    fwd_1d: f32,
    fwd_3d: f32,
    fwd_5d: f32,
}

struct AnalogIndex {
    db_latest_date: i32,
    stocks: Vec<(String, String)>, // (ts_code, name)
    means: [f32; FEAT_DIM],
    stds: [f32; FEAT_DIM],
    records: Vec<AnalogRecord>,
}

#[derive(Clone, Default)]
pub struct AnalogEngine {
    cache: Arc<Mutex<Option<Arc<AnalogIndex>>>>,
}

#[derive(Debug, Clone, Serialize)]
pub struct HorizonForecast {
    pub horizon_days: usize,
    pub sample_count: usize,
    pub win_rate_pct: f64,
    pub mean_ret_pct: f64,
    pub median_ret_pct: f64,
    pub p10_ret_pct: f64,
    pub p25_ret_pct: f64,
    pub p75_ret_pct: f64,
    pub p90_ret_pct: f64,
    pub big_gain_prob_pct: f64, // >= +7%
    pub big_loss_prob_pct: f64, // <= -7%
}

#[derive(Debug, Clone, Serialize)]
pub struct AnalogCaseRow {
    pub ts_code: String,
    pub name: String,
    pub trade_date: i32,
    pub similarity_pct: f64,
    pub ret_1d_pct: f64,
    pub ret_5d_pct: f64,
    pub ret_20d_pct: f64,
    pub fwd_1d_pct: f64,
    pub fwd_3d_pct: f64,
    pub fwd_5d_pct: f64,
}

#[derive(Debug, Clone, Serialize)]
pub struct AnalogForecastResponse {
    pub ok: bool,
    pub ts_code: String,
    pub name: String,
    pub as_of_date: i32,
    pub k_neighbors: usize,
    pub corpus_size: usize,
    pub avg_similarity_pct: f64,
    pub horizons: Vec<HorizonForecast>,
    pub top_cases: Vec<AnalogCaseRow>,
    pub elapsed_ms: u64,
    pub note: &'static str,
}

fn r2(v: f64) -> f64 {
    (v * 100.0).round() / 100.0
}

fn raw_to_feat(
    ret_1d: f64,
    ret_5d: f64,
    ret_20d: f64,
    vol_ratio_5d: f64,
    dd_20d: f64,
    turnover_rate: f64,
    mkt_loss: f64,
) -> [f32; FEAT_DIM] {
    [
        ret_1d.clamp(-0.22, 0.22) as f32,
        ret_5d.clamp(-0.50, 0.80) as f32,
        ret_20d.clamp(-0.60, 1.50) as f32,
        vol_ratio_5d.clamp(0.15, 12.0).ln() as f32,
        dd_20d.clamp(-0.60, 0.0) as f32,
        turnover_rate.clamp(0.1, 80.0).ln() as f32,
        (mkt_loss / 100.0).clamp(0.0, 1.0) as f32,
    ]
}

fn weighted_dist_sq(a: &[f32; FEAT_DIM], b: &[f32; FEAT_DIM]) -> f32 {
    let mut sum = 0.0_f32;
    for d in 0..FEAT_DIM {
        let diff = a[d] - b[d];
        sum += FEAT_WEIGHTS[d] * diff * diff;
    }
    sum
}

fn percentile_sorted(sorted: &[f64], p: f64) -> f64 {
    if sorted.is_empty() {
        return 0.0;
    }
    let idx = ((sorted.len() - 1) as f64) * p;
    let lo = idx.floor() as usize;
    let hi = idx.ceil() as usize;
    if lo == hi {
        sorted[lo]
    } else {
        let w = idx - (lo as f64);
        sorted[lo] * (1.0 - w) + sorted[hi] * w
    }
}

fn summarize_horizon(days: usize, rets: &[f64]) -> HorizonForecast {
    let n = rets.len();
    if n == 0 {
        return HorizonForecast {
            horizon_days: days,
            sample_count: 0,
            win_rate_pct: 50.0,
            mean_ret_pct: 0.0,
            median_ret_pct: 0.0,
            p10_ret_pct: 0.0,
            p25_ret_pct: 0.0,
            p75_ret_pct: 0.0,
            p90_ret_pct: 0.0,
            big_gain_prob_pct: 0.0,
            big_loss_prob_pct: 0.0,
        };
    }
    let mut sorted = rets.to_vec();
    sorted.sort_by(|a, b| a.total_cmp(b));
    let nf = n as f64;
    let wins = sorted.iter().filter(|&&v| v > 0.0).count();
    let big_gains = sorted.iter().filter(|&&v| v >= 0.07).count();
    let big_losses = sorted.iter().filter(|&&v| v <= -0.07).count();
    let mean = sorted.iter().sum::<f64>() / nf;

    HorizonForecast {
        horizon_days: days,
        sample_count: n,
        win_rate_pct: r2((wins as f64) / nf * 100.0),
        mean_ret_pct: r2(mean * 100.0),
        median_ret_pct: r2(percentile_sorted(&sorted, 0.50) * 100.0),
        p10_ret_pct: r2(percentile_sorted(&sorted, 0.10) * 100.0),
        p25_ret_pct: r2(percentile_sorted(&sorted, 0.25) * 100.0),
        p75_ret_pct: r2(percentile_sorted(&sorted, 0.75) * 100.0),
        p90_ret_pct: r2(percentile_sorted(&sorted, 0.90) * 100.0),
        big_gain_prob_pct: r2((big_gains as f64) / nf * 100.0),
        big_loss_prob_pct: r2((big_losses as f64) / nf * 100.0),
    }
}

fn build_index(db_path: &Path, latest_date: i32) -> Result<AnalogIndex, String> {
    let con = open_readonly(db_path)?;
    // Index last ~3 years of active non-ST A-share stock-days with verified forward T+1/T+3/T+5 split-adjusted returns
    let start_date = (latest_date / 10000 - 3) * 10000 + 101;
    let sql = "
        WITH base AS (
            SELECT sf.ts_code, sf.trade_date,
                   sf.ret_1d, sf.ret_5d, sf.ret_20d,
                   COALESCE(sf.vol_ratio_5d, 1.0) AS vol_ratio_5d,
                   COALESCE(sf.drawdown_from_20d_high, 0.0) AS dd_20d,
                   COALESCE(sf.turnover_rate, 2.0) AS turnover_rate,
                   sf.amount,
                   d.close * COALESCE(a.hfq_factor, 1.0) AS adj_c,
                   COALESCE(df.dragon_bearish_index, 40.0) AS mkt_loss
            FROM stock_factors_daily sf
            JOIN daily_bar d ON d.ts_code = sf.ts_code AND d.trade_date = sf.trade_date
            LEFT JOIN adj_factor a ON a.ts_code = sf.ts_code AND a.trade_date = sf.trade_date
            LEFT JOIN dragon_feedback_daily df ON df.trade_date = sf.trade_date
            WHERE sf.trade_date >= ?
        ),
        fwd AS (
            SELECT *,
                   LEAD(adj_c, 1) OVER (PARTITION BY ts_code ORDER BY trade_date) / NULLIF(adj_c, 0) - 1.0 AS fwd_1d,
                   LEAD(adj_c, 3) OVER (PARTITION BY ts_code ORDER BY trade_date) / NULLIF(adj_c, 0) - 1.0 AS fwd_3d,
                   LEAD(adj_c, 5) OVER (PARTITION BY ts_code ORDER BY trade_date) / NULLIF(adj_c, 0) - 1.0 AS fwd_5d
            FROM base
        )
        SELECT f.ts_code, COALESCE(sb.name, f.ts_code), f.trade_date,
               f.ret_1d, f.ret_5d, f.ret_20d, f.vol_ratio_5d, f.dd_20d, f.turnover_rate, f.mkt_loss,
               f.fwd_1d, f.fwd_3d, f.fwd_5d
        FROM fwd f
        JOIN stock_basic sb ON sb.ts_code = f.ts_code
        WHERE COALESCE(sb.is_st, FALSE) = FALSE
          AND f.amount >= 8e7
          AND f.ret_1d IS NOT NULL AND f.ret_5d IS NOT NULL AND f.ret_20d IS NOT NULL
          AND f.fwd_1d IS NOT NULL AND f.fwd_3d IS NOT NULL AND f.fwd_5d IS NOT NULL
          AND ABS(f.fwd_1d) < 0.25 AND ABS(f.fwd_5d) < 1.20
    ";

    let mut stmt = con
        .prepare(sql)
        .map_err(|e| format!("analog index prepare failed: {e}"))?;
    let mut stock_map: HashMap<String, u32> = HashMap::new();
    let mut stocks: Vec<(String, String)> = Vec::new();
    let mut raw_feats: Vec<[f32; FEAT_DIM]> = Vec::with_capacity(600_000);
    let mut meta_rows: Vec<(u32, i32, f32, f32, f32, f32, f32, f32)> = Vec::with_capacity(600_000);

    let iter = stmt
        .query_map([start_date], |r| {
            Ok((
                r.get::<_, String>(0)?,
                r.get::<_, String>(1)?,
                r.get::<_, i32>(2)?,
                r.get::<_, f64>(3)?,
                r.get::<_, f64>(4)?,
                r.get::<_, f64>(5)?,
                r.get::<_, f64>(6)?,
                r.get::<_, f64>(7)?,
                r.get::<_, f64>(8)?,
                r.get::<_, f64>(9)?,
                r.get::<_, f64>(10)?,
                r.get::<_, f64>(11)?,
                r.get::<_, f64>(12)?,
            ))
        })
        .map_err(|e| format!("analog index query failed: {e}"))?;

    for row in iter.flatten() {
        let (ts, nm, dt, r1, r5, r20, vr, dd, tr, ml, f1, f3, f5) = row;
        let s_idx = match stock_map.get(&ts) {
            Some(&idx) => idx,
            None => {
                let idx = stocks.len() as u32;
                stock_map.insert(ts.clone(), idx);
                stocks.push((ts, nm));
                idx
            }
        };
        raw_feats.push(raw_to_feat(r1, r5, r20, vr, dd, tr, ml));
        meta_rows.push((s_idx, dt, r1 as f32, r5 as f32, r20 as f32, f1 as f32, f3 as f32, f5 as f32));
    }

    let n = raw_feats.len();
    if n < 100 {
        return Err("历史样本不足，无法构建相似形态 K-NN 索引".to_string());
    }

    let mut sums = [0.0_f64; FEAT_DIM];
    for rf in &raw_feats {
        for d in 0..FEAT_DIM {
            sums[d] += rf[d] as f64;
        }
    }
    let mut means = [0.0_f32; FEAT_DIM];
    for d in 0..FEAT_DIM {
        means[d] = (sums[d] / (n as f64)) as f32;
    }
    let mut var_sums = [0.0_f64; FEAT_DIM];
    for rf in &raw_feats {
        for d in 0..FEAT_DIM {
            let diff = (rf[d] - means[d]) as f64;
            var_sums[d] += diff * diff;
        }
    }
    let mut stds = [1.0_f32; FEAT_DIM];
    for d in 0..FEAT_DIM {
        let sd = (var_sums[d] / (n as f64)).sqrt() as f32;
        stds[d] = if sd > 1e-6 { sd } else { 1.0 };
    }

    let mut records = Vec::with_capacity(n);
    for (rf, (s_idx, dt, r1, r5, r20, f1, f3, f5)) in raw_feats.into_iter().zip(meta_rows.into_iter()) {
        let mut z = [0.0_f32; FEAT_DIM];
        for d in 0..FEAT_DIM {
            z[d] = (rf[d] - means[d]) / stds[d];
        }
        records.push(AnalogRecord {
            stock_idx: s_idx,
            trade_date: dt,
            z_feats: z,
            raw_ret_1d: r1,
            raw_ret_5d: r5,
            raw_ret_20d: r20,
            fwd_1d: f1,
            fwd_3d: f3,
            fwd_5d: f5,
        });
    }

    Ok(AnalogIndex {
        db_latest_date: latest_date,
        stocks,
        means,
        stds,
        records,
    })
}

impl AnalogEngine {
    fn get_or_build(&self, db_path: &Path, latest_date: i32) -> Result<Arc<AnalogIndex>, String> {
        {
            let guard = self.cache.lock().unwrap_or_else(|e| e.into_inner());
            if let Some(ref idx) = *guard {
                if idx.db_latest_date == latest_date {
                    return Ok(idx.clone());
                }
            }
        }
        let built = Arc::new(build_index(db_path, latest_date)?);
        let mut guard = self.cache.lock().unwrap_or_else(|e| e.into_inner());
        *guard = Some(built.clone());
        Ok(built)
    }

    pub fn query_analog(
        &self,
        db_path: &Path,
        query: &str,
        k: usize,
    ) -> Result<AnalogForecastResponse, String> {
        let t0 = std::time::Instant::now();
        let (ts_code, _) = resolve_tc_code(db_path, query)?;
        let con = open_readonly(db_path)?;

        let latest_date: i32 = con
            .query_row("SELECT MAX(trade_date) FROM stock_factors_daily", [], |r| r.get(0))
            .map_err(|e| format!("max date failed: {e}"))?;

        let (stock_name, as_of_date, r1, r5, r20, vr, dd, tr, ml): (
            String,
            i32,
            f64,
            f64,
            f64,
            f64,
            f64,
            f64,
            f64,
        ) = con
            .query_row(
                "SELECT COALESCE(sb.name, sf.ts_code), sf.trade_date,
                        COALESCE(sf.ret_1d, 0.0), COALESCE(sf.ret_5d, 0.0), COALESCE(sf.ret_20d, 0.0),
                        COALESCE(sf.vol_ratio_5d, 1.0), COALESCE(sf.drawdown_from_20d_high, 0.0),
                        COALESCE(sf.turnover_rate, 2.0), COALESCE(df.dragon_bearish_index, 40.0)
                 FROM stock_factors_daily sf
                 JOIN stock_basic sb ON sb.ts_code = sf.ts_code
                 LEFT JOIN dragon_feedback_daily df ON df.trade_date = sf.trade_date
                 WHERE sf.ts_code = ?
                 ORDER BY sf.trade_date DESC
                 LIMIT 1",
                [&ts_code],
                |r| {
                    Ok((
                        r.get(0)?,
                        r.get(1)?,
                        r.get(2)?,
                        r.get(3)?,
                        r.get(4)?,
                        r.get(5)?,
                        r.get(6)?,
                        r.get(7)?,
                        r.get(8)?,
                    ))
                },
            )
            .map_err(|_| format!("未找到 {ts_code} 的因子记录"))?;
        drop(con);

        let idx = self.get_or_build(db_path, latest_date)?;
        let raw_q = raw_to_feat(r1, r5, r20, vr, dd, tr, ml);
        let mut z_q = [0.0_f32; FEAT_DIM];
        for d in 0..FEAT_DIM {
            z_q[d] = (raw_q[d] - idx.means[d]) / idx.stds[d];
        }

        let k_eff = k.clamp(20, 100);
        let q_stock_idx = idx
            .stocks
            .iter()
            .position(|(code, _)| code == &ts_code)
            .map(|p| p as u32);

        // Parallel chunk top-K scan via Rayon (~10ms across ~1M records!)
        let chunk_size = 32_768usize;
        let top_candidates: Vec<(f32, usize)> = idx
            .records
            .par_chunks(chunk_size)
            .enumerate()
            .map(|(c_idx, chunk)| {
                let base_offset = c_idx * chunk_size;
                let mut local: Vec<(f32, usize)> = Vec::with_capacity(k_eff + 1);
                let mut worst = f32::INFINITY;
                for (j, rec) in chunk.iter().enumerate() {
                    // Strictly causal: only historical dates before query date & exclude same stock within 20 days
                    if rec.trade_date >= as_of_date {
                        continue;
                    }
                    if q_stock_idx == Some(rec.stock_idx) && (as_of_date - rec.trade_date).abs() <= 30 {
                        continue;
                    }
                    let d2 = weighted_dist_sq(&z_q, &rec.z_feats);
                    if local.len() < k_eff || d2 < worst {
                        local.push((d2, base_offset + j));
                        if local.len() > k_eff * 2 {
                            local.sort_by(|a, b| a.0.total_cmp(&b.0));
                            local.truncate(k_eff);
                            worst = local.last().map(|x| x.0).unwrap_or(f32::INFINITY);
                        }
                    }
                }
                local.sort_by(|a, b| a.0.total_cmp(&b.0));
                local.truncate(k_eff);
                local
            })
            .reduce(
                || Vec::with_capacity(k_eff),
                |mut a, b| {
                    a.extend(b);
                    a.sort_by(|x, y| x.0.total_cmp(&y.0));
                    a.truncate(k_eff);
                    a
                },
            );

        let mut fwd1: Vec<f64> = Vec::with_capacity(top_candidates.len());
        let mut fwd3: Vec<f64> = Vec::with_capacity(top_candidates.len());
        let mut fwd5: Vec<f64> = Vec::with_capacity(top_candidates.len());
        let mut sim_sum = 0.0_f64;
        let mut top_cases: Vec<AnalogCaseRow> = Vec::with_capacity(8);

        for (rank, &(d2, rec_i)) in top_candidates.iter().enumerate() {
            let rec = &idx.records[rec_i];
            let dist = (d2.max(0.0) as f64).sqrt();
            let sim_pct = ((-dist * 0.28).exp() * 100.0).clamp(1.0, 99.9);
            sim_sum += sim_pct;
            fwd1.push(rec.fwd_1d as f64);
            fwd3.push(rec.fwd_3d as f64);
            fwd5.push(rec.fwd_5d as f64);
            if rank < 8 {
                let (ref c_ts, ref c_nm) = idx.stocks[rec.stock_idx as usize];
                top_cases.push(AnalogCaseRow {
                    ts_code: c_ts.clone(),
                    name: c_nm.clone(),
                    trade_date: rec.trade_date,
                    similarity_pct: r2(sim_pct),
                    ret_1d_pct: r2((rec.raw_ret_1d as f64) * 100.0),
                    ret_5d_pct: r2((rec.raw_ret_5d as f64) * 100.0),
                    ret_20d_pct: r2((rec.raw_ret_20d as f64) * 100.0),
                    fwd_1d_pct: r2((rec.fwd_1d as f64) * 100.0),
                    fwd_3d_pct: r2((rec.fwd_3d as f64) * 100.0),
                    fwd_5d_pct: r2((rec.fwd_5d as f64) * 100.0),
                });
            }
        }

        let avg_similarity_pct = if !top_candidates.is_empty() {
            r2(sim_sum / (top_candidates.len() as f64))
        } else {
            0.0
        };

        let horizons = vec![
            summarize_horizon(1, &fwd1),
            summarize_horizon(3, &fwd3),
            summarize_horizon(5, &fwd5),
        ];

        Ok(AnalogForecastResponse {
            ok: true,
            ts_code,
            name: stock_name,
            as_of_date,
            k_neighbors: top_candidates.len(),
            corpus_size: idx.records.len(),
            avg_similarity_pct,
            horizons,
            top_cases,
            elapsed_ms: t0.elapsed().as_millis() as u64,
            note: "基于纯Rust+Rayon在近3年全市场非ST活跃历史样本中按7维量价+亏钱效应状态向量检索Top K最相似历史案例（严格排除未来与同波段），统计真实后复权T+1/T+3/T+5收益分布；历史分布仅供概率参考，不构成收益保证。",
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn summarizes_empirical_fan_percentiles_and_tail_risks() {
        let rets = vec![-0.10, -0.08, -0.02, 0.01, 0.02, 0.03, 0.05, 0.08, 0.09, 0.12];
        let h = summarize_horizon(3, &rets);
        assert_eq!(h.sample_count, 10);
        assert!((h.win_rate_pct - 70.0).abs() < 0.1);
        assert!((h.big_gain_prob_pct - 30.0).abs() < 0.1);
        assert!((h.big_loss_prob_pct - 20.0).abs() < 0.1);
        assert!(h.p90_ret_pct > h.p75_ret_pct && h.p75_ret_pct > h.median_ret_pct);
        assert!(h.median_ret_pct > h.p25_ret_pct && h.p25_ret_pct > h.p10_ret_pct);
    }
}
