use std::collections::{BTreeSet, HashMap};
use std::path::Path;

use serde::Serialize;

use crate::db::{open_readonly, table_exists};

#[derive(Debug, Clone, Serialize)]
pub struct AbsorptionPoint {
    pub trade_date: i32,
    pub absorption_ratio: f64,
    pub avg_pairwise_corr: f64,
}

#[derive(Debug, Clone, Serialize)]
pub struct BoardPairLink {
    pub board_a_id: String,
    pub board_a_name: String,
    pub board_b_id: String,
    pub board_b_name: String,
    pub corr: f64,
    pub relation: &'static str, // "RESONANCE" | "SEESAW"
}

#[derive(Debug, Clone, Serialize)]
pub struct MatrixBoardMeta {
    pub board_id: String,
    pub name: String,
    pub ret_5d_pct: f64,
    pub ret_20d_pct: f64,
}

#[derive(Debug, Clone, Serialize)]
pub struct BoardCohesionRow {
    pub board_id: String,
    pub name: String,
    pub board_type: String,
    pub member_count: usize,
    pub cohesion_score: f64, // 0..100
    pub same_dir_ratio_pct: f64,
    pub avg_member_corr: f64,
    pub board_ret_5d_pct: f64,
    pub pioneer_ts_code: Option<String>,
    pub pioneer_name: Option<String>,
    pub pioneer_lead_lag: Option<f64>,
}

#[derive(Debug, Clone, Serialize)]
pub struct LinkageResponse {
    pub ok: bool,
    pub as_of_date: i32,
    pub board_type: String,
    pub window_days: usize,
    pub ar_current: f64,
    pub ar_ma20: f64,
    pub ar_zscore: f64,
    pub avg_corr_current: f64,
    pub ar_regime: &'static str,
    pub ar_series: Vec<AbsorptionPoint>,
    pub matrix_boards: Vec<MatrixBoardMeta>,
    pub matrix_values: Vec<Vec<f64>>,
    pub resonance_pairs: Vec<BoardPairLink>,
    pub seesaw_pairs: Vec<BoardPairLink>,
    pub cohesion_ranking: Vec<BoardCohesionRow>,
    pub elapsed_ms: u64,
    pub note: &'static str,
}

#[derive(Debug, Clone)]
pub struct ArSnapshot {
    pub as_of_date: i32,
    pub ar_current: f64,
    pub ar_zscore: f64,
    pub avg_corr_current: f64,
    pub ar_regime: &'static str,
}

fn r2(v: f64) -> f64 {
    (v * 100.0).round() / 100.0
}

fn r3(v: f64) -> f64 {
    (v * 1000.0).round() / 1000.0
}

/// Classical Jacobi eigenvalue solver for real symmetric N×N matrices (N <= 50).
/// Returns eigenvalues sorted descending. Zero external crates needed, runs in <0.5ms.
pub(crate) fn jacobi_symmetric_eigenvalues(mut a: Vec<Vec<f64>>) -> Vec<f64> {
    let n = a.len();
    if n == 0 {
        return Vec::new();
    }
    if n == 1 {
        return vec![a[0][0]];
    }
    let max_sweeps = 60;
    for _ in 0..max_sweeps {
        let mut max_off = 0.0_f64;
        let mut p = 0usize;
        let mut q = 1usize;
        for i in 0..n {
            for j in (i + 1)..n {
                let v = a[i][j].abs();
                if v > max_off {
                    max_off = v;
                    p = i;
                    q = j;
                }
            }
        }
        if max_off < 1e-10 {
            break;
        }
        let app = a[p][p];
        let aqq = a[q][q];
        let apq = a[p][q];
        let tau = (aqq - app) / (2.0 * apq);
        let t = if tau >= 0.0 {
            1.0 / (tau + (1.0 + tau * tau).sqrt())
        } else {
            -1.0 / (-tau + (1.0 + tau * tau).sqrt())
        };
        let c = 1.0 / (1.0 + t * t).sqrt();
        let s = t * c;

        a[p][p] = app - t * apq;
        a[q][q] = aqq + t * apq;
        a[p][q] = 0.0;
        a[q][p] = 0.0;

        for r in 0..n {
            if r != p && r != q {
                let arp = a[r][p];
                let arq = a[r][q];
                let nrp = c * arp - s * arq;
                let nrq = s * arp + c * arq;
                a[r][p] = nrp;
                a[p][r] = nrp;
                a[r][q] = nrq;
                a[q][r] = nrq;
            }
        }
    }
    let mut eigs: Vec<f64> = (0..n).map(|i| a[i][i].max(0.0)).collect();
    eigs.sort_by(|x, y| y.total_cmp(x));
    eigs
}

/// Compute PCA Absorption Ratio (top `top_frac` eigenvectors explained variance share)
/// and average off-diagonal pairwise correlation for a `T × N` return matrix.
pub(crate) fn compute_absorption_and_avg_corr(returns_t_by_n: &[Vec<f64>], top_frac: f64) -> (f64, f64) {
    let t_len = returns_t_by_n.len();
    if t_len < 5 {
        return (0.0, 0.0);
    }
    let n = returns_t_by_n[0].len();
    if n < 3 {
        return (0.0, 0.0);
    }

    let mut means = vec![0.0_f64; n];
    for row in returns_t_by_n {
        for j in 0..n {
            means[j] += row[j];
        }
    }
    for m in &mut means {
        *m /= t_len as f64;
    }

    let mut cov = vec![vec![0.0_f64; n]; n];
    let denom = (t_len.saturating_sub(1)).max(1) as f64;
    for i in 0..n {
        for j in i..n {
            let mut acc = 0.0;
            for row in returns_t_by_n {
                acc += (row[i] - means[i]) * (row[j] - means[j]);
            }
            let val = acc / denom;
            cov[i][j] = val;
            cov[j][i] = val;
        }
    }

    // Average pairwise correlation
    let mut corr_sum = 0.0;
    let mut corr_cnt = 0usize;
    for i in 0..n {
        let si = cov[i][i].sqrt();
        for j in (i + 1)..n {
            let sj = cov[j][j].sqrt();
            if si > 1e-12 && sj > 1e-12 {
                corr_sum += (cov[i][j] / (si * sj)).clamp(-1.0, 1.0);
                corr_cnt += 1;
            }
        }
    }
    let avg_corr = if corr_cnt > 0 {
        corr_sum / (corr_cnt as f64)
    } else {
        0.0
    };

    let total_var: f64 = (0..n).map(|i| cov[i][i].max(0.0)).sum();
    if total_var <= 1e-12 {
        return (0.0, avg_corr);
    }

    let eigs = jacobi_symmetric_eigenvalues(cov);
    let k = ((n as f64) * top_frac).ceil().clamp(1.0, n as f64) as usize;
    let top_var: f64 = eigs.iter().take(k).sum();
    let ar = (top_var / total_var).clamp(0.0, 1.0);
    (ar, avg_corr)
}

fn pearson_vec(a: &[f64], b: &[f64]) -> f64 {
    let n = a.len();
    if n < 5 || n != b.len() {
        return 0.0;
    }
    let nf = n as f64;
    let ma = a.iter().sum::<f64>() / nf;
    let mb = b.iter().sum::<f64>() / nf;
    let mut saa = 0.0;
    let mut sbb = 0.0;
    let mut sab = 0.0;
    for i in 0..n {
        let da = a[i] - ma;
        let db = b[i] - mb;
        saa += da * da;
        sbb += db * db;
        sab += da * db;
    }
    if saa <= 1e-12 || sbb <= 1e-12 {
        0.0
    } else {
        (sab / (saa * sbb).sqrt()).clamp(-1.0, 1.0)
    }
}

pub fn compute_latest_ar_snapshot(db_path: &Path) -> Option<ArSnapshot> {
    let resp = query_sector_linkage(db_path, "industry", 20, true).ok()?;
    Some(ArSnapshot {
        as_of_date: resp.as_of_date,
        ar_current: resp.ar_current,
        ar_zscore: resp.ar_zscore,
        avg_corr_current: resp.avg_corr_current,
        ar_regime: resp.ar_regime,
    })
}

pub fn query_sector_linkage(
    db_path: &Path,
    board_type: &str,
    window: usize,
    ar_only: bool,
) -> Result<LinkageResponse, String> {
    let t0 = std::time::Instant::now();
    let con = open_readonly(db_path)?;
    let win = window.clamp(15, 60);
    let eff_type = match board_type.trim().to_lowercase().as_str() {
        "concept" => "concept",
        "style" => "style",
        _ => "industry",
    };

    let as_of_date: i32 = con
        .query_row("SELECT MAX(trade_date) FROM board_daily", [], |r| r.get(0))
        .map_err(|e| format!("board_daily max date failed: {e}"))?;

    // 1. Pick top 20 active industry boards (by recent amount) and use a 60d full-rank window (T=60 >= 3*N)
    // for systemic PCA Absorption Ratio (Kritzman 2010), avoiding T < N rank inflation.
    let ar_win = 60usize;
    let mut top_ind_stmt = con
        .prepare(
            "SELECT bf.board_id, COALESCE(bb.name, bf.board_id),
                    COALESCE(bf.ret_5d, 0.0), COALESCE(bf.ret_20d, 0.0)
             FROM board_factors_daily bf
             JOIN board_basic bb ON bb.board_id = bf.board_id
             WHERE bf.trade_date = ? AND bb.board_type = 'industry' AND COALESCE(bf.amount, 0) > 0
             ORDER BY bf.amount DESC
             LIMIT 20",
        )
        .map_err(|e| format!("top industry prepare failed: {e}"))?;
    let ar_boards: Vec<(String, String)> = top_ind_stmt
        .query_map([as_of_date], |r| Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?)))
        .map_err(|e| format!("top industry query failed: {e}"))?
        .flatten()
        .collect();

    // Load last 125 trading dates so 60d rolling AR produces ~60 full-rank points
    let mut ar_dates_stmt = con
        .prepare(
            "SELECT DISTINCT trade_date FROM board_daily
             WHERE trade_date <= ?
             ORDER BY trade_date DESC
             LIMIT 125",
        )
        .map_err(|e| format!("board dates prepare failed: {e}"))?;
    let mut dates: Vec<i32> = ar_dates_stmt
        .query_map([as_of_date], |r| r.get::<_, i32>(0))
        .map_err(|e| format!("board dates query failed: {e}"))?
        .flatten()
        .collect();
    dates.reverse();
    let min_date = dates.first().copied().unwrap_or(as_of_date);

    let ar_syms: Vec<String> = ar_boards
        .iter()
        .map(|(bid, _)| bid.split('.').next().unwrap_or(bid).to_string())
        .collect();
    let mut sym_close_map: HashMap<String, HashMap<i32, f64>> = HashMap::new();
    if !ar_syms.is_empty() {
        let in_list = ar_syms
            .iter()
            .map(|s| format!("'{}'", s.replace('\'', "")))
            .collect::<Vec<_>>()
            .join(",");
        let sql = format!(
            "SELECT symbol, trade_date, close FROM board_daily
             WHERE trade_date >= ? AND symbol IN ({in_list})"
        );
        let mut st = con.prepare(&sql).map_err(|e| format!("ar bars prepare failed: {e}"))?;
        let iter = st
            .query_map([min_date], |r| {
                Ok((r.get::<_, String>(0)?, r.get::<_, i32>(1)?, r.get::<_, f64>(2)?))
            })
            .map_err(|e| format!("ar bars query failed: {e}"))?;
        for row in iter.flatten() {
            sym_close_map.entry(row.0).or_default().insert(row.1, row.2);
        }
    }

    // Build T x N daily return matrix across valid boards
    let valid_ar_syms: Vec<String> = ar_syms
        .into_iter()
        .filter(|s| sym_close_map.get(s).map(|m| m.len() >= 60).unwrap_or(false))
        .collect();
    let n_ar = valid_ar_syms.len();
    let mut ret_dates: Vec<i32> = Vec::new();
    let mut ret_matrix: Vec<Vec<f64>> = Vec::new();
    if n_ar >= 5 && dates.len() >= win + 2 {
        for w_dt in dates.windows(2) {
            let (d0, d1) = (w_dt[0], w_dt[1]);
            let mut row = Vec::with_capacity(n_ar);
            let mut ok = true;
            for sym in &valid_ar_syms {
                let Some(mp) = sym_close_map.get(sym) else {
                    ok = false;
                    break;
                };
                match (mp.get(&d0), mp.get(&d1)) {
                    (Some(&c0), Some(&c1)) if c0 > 0.0 => row.push(c1 / c0 - 1.0),
                    _ => {
                        ok = false;
                        break;
                    }
                }
            }
            if ok {
                ret_dates.push(d1);
                ret_matrix.push(row);
            }
        }
    }

    // Rolling PCA Absorption Ratio series (up to last 60 trading days, full-rank 60d covariance over Top 20 industries)
    let mut ar_series: Vec<AbsorptionPoint> = Vec::new();
    if ret_matrix.len() >= ar_win {
        let start_t = ret_matrix.len().saturating_sub(60).max(ar_win);
        for t in start_t..=ret_matrix.len() {
            let slice = &ret_matrix[t - ar_win..t];
            let (ar, avg_c) = compute_absorption_and_avg_corr(slice, 0.20);
            ar_series.push(AbsorptionPoint {
                trade_date: ret_dates[t - 1],
                absorption_ratio: r3(ar),
                avg_pairwise_corr: r3(avg_c),
            });
        }
    }

    let ar_current = ar_series.last().map(|x| x.absorption_ratio).unwrap_or(0.0);
    let avg_corr_current = ar_series.last().map(|x| x.avg_pairwise_corr).unwrap_or(0.0);
    let ar_ma20 = if !ar_series.is_empty() {
        let sub = &ar_series[ar_series.len().saturating_sub(20)..];
        r3(sub.iter().map(|x| x.absorption_ratio).sum::<f64>() / (sub.len() as f64))
    } else {
        0.0
    };
    let ar_zscore = if ar_series.len() >= 10 {
        let vals: Vec<f64> = ar_series.iter().map(|x| x.absorption_ratio).collect();
        let mean = vals.iter().sum::<f64>() / (vals.len() as f64);
        let std = (vals.iter().map(|v| (v - mean).powi(2)).sum::<f64>() / (vals.len() as f64)).sqrt();
        if std > 1e-6 { r2((ar_current - mean) / std) } else { 0.0 }
    } else {
        0.0
    };

    let ar_regime = if ar_zscore >= 1.5 || ar_current >= 0.84 {
        "系统性高度抱团/齐跌风险"
    } else if ar_current >= 0.74 {
        "全市场强联动·一致化偏高"
    } else if ar_current <= 0.58 {
        "结构性分化·主线轮动健康"
    } else {
        "板块联动均衡"
    };

    if ar_only {
        return Ok(LinkageResponse {
            ok: true,
            as_of_date,
            board_type: eff_type.to_string(),
            window_days: win,
            ar_current,
            ar_ma20,
            ar_zscore,
            avg_corr_current,
            ar_regime,
            ar_series,
            matrix_boards: Vec::new(),
            matrix_values: Vec::new(),
            resonance_pairs: Vec::new(),
            seesaw_pairs: Vec::new(),
            cohesion_ranking: Vec::new(),
            elapsed_ms: t0.elapsed().as_millis() as u64,
            note: "",
        });
    }

    // 2. Cross-Sector Correlation Heatmap Matrix (Top 16 active boards of requested board_type)
    let mut mat_stmt = con
        .prepare(
            "SELECT bf.board_id, COALESCE(bb.name, bf.board_id),
                    COALESCE(bf.ret_5d, 0.0), COALESCE(bf.ret_20d, 0.0)
             FROM board_factors_daily bf
             JOIN board_basic bb ON bb.board_id = bf.board_id
             WHERE bf.trade_date = ? AND bb.board_type = ? AND COALESCE(bf.amount, 0) > 0
             ORDER BY bf.amount DESC
             LIMIT 16",
        )
        .map_err(|e| format!("matrix boards prepare failed: {e}"))?;
    let mat_boards_raw: Vec<MatrixBoardMeta> = mat_stmt
        .query_map(duckdb::params![as_of_date, eff_type], |r| {
            Ok(MatrixBoardMeta {
                board_id: r.get(0)?,
                name: r.get(1)?,
                ret_5d_pct: r2(r.get::<_, f64>(2)? * 100.0),
                ret_20d_pct: r2(r.get::<_, f64>(3)? * 100.0),
            })
        })
        .map_err(|e| format!("matrix boards query failed: {e}"))?
        .flatten()
        .collect();

    let mat_syms: Vec<String> = mat_boards_raw
        .iter()
        .map(|b| b.board_id.split('.').next().unwrap_or(&b.board_id).to_string())
        .collect();
    let mat_start_date = dates[dates.len().saturating_sub(win + 2)];
    let mut mat_close: HashMap<String, HashMap<i32, f64>> = HashMap::new();
    if !mat_syms.is_empty() {
        let in_list = mat_syms
            .iter()
            .map(|s| format!("'{}'", s.replace('\'', "")))
            .collect::<Vec<_>>()
            .join(",");
        let sql = format!(
            "SELECT symbol, trade_date, close FROM board_daily
             WHERE trade_date >= ? AND symbol IN ({in_list})"
        );
        let mut st = con.prepare(&sql).map_err(|e| format!("mat bars prepare failed: {e}"))?;
        let iter = st
            .query_map([mat_start_date], |r| {
                Ok((r.get::<_, String>(0)?, r.get::<_, i32>(1)?, r.get::<_, f64>(2)?))
            })
            .map_err(|e| format!("mat bars query failed: {e}"))?;
        for row in iter.flatten() {
            mat_close.entry(row.0).or_default().insert(row.1, row.2);
        }
    }

    let mat_dates = &dates[dates.len().saturating_sub(win + 1)..];
    let mut mat_ret_series: Vec<Vec<f64>> = Vec::with_capacity(mat_boards_raw.len());
    for sym in &mat_syms {
        let mp = mat_close.get(sym);
        let mut rs = Vec::with_capacity(win);
        for w_dt in mat_dates.windows(2) {
            let val = mp
                .and_then(|m| match (m.get(&w_dt[0]), m.get(&w_dt[1])) {
                    (Some(&c0), Some(&c1)) if c0 > 0.0 => Some(c1 / c0 - 1.0),
                    _ => None,
                })
                .unwrap_or(0.0);
            rs.push(val);
        }
        mat_ret_series.push(rs);
    }

    let m_len = mat_boards_raw.len();
    let mut matrix_values = vec![vec![1.0_f64; m_len]; m_len];
    let mut resonance_pairs: Vec<BoardPairLink> = Vec::new();
    let mut seesaw_pairs: Vec<BoardPairLink> = Vec::new();
    for i in 0..m_len {
        for j in (i + 1)..m_len {
            let c = r3(pearson_vec(&mat_ret_series[i], &mat_ret_series[j]));
            matrix_values[i][j] = c;
            matrix_values[j][i] = c;
            if c >= 0.72 {
                resonance_pairs.push(BoardPairLink {
                    board_a_id: mat_boards_raw[i].board_id.clone(),
                    board_a_name: mat_boards_raw[i].name.clone(),
                    board_b_id: mat_boards_raw[j].board_id.clone(),
                    board_b_name: mat_boards_raw[j].name.clone(),
                    corr: c,
                    relation: "RESONANCE",
                });
            } else if c <= -0.15 {
                seesaw_pairs.push(BoardPairLink {
                    board_a_id: mat_boards_raw[i].board_id.clone(),
                    board_a_name: mat_boards_raw[i].name.clone(),
                    board_b_id: mat_boards_raw[j].board_id.clone(),
                    board_b_name: mat_boards_raw[j].name.clone(),
                    corr: c,
                    relation: "SEESAW",
                });
            }
        }
    }
    resonance_pairs.sort_by(|a, b| b.corr.total_cmp(&a.corr));
    resonance_pairs.truncate(10);
    seesaw_pairs.sort_by(|a, b| a.corr.total_cmp(&b.corr));
    seesaw_pairs.truncate(8);

    // 3. Intra-Sector Cohesion & Pioneer Lead-Lag for those Top 16 boards (last 12 trading days)
    let mut cohesion_ranking: Vec<BoardCohesionRow> = Vec::new();
    if table_exists(&con, "board_member_snapshot") && !mat_boards_raw.is_empty() {
        let board_ids_in = mat_boards_raw
            .iter()
            .map(|b| format!("'{}'", b.board_id.replace('\'', "")))
            .collect::<Vec<_>>()
            .join(",");
        let mem_sql = format!(
            "WITH ls AS (SELECT MAX(snapshot_date) AS dt FROM board_member_snapshot)
             SELECT bm.board_id, bm.ts_code, COALESCE(sb.name, bm.ts_code)
             FROM board_member_snapshot bm
             JOIN ls ON bm.snapshot_date = ls.dt
             LEFT JOIN stock_basic sb ON sb.ts_code = bm.ts_code
             WHERE bm.board_id IN ({board_ids_in})"
        );
        let mut board_members: HashMap<String, Vec<(String, String)>> = HashMap::new();
        let mut all_ts: BTreeSet<String> = BTreeSet::new();
        if let Ok(mut ms) = con.prepare(&mem_sql) {
            if let Ok(iter) = ms.query_map([], |r| {
                Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?, r.get::<_, String>(2)?))
            }) {
                for (bid, ts, nm) in iter.flatten() {
                    all_ts.insert(ts.clone());
                    board_members.entry(bid).or_default().push((ts, nm));
                }
            }
        }

        let coh_dates = &dates[dates.len().saturating_sub(13)..];
        let coh_min_dt = coh_dates.first().copied().unwrap_or(as_of_date);
        let mut stock_ret_map: HashMap<String, HashMap<i32, f64>> = HashMap::new();
        if !all_ts.is_empty() {
            let ts_vec: Vec<String> = all_ts.into_iter().collect();
            for chunk in ts_vec.chunks(400) {
                let ts_in = chunk
                    .iter()
                    .map(|s| format!("'{}'", s.replace('\'', "")))
                    .collect::<Vec<_>>()
                    .join(",");
                let r_sql = format!(
                    "SELECT ts_code, trade_date, ret_1d FROM stock_factors_daily
                     WHERE trade_date >= ? AND ts_code IN ({ts_in}) AND ret_1d IS NOT NULL"
                );
                if let Ok(mut rs) = con.prepare(&r_sql) {
                    if let Ok(iter) = rs.query_map([coh_min_dt], |r| {
                        Ok((r.get::<_, String>(0)?, r.get::<_, i32>(1)?, r.get::<_, f64>(2)?))
                    }) {
                        for (ts, dt, ret) in iter.flatten() {
                            stock_ret_map.entry(ts).or_default().insert(dt, ret);
                        }
                    }
                }
            }
        }

        let recent_days = &coh_dates[1..]; // aligned with board returns
        for (bi, bmeta) in mat_boards_raw.iter().enumerate() {
            let Some(mems) = board_members.get(&bmeta.board_id) else {
                continue;
            };
            if mems.len() < 3 {
                continue;
            }
            let b_sym = &mat_syms[bi];
            let Some(b_close_mp) = mat_close.get(b_sym) else {
                continue;
            };
            let mut b_rets_recent: Vec<(i32, f64)> = Vec::new();
            for w_dt in coh_dates.windows(2) {
                if let (Some(&c0), Some(&c1)) = (b_close_mp.get(&w_dt[0]), b_close_mp.get(&w_dt[1])) {
                    if c0 > 0.0 {
                        b_rets_recent.push((w_dt[1], c1 / c0 - 1.0));
                    }
                }
            }
            if b_rets_recent.len() < 6 {
                continue;
            }

            let mut same_dir_hits = 0usize;
            let mut same_dir_total = 0usize;
            let mut corr_sum = 0.0;
            let mut corr_n = 0usize;
            let mut best_pioneer: Option<(String, String, f64)> = None;

            for (ts, nm) in mems {
                let Some(s_mp) = stock_ret_map.get(ts) else {
                    continue;
                };
                let mut sx = Vec::with_capacity(recent_days.len());
                let mut bx = Vec::with_capacity(recent_days.len());
                for &(dt, br) in &b_rets_recent {
                    if let Some(&sr) = s_mp.get(&dt) {
                        sx.push(sr);
                        bx.push(br);
                        same_dir_total += 1;
                        if (sr >= 0.0 && br >= 0.0) || (sr < 0.0 && br < 0.0) {
                            same_dir_hits += 1;
                        }
                    }
                }
                if sx.len() >= 6 {
                    let c = pearson_vec(&sx, &bx);
                    corr_sum += c;
                    corr_n += 1;
                    // Lead-Lag score = Corr(stock[t-1], board[t]) - Corr(stock[t], board[t-1])
                    let lead = pearson_vec(&sx[..sx.len() - 1], &bx[1..]);
                    let lag = pearson_vec(&sx[1..], &bx[..bx.len() - 1]);
                    let ll = lead - lag;
                    if c >= 0.35 && best_pioneer.as_ref().map_or(true, |bp| ll > bp.2) {
                        best_pioneer = Some((ts.clone(), nm.clone(), ll));
                    }
                }
            }

            if corr_n >= 3 && same_dir_total > 0 {
                let same_dir_pct = (same_dir_hits as f64) / (same_dir_total as f64) * 100.0;
                let avg_mc = corr_sum / (corr_n as f64);
                // Composite cohesion index 0..100
                let cohesion_score = (same_dir_pct * 0.5 + avg_mc.max(0.0) * 100.0 * 0.5).clamp(0.0, 100.0);
                cohesion_ranking.push(BoardCohesionRow {
                    board_id: bmeta.board_id.clone(),
                    name: bmeta.name.clone(),
                    board_type: eff_type.to_string(),
                    member_count: corr_n,
                    cohesion_score: r2(cohesion_score),
                    same_dir_ratio_pct: r2(same_dir_pct),
                    avg_member_corr: r3(avg_mc),
                    board_ret_5d_pct: bmeta.ret_5d_pct,
                    pioneer_ts_code: best_pioneer.as_ref().map(|x| x.0.clone()),
                    pioneer_name: best_pioneer.as_ref().map(|x| x.1.clone()),
                    pioneer_lead_lag: best_pioneer.as_ref().map(|x| r3(x.2)),
                });
            }
        }
        cohesion_ranking.sort_by(|a, b| b.cohesion_score.total_cmp(&a.cohesion_score));
    }

    Ok(LinkageResponse {
        ok: true,
        as_of_date,
        board_type: eff_type.to_string(),
        window_days: win,
        ar_current,
        ar_ma20,
        ar_zscore,
        avg_corr_current,
        ar_regime,
        ar_series,
        matrix_boards: mat_boards_raw,
        matrix_values,
        resonance_pairs,
        seesaw_pairs,
        cohesion_ranking,
        elapsed_ms: t0.elapsed().as_millis() as u64,
        note: "基于纯Rust雅可比特征值分解计算全市场Top30活跃行业PCA吸收比例(AR，前20%主成分方差占比)，AR陡升(>1.5σ)提示板块同质化抱团/齐跌风险；跨板块相关矩阵与板块内部凝聚度均采用滚动真实日线收益，零未来数据。",
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn jacobi_pca_absorption_ratio_separates_collinear_vs_independent() {
        // 1. Perfectly collinear 5-sector returns -> AR should be ~1.0, avg_corr ~1.0
        let mut col_ret = Vec::new();
        for t in 0..30 {
            let base = ((t as f64) * 0.4).sin() * 0.02;
            col_ret.push(vec![base, base * 1.1, base * 0.9, base * 1.3, base * 0.8]);
        }
        let (ar_hi, corr_hi) = compute_absorption_and_avg_corr(&col_ret, 0.20);
        assert!(ar_hi > 0.99, "collinear AR expected ~1.0, got {ar_hi}");
        assert!(corr_hi > 0.99, "collinear avg_corr expected ~1.0, got {corr_hi}");

        // 2. Orthogonal 5-sector returns -> AR (top 1 of 5) should be ~0.20..0.35
        let mut orth_ret = Vec::new();
        for t in 0..40 {
            let tf = t as f64;
            orth_ret.push(vec![
                (tf * 0.5).sin() * 0.02,
                (tf * 1.1).cos() * 0.02,
                (tf * 1.7).sin() * 0.02,
                (tf * 2.3).cos() * 0.02,
                (tf * 3.1).sin() * 0.02,
            ]);
        }
        let (ar_lo, corr_lo) = compute_absorption_and_avg_corr(&orth_ret, 0.20);
        assert!(ar_lo < 0.40, "orthogonal AR expected <0.40, got {ar_lo}");
        assert!(corr_lo.abs() < 0.25, "orthogonal corr expected near 0, got {corr_lo}");
    }
}
