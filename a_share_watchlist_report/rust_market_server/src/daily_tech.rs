use std::collections::HashMap;

use serde::Serialize;

#[derive(Debug, Clone)]
pub struct RawDailyBar {
    pub trade_date: i32,
    pub open: f64,
    pub high: f64,
    pub low: f64,
    pub close: f64,
    pub amount: f64,
    pub volume: i64,
    pub ret_1d: Option<f64>,
    pub ret_5d: Option<f64>,
    pub ret_20d: Option<f64>,
    pub turnover_rate: Option<f64>,
    pub float_mv: Option<f64>,
    pub drawdown_from_20d_high: Option<f64>,
    pub vol_ratio_5d: Option<f64>,
    pub streak_limit_up: i32,
    pub is_limit_up: bool,
    pub is_limit_down: bool,
    pub breakout_20d: bool,
}

#[derive(Debug, Clone, Serialize)]
pub struct EnrichedDailyBar {
    pub trade_date: i32,
    pub open: f64,
    pub high: f64,
    pub low: f64,
    pub close: f64,
    pub amount: f64,
    pub volume: i64,
    pub ret_1d: Option<f64>,
    pub ret_5d: Option<f64>,
    pub ret_20d: Option<f64>,
    pub ma5: Option<f64>,
    pub ma10: Option<f64>,
    pub ma20: Option<f64>,
    pub ma60: Option<f64>,
    pub boll_mid: Option<f64>,
    pub boll_upper: Option<f64>,
    pub boll_lower: Option<f64>,
    pub macd_dif: Option<f64>,
    pub macd_dea: Option<f64>,
    pub macd_hist: Option<f64>,
    pub kdj_k: Option<f64>,
    pub kdj_d: Option<f64>,
    pub kdj_j: Option<f64>,
    pub rsi_6: Option<f64>,
    pub rsi_12: Option<f64>,
    pub rsi_24: Option<f64>,
    pub vol_ma5: Option<f64>,
    pub vol_ma20: Option<f64>,
    pub turnover_rate: Option<f64>,
    pub float_mv: Option<f64>,
    pub drawdown_from_20d_high: Option<f64>,
    pub vol_ratio_5d: Option<f64>,
    pub streak_limit_up: i32,
    pub is_limit_up: bool,
    pub is_limit_down: bool,
    pub is_one_word_ld: bool,
    pub breakout_20d: bool,
}

#[derive(Debug, Clone, Serialize)]
pub struct CyqBin {
    pub price: f64,
    pub weight_pct: f64,
    pub is_profit: bool,
}

#[derive(Debug, Clone, Serialize)]
pub struct CyqSummary {
    pub lookback_bars: usize,
    pub winner_ratio_pct: f64,
    pub avg_cost: f64,
    pub price_vs_avg_cost_pct: f64,
    pub poc_price: f64,
    pub upper_resistance_peak: Option<f64>,
    pub cost_90_low: f64,
    pub cost_90_high: f64,
    pub conc_90_pct: f64,
    pub cost_70_low: f64,
    pub cost_70_high: f64,
    pub conc_70_pct: f64,
    pub bins: Vec<CyqBin>,
    pub diagnosis: Vec<String>,
}

fn r2(v: f64) -> f64 {
    (v * 100.0).round() / 100.0
}

fn r3(v: f64) -> f64 {
    (v * 1000.0).round() / 1000.0
}

fn calc_sma(vals: &[f64], period: usize) -> Vec<Option<f64>> {
    let n = vals.len();
    let mut out = vec![None; n];
    if period == 0 || n < period {
        return out;
    }
    let mut sum = 0.0;
    for i in 0..n {
        sum += vals[i];
        if i >= period {
            sum -= vals[i - period];
        }
        if i + 1 >= period {
            out[i] = Some(r3(sum / (period as f64)));
        }
    }
    out
}

fn calc_ema(vals: &[f64], period: usize) -> Vec<f64> {
    let n = vals.len();
    if n == 0 {
        return Vec::new();
    }
    let alpha = 2.0 / ((period as f64) + 1.0);
    let mut out = Vec::with_capacity(n);
    let mut prev = vals[0];
    out.push(prev);
    for &v in &vals[1..] {
        prev = alpha * v + (1.0 - alpha) * prev;
        out.push(prev);
    }
    out
}

fn calc_rsi(closes: &[f64], period: usize) -> Vec<Option<f64>> {
    let n = closes.len();
    let mut out = vec![None; n];
    if n <= period {
        return out;
    }
    let mut avg_gain = 0.0;
    let mut avg_loss = 0.0;
    for i in 1..=period {
        let diff = closes[i] - closes[i - 1];
        if diff > 0.0 {
            avg_gain += diff;
        } else {
            avg_loss += -diff;
        }
    }
    avg_gain /= period as f64;
    avg_loss /= period as f64;
    let rsi_val = |g: f64, l: f64| -> f64 {
        if l <= 1e-12 {
            if g <= 1e-12 { 50.0 } else { 100.0 }
        } else {
            100.0 - 100.0 / (1.0 + g / l)
        }
    };
    out[period] = Some(r2(rsi_val(avg_gain, avg_loss)));
    let pf = period as f64;
    for i in (period + 1)..n {
        let diff = closes[i] - closes[i - 1];
        let g = if diff > 0.0 { diff } else { 0.0 };
        let l = if diff < 0.0 { -diff } else { 0.0 };
        avg_gain = (avg_gain * (pf - 1.0) + g) / pf;
        avg_loss = (avg_loss * (pf - 1.0) + l) / pf;
        out[i] = Some(r2(rsi_val(avg_gain, avg_loss)));
    }
    out
}

pub fn compute_daily_technicals_and_cyq(
    raw: &[RawDailyBar],
    return_limit: usize,
) -> (Vec<EnrichedDailyBar>, Option<CyqSummary>) {
    let n = raw.len();
    if n == 0 {
        return (Vec::new(), None);
    }

    let closes: Vec<f64> = raw.iter().map(|b| b.close).collect();
    let vols: Vec<f64> = raw.iter().map(|b| b.volume as f64).collect();

    let ma5 = calc_sma(&closes, 5);
    let ma10 = calc_sma(&closes, 10);
    let ma20 = calc_sma(&closes, 20);
    let ma60 = calc_sma(&closes, 60);
    let vol_ma5 = calc_sma(&vols, 5);
    let vol_ma20 = calc_sma(&vols, 20);

    // BOLL(20, 2)
    let mut boll_upper = vec![None; n];
    let mut boll_lower = vec![None; n];
    for i in 19..n {
        if let Some(mid) = ma20[i] {
            let var = closes[i + 1 - 20..=i]
                .iter()
                .map(|&c| (c - mid).powi(2))
                .sum::<f64>()
                / 20.0;
            let sd = var.sqrt();
            boll_upper[i] = Some(r3(mid + 2.0 * sd));
            boll_lower[i] = Some(r3((mid - 2.0 * sd).max(0.01)));
        }
    }

    // MACD(12, 26, 9)
    let ema12 = calc_ema(&closes, 12);
    let ema26 = calc_ema(&closes, 26);
    let dif_vec: Vec<f64> = ema12.iter().zip(ema26.iter()).map(|(a, b)| a - b).collect();
    let dea_vec = calc_ema(&dif_vec, 9);

    // KDJ(9, 3, 3)
    let mut kdj_k = vec![None; n];
    let mut kdj_d = vec![None; n];
    let mut kdj_j = vec![None; n];
    let mut k_val = 50.0;
    let mut d_val = 50.0;
    for i in 0..n {
        let start = i.saturating_sub(8);
        let mut hh = f64::NEG_INFINITY;
        let mut ll = f64::INFINITY;
        for b in &raw[start..=i] {
            if b.high > hh {
                hh = b.high;
            }
            if b.low < ll {
                ll = b.low;
            }
        }
        let rsv = if (hh - ll) > 1e-9 {
            (raw[i].close - ll) / (hh - ll) * 100.0
        } else {
            50.0
        };
        k_val = (2.0 / 3.0) * k_val + (1.0 / 3.0) * rsv;
        d_val = (2.0 / 3.0) * d_val + (1.0 / 3.0) * k_val;
        let j_val = 3.0 * k_val - 2.0 * d_val;
        if i >= 8 {
            kdj_k[i] = Some(r2(k_val));
            kdj_d[i] = Some(r2(d_val));
            kdj_j[i] = Some(r2(j_val));
        }
    }

    let rsi6 = calc_rsi(&closes, 6);
    let rsi12 = calc_rsi(&closes, 12);
    let rsi24 = calc_rsi(&closes, 24);

    let mut enriched = Vec::with_capacity(n);
    for i in 0..n {
        let b = &raw[i];
        let is_one_word_ld = b.is_limit_down && (b.high - b.low).abs() <= 1e-6;
        let (dif_o, dea_o, hist_o) = if i >= 25 {
            let dif = dif_vec[i];
            let dea = dea_vec[i];
            (Some(r3(dif)), Some(r3(dea)), Some(r3(2.0 * (dif - dea))))
        } else {
            (None, None, None)
        };
        enriched.push(EnrichedDailyBar {
            trade_date: b.trade_date,
            open: r3(b.open),
            high: r3(b.high),
            low: r3(b.low),
            close: r3(b.close),
            amount: b.amount,
            volume: b.volume,
            ret_1d: b.ret_1d,
            ret_5d: b.ret_5d,
            ret_20d: b.ret_20d,
            ma5: ma5[i],
            ma10: ma10[i],
            ma20: ma20[i],
            ma60: ma60[i],
            boll_mid: ma20[i],
            boll_upper: boll_upper[i],
            boll_lower: boll_lower[i],
            macd_dif: dif_o,
            macd_dea: dea_o,
            macd_hist: hist_o,
            kdj_k: kdj_k[i],
            kdj_d: kdj_d[i],
            kdj_j: kdj_j[i],
            rsi_6: rsi6[i],
            rsi_12: rsi12[i],
            rsi_24: rsi24[i],
            vol_ma5: vol_ma5[i],
            vol_ma20: vol_ma20[i],
            turnover_rate: b.turnover_rate,
            float_mv: b.float_mv,
            drawdown_from_20d_high: b.drawdown_from_20d_high,
            vol_ratio_5d: b.vol_ratio_5d,
            streak_limit_up: b.streak_limit_up,
            is_limit_up: b.is_limit_up,
            is_limit_down: b.is_limit_down,
            is_one_word_ld,
            breakout_20d: b.breakout_20d,
        });
    }

    let cyq = compute_cyq(raw, &enriched);
    let keep = return_limit.min(n);
    let sliced = enriched[n - keep..].to_vec();
    (sliced, cyq)
}

/// Triangular turnover-decay CYQ chip distribution across up to 160 recent trading days
fn compute_cyq(raw: &[RawDailyBar], enriched: &[EnrichedDailyBar]) -> Option<CyqSummary> {
    let n = raw.len();
    if n < 10 {
        return None;
    }
    let start = n.saturating_sub(160);
    let slice = &raw[start..];

    let mut min_p = f64::INFINITY;
    let mut max_p = f64::NEG_INFINITY;
    for b in slice {
        if b.low > 0.0 && b.low < min_p {
            min_p = b.low;
        }
        if b.high > max_p {
            max_p = b.high;
        }
    }
    if !min_p.is_finite() || !max_p.is_finite() || max_p <= min_p {
        return None;
    }

    let num_bins = 48usize;
    let step = (max_p - min_p) / ((num_bins - 1) as f64);
    let mut chip = vec![0.0_f64; num_bins];

    for b in slice {
        let tr = b
            .turnover_rate
            .map(|t| (t / 100.0).clamp(0.002, 0.95))
            .unwrap_or(0.02);
        // Decay existing chips
        let keep_ratio = 1.0 - tr;
        for c in &mut chip {
            *c *= keep_ratio;
        }
        // Triangular distribution across [b.low, b.high] centered at typical price
        let peak_p = (b.open + b.high + b.low + 2.0 * b.close) / 5.0;
        let lo_idx = (((b.low - min_p) / step).floor() as isize).clamp(0, (num_bins - 1) as isize) as usize;
        let hi_idx = (((b.high - min_p) / step).ceil() as isize).clamp(0, (num_bins - 1) as isize) as usize;

        let mut weights = Vec::with_capacity(hi_idx - lo_idx + 1);
        let mut w_sum = 0.0;
        let half_span = ((b.high - b.low) * 0.5).max(step);
        for k in lo_idx..=hi_idx {
            let px = min_p + (k as f64) * step;
            let dist = (px - peak_p).abs();
            let w = (1.0 - dist / (half_span * 1.5)).max(0.15);
            weights.push((k, w));
            w_sum += w;
        }
        if w_sum > 0.0 {
            for (k, w) in weights {
                chip[k] += tr * (w / w_sum);
            }
        }
    }

    let total_chip: f64 = chip.iter().sum();
    if total_chip <= 1e-12 {
        return None;
    }

    let last_close = raw[n - 1].close;
    let mut avg_cost = 0.0;
    let mut winner_chip = 0.0;
    let mut poc_idx = 0usize;
    let mut poc_val = -1.0_f64;

    let mut upper_peak_idx: Option<usize> = None;
    let mut upper_peak_val = -1.0_f64;

    let mut bins = Vec::with_capacity(num_bins);
    for (k, &c) in chip.iter().enumerate() {
        let px = min_p + (k as f64) * step;
        let w_norm = c / total_chip;
        avg_cost += px * w_norm;
        let is_profit = px <= last_close + 1e-9;
        if is_profit {
            winner_chip += w_norm;
        } else if px >= last_close * 1.02 && w_norm > upper_peak_val {
            upper_peak_val = w_norm;
            upper_peak_idx = Some(k);
        }
        if w_norm > poc_val {
            poc_val = w_norm;
            poc_idx = k;
        }
        bins.push(CyqBin {
            price: r2(px),
            weight_pct: r2(w_norm * 100.0),
            is_profit,
        });
    }

    let quantile_price = |q: f64| -> f64 {
        let mut acc = 0.0;
        for (k, &c) in chip.iter().enumerate() {
            acc += c / total_chip;
            if acc >= q {
                return min_p + (k as f64) * step;
            }
        }
        max_p
    };

    let p05 = quantile_price(0.05);
    let p95 = quantile_price(0.95);
    let p15 = quantile_price(0.15);
    let p85 = quantile_price(0.85);
    let conc_90 = if (p95 + p05) > 0.0 {
        (p95 - p05) / (p95 + p05) * 100.0
    } else {
        0.0
    };
    let conc_70 = if (p85 + p15) > 0.0 {
        (p85 - p15) / (p85 + p15) * 100.0
    } else {
        0.0
    };
    let poc_price = min_p + (poc_idx as f64) * step;
    let upper_resistance_peak = upper_peak_idx
        .filter(|_| upper_peak_val >= 0.025)
        .map(|k| r2(min_p + (k as f64) * step));
    let winner_pct = winner_chip * 100.0;
    let price_vs_avg_pct = if avg_cost > 0.0 {
        (last_close / avg_cost - 1.0) * 100.0
    } else {
        0.0
    };

    // Build concise objective daily diagnosis bullets
    let mut diagnosis = Vec::new();
    if winner_pct <= 10.0 {
        diagnosis.push(format!(
            "筹码获利盘极低（{:.1}%），近乎全员水下，均价成本 {:.2}（偏离 {:+.1}%）",
            winner_pct, avg_cost, price_vs_avg_pct
        ));
    } else if winner_pct >= 85.0 {
        diagnosis.push(format!(
            "筹码获利盘高企（{:.1}%），警惕获利回吐；均价成本 {:.2}（偏离 {:+.1}%）",
            winner_pct, avg_cost, price_vs_avg_pct
        ));
    } else {
        diagnosis.push(format!(
            "获利盘 {:.1}%，90% 筹码集中度 {:.1}%（主峰 {:.2}）",
            winner_pct, conc_90, poc_price
        ));
    }

    if let Some(res_p) = upper_resistance_peak {
        let gap = (res_p / last_close - 1.0) * 100.0;
        diagnosis.push(format!(
            "上方核心套牢峰位于 {:.2}（距现价 +{:.1}%），反抽易遇解套抛压",
            res_p, gap
        ));
    }

    if let Some(last_e) = enriched.last() {
        if let (Some(dif), Some(dea), Some(hist)) = (last_e.macd_dif, last_e.macd_dea, last_e.macd_hist) {
            let prev_hist = if enriched.len() >= 2 { enriched[enriched.len() - 2].macd_hist } else { None };
            let state = match prev_hist {
                Some(ph) if ph <= 0.0 && hist > 0.0 => "MACD 刚金叉转红",
                Some(ph) if ph >= 0.0 && hist < 0.0 => "MACD 刚死叉转绿",
                _ if dif > dea => "MACD 多头区间",
                _ => "MACD 空头区间",
            };
            diagnosis.push(format!("{state}（DIF={dif:.3}, DEA={dea:.3}, 柱={hist:+.3}）"));
        }
        if let (Some(bu), Some(bl)) = (last_e.boll_upper, last_e.boll_lower) {
            if last_e.close >= bu {
                diagnosis.push(format!("价格触及/突破 BOLL 上轨（{bu:.2}）"));
            } else if last_e.close <= bl {
                diagnosis.push(format!("价格跌穿 BOLL 下轨（{bl:.2}），短线处于统计学超跌区"));
            }
        }
        if let Some(r6) = last_e.rsi_6 {
            if r6 <= 20.0 {
                diagnosis.push(format!("RSI(6)={r6:.1} 进入极端超卖区"));
            } else if r6 >= 80.0 {
                diagnosis.push(format!("RSI(6)={r6:.1} 进入极端超买区"));
            }
        }
    }

    Some(CyqSummary {
        lookback_bars: slice.len(),
        winner_ratio_pct: r2(winner_pct),
        avg_cost: r2(avg_cost),
        price_vs_avg_cost_pct: r2(price_vs_avg_pct),
        poc_price: r2(poc_price),
        upper_resistance_peak,
        cost_90_low: r2(p05),
        cost_90_high: r2(p95),
        conc_90_pct: r2(conc_90),
        cost_70_low: r2(p15),
        cost_70_high: r2(p85),
        conc_70_pct: r2(conc_70),
        bins,
        diagnosis,
    })
}

#[derive(Debug, Clone, Serialize)]
pub struct AlphaBetaMetrics {
    pub benchmark_code: String,
    pub benchmark_name: String,
    pub window_days: usize,
    pub sample_days: usize,
    pub alpha_ann_pct: f64,
    pub beta: f64,
    pub upside_beta: Option<f64>,
    pub downside_beta: Option<f64>,
    pub beta_asymmetry: Option<f64>,
    pub ivol_ann_pct: f64,
    pub info_ratio: Option<f64>,
    pub r_squared: f64,
    pub corr: f64,
    pub lead_lag_score: Option<f64>,
    pub style_label: &'static str,
}

#[derive(Debug, Clone, Serialize)]
pub struct DailySignalEvent {
    pub trade_date: i32,
    pub price: f64,
    pub code: &'static str,
    pub short_tag: &'static str,
    pub title: &'static str,
    /// "critical" | "warn" | "good" | "info"
    pub severity: &'static str,
    /// "DIVERGENCE" | "STRUCTURE" | "MARGIN"
    pub category: &'static str,
    pub detail: String,
}

fn ols_slope_intercept(xs: &[f64], ys: &[f64]) -> Option<(f64, f64, f64)> {
    let n = xs.len();
    if n < 5 || n != ys.len() {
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
    if sxx <= 1e-12 {
        return None;
    }
    let beta = sxy / sxx;
    let alpha = my - beta * mx;
    let corr = if syy > 1e-12 {
        (sxy / (sxx * syy).sqrt()).clamp(-1.0, 1.0)
    } else {
        0.0
    };
    Some((beta, alpha, corr))
}

fn pearson_slice(xs: &[f64], ys: &[f64]) -> Option<f64> {
    ols_slope_intercept(xs, ys).map(|(_, _, c)| c)
}

/// Rolling CAPM Alpha/Beta + Upside/Downside Beta + IVol + IR + Lead-Lag Attribution
pub fn compute_capm_alpha_beta(
    stock_rets: &[(i32, f64)],
    bench_rets: &HashMap<i32, f64>,
    benchmark_code: &str,
    benchmark_name: &str,
    window: usize,
) -> Option<AlphaBetaMetrics> {
    let mut aligned: Vec<(f64, f64)> = Vec::new();
    for &(dt, rs) in stock_rets {
        if rs.is_finite() {
            if let Some(&rm) = bench_rets.get(&dt) {
                if rm.is_finite() {
                    aligned.push((rm, rs));
                }
            }
        }
    }
    if aligned.len() < 20 {
        return None;
    }
    let start = aligned.len().saturating_sub(window);
    let sub = &aligned[start..];
    let sample_days = sub.len();
    let xs: Vec<f64> = sub.iter().map(|p| p.0).collect();
    let ys: Vec<f64> = sub.iter().map(|p| p.1).collect();

    let (beta, alpha_daily, corr) = ols_slope_intercept(&xs, &ys)?;
    let r_squared = corr * corr;

    // Residual standard deviation -> Annualized Idiosyncratic Volatility
    let resid_var = sub
        .iter()
        .map(|&(rm, rs)| {
            let eps = rs - (alpha_daily + beta * rm);
            eps * eps
        })
        .sum::<f64>()
        / ((sample_days.saturating_sub(2)).max(1) as f64);
    let ivol_daily = resid_var.sqrt();
    let ivol_ann = ivol_daily * (252.0_f64).sqrt();
    let alpha_ann = alpha_daily * 252.0;
    let info_ratio = if ivol_ann > 1e-6 {
        Some(r2(alpha_ann / ivol_ann))
    } else {
        None
    };

    // Upside Beta (bench > 0) & Downside Beta (bench < 0)
    let (up_x, up_y): (Vec<f64>, Vec<f64>) = sub.iter().copied().filter(|&(rm, _)| rm > 0.0).unzip();
    let (dn_x, dn_y): (Vec<f64>, Vec<f64>) = sub.iter().copied().filter(|&(rm, _)| rm < 0.0).unzip();
    let upside_beta = if up_x.len() >= 8 {
        ols_slope_intercept(&up_x, &up_y).map(|(b, _, _)| r2(b))
    } else {
        None
    };
    let downside_beta = if dn_x.len() >= 8 {
        ols_slope_intercept(&dn_x, &dn_y).map(|(b, _, _)| r2(b))
    } else {
        None
    };
    let beta_asymmetry = match (upside_beta, downside_beta) {
        (Some(ub), Some(db)) => Some(r2(ub - db)),
        _ => None,
    };

    // Lead-Lag score: Corr(R_stock[t-1], R_bench[t]) - Corr(R_stock[t], R_bench[t-1])
    let lead_lag_score = if sample_days >= 15 {
        let lead = pearson_slice(&ys[..sample_days - 1], &xs[1..]);
        let lag = pearson_slice(&ys[1..], &xs[..sample_days - 1]);
        match (lead, lag) {
            (Some(a), Some(b)) => Some(r3(a - b)),
            _ => None,
        }
    } else {
        None
    };

    let alpha_ann_pct = r2(alpha_ann * 100.0);
    let beta_r = r2(beta);
    let style_label = if alpha_ann_pct >= 20.0 && beta_asymmetry.map(|a| a >= 0.2).unwrap_or(false) {
        "跟涨抗跌·强Alpha"
    } else if alpha_ann_pct >= 15.0 && r_squared < 0.25 {
        "独立主升·高Alpha"
    } else if beta_r >= 1.3 && alpha_ann_pct >= 0.0 {
        "高弹性Beta进攻"
    } else if beta_asymmetry.map(|a| a <= -0.35).unwrap_or(false) && alpha_ann_pct < 0.0 {
        "跟跌不跟涨·弱势"
    } else if beta_r <= 0.7 {
        "低波防御/弱相关"
    } else if alpha_ann_pct <= -20.0 {
        "负Alpha弱于基准"
    } else {
        "均衡跟随基准"
    };

    Some(AlphaBetaMetrics {
        benchmark_code: benchmark_code.to_string(),
        benchmark_name: benchmark_name.to_string(),
        window_days: window,
        sample_days,
        alpha_ann_pct,
        beta: beta_r,
        upside_beta,
        downside_beta,
        beta_asymmetry,
        ivol_ann_pct: r2(ivol_ann * 100.0),
        info_ratio,
        r_squared: r3(r_squared),
        corr: r3(corr),
        lead_lag_score,
        style_label,
    })
}

/// Strictly non-repainting daily divergence & major structural signal detector.
/// Uses Left=5, Right=2 confirmed pivots: a pivot at index `p` is ONLY frozen once bar `p+2` has closed.
pub fn detect_daily_divergences_and_major_signals(
    bars: &[EnrichedDailyBar],
    cyq: Option<&CyqSummary>,
) -> Vec<DailySignalEvent> {
    let n = bars.len();
    if n < 25 {
        return Vec::new();
    }

    let left = 5usize;
    let right = 2usize;
    let mut peak_indices: Vec<usize> = Vec::new();
    let mut trough_indices: Vec<usize> = Vec::new();

    for i in left..(n - right) {
        let hi = bars[i].high;
        let lo = bars[i].low;
        let is_peak = (1..=left).all(|k| bars[i - k].high <= hi)
            && (1..=right).all(|k| bars[i + k].high < hi);
        let is_trough = (1..=left).all(|k| bars[i - k].low >= lo)
            && (1..=right).all(|k| bars[i + k].low > lo);
        if is_peak {
            peak_indices.push(i);
        }
        if is_trough {
            trough_indices.push(i);
        }
    }

    let mut events: Vec<DailySignalEvent> = Vec::new();

    // 1. Non-repainting Bearish Divergences across confirmed Peaks (spacing 7..=50 bars)
    for w in peak_indices.windows(2) {
        let (p1, p2) = (w[0], w[1]);
        if p2 - p1 < 7 || p2 - p1 > 50 {
            continue;
        }
        let b1 = &bars[p1];
        let b2 = &bars[p2];
        if b2.high <= b1.high * 1.01 {
            continue;
        }
        let confirm_bar = &bars[p2 + right];
        let mut div_kinds: Vec<&str> = Vec::new();

        if let (Some(d1), Some(d2)) = (b1.macd_dif, b2.macd_dif) {
            if d1 > 0.0 && d2 < d1 * 0.92 {
                div_kinds.push("MACD顶背离");
            }
        }
        if let (Some(r1), Some(r2v)) = (b1.rsi_12, b2.rsi_12) {
            if r1 >= 62.0 && r2v < r1 - 3.5 {
                div_kinds.push("RSI顶背离");
            }
        }
        if let (Some(v1), Some(v2)) = (b1.vol_ma5, b2.vol_ma5) {
            if v1 > 0.0 && v2 < v1 * 0.78 {
                div_kinds.push("量价顶背离");
            }
        }
        if !div_kinds.is_empty() {
            let multi = div_kinds.len() >= 2;
            events.push(DailySignalEvent {
                trade_date: b2.trade_date,
                price: b2.high,
                code: if multi { "MULTI_BEAR_DIV" } else { "BEAR_DIV" },
                short_tag: if multi { "重顶背" } else { "顶背" },
                title: if multi { "多维共振顶背离警告" } else { "日线顶背离预警" },
                severity: if multi { "critical" } else { "warn" },
                category: "DIVERGENCE",
                detail: format!(
                    "波峰{}({:.2})→{}({:.2})新高但触发【{}】（于{}右窗确认，无未来函数）",
                    b1.trade_date,
                    b1.high,
                    b2.trade_date,
                    b2.high,
                    div_kinds.join("+"),
                    confirm_bar.trade_date
                ),
            });
        }
    }

    // 2. Non-repainting Bullish Divergences across confirmed Troughs
    for w in trough_indices.windows(2) {
        let (t1, t2) = (w[0], w[1]);
        if t2 - t1 < 7 || t2 - t1 > 50 {
            continue;
        }
        let b1 = &bars[t1];
        let b2 = &bars[t2];
        if b2.low >= b1.low * 0.99 {
            continue;
        }
        let confirm_bar = &bars[t2 + right];
        let mut div_kinds: Vec<&str> = Vec::new();

        if let (Some(d1), Some(d2)) = (b1.macd_dif, b2.macd_dif) {
            if d1 < 0.0 && d2 > d1 * 0.90 {
                div_kinds.push("MACD底背离");
            }
        }
        if let (Some(r1), Some(r2v)) = (b1.rsi_12, b2.rsi_12) {
            if r1 <= 38.0 && r2v > r1 + 3.5 {
                div_kinds.push("RSI底背离");
            }
        }
        if !div_kinds.is_empty() {
            let multi = div_kinds.len() >= 2;
            events.push(DailySignalEvent {
                trade_date: b2.trade_date,
                price: b2.low,
                code: if multi { "MULTI_BULL_DIV" } else { "BULL_DIV" },
                short_tag: if multi { "重底背" } else { "底背" },
                title: if multi { "多维共振底背离信号" } else { "日线底背离观察" },
                severity: "good",
                category: "DIVERGENCE",
                detail: format!(
                    "波谷{}({:.2})→{}({:.2})新低但触发【{}】（于{}右窗确认，无未来函数）",
                    b1.trade_date,
                    b1.low,
                    b2.trade_date,
                    b2.low,
                    div_kinds.join("+"),
                    confirm_bar.trade_date
                ),
            });
        }
    }

    // 3. Major Structural Signals on recent 25 bars (Climax Stall, Lifeline Break, Pocket Pivot)
    let scan_start = n.saturating_sub(25).max(11);
    let mut last_climax_idx: Option<usize> = None;
    let mut last_break_idx: Option<usize> = None;
    let mut last_pivot_idx: Option<usize> = None;

    for i in scan_start..n {
        let b = &bars[i];
        let prev = &bars[i - 1];
        let ret_d = b.ret_1d.unwrap_or_else(|| if prev.close > 0.0 { b.close / prev.close - 1.0 } else { 0.0 });
        let v_mult20 = b.vol_ma20.map(|vm| if vm > 0.0 { (b.volume as f64) / vm } else { 0.0 }).unwrap_or(0.0);

        // 3a. Climax Volume Stall / Distribution Top (天量滞涨)
        let upper_shadow_ratio = if b.high > b.low {
            (b.high - b.open.max(b.close)) / (b.high - b.low)
        } else {
            0.0
        };
        if b.ret_20d.unwrap_or(0.0) >= 0.22
            && v_mult20 >= 2.3
            && (b.close < b.open || upper_shadow_ratio >= 0.42)
            && !b.is_limit_up
            && last_climax_idx.map_or(true, |li| i - li >= 6)
        {
            last_climax_idx = Some(i);
            events.push(DailySignalEvent {
                trade_date: b.trade_date,
                price: b.high,
                code: "CLIMAX_STALL_TOP",
                short_tag: "天量",
                title: "高位天量滞涨/派发警告",
                severity: "critical",
                category: "STRUCTURE",
                detail: format!(
                    "20日已涨{:+.1}%，当日放量 {:.1}x(20日均量) 但收{}，警惕主力高位派发",
                    b.ret_20d.unwrap_or(0.0) * 100.0,
                    v_mult20,
                    if b.close < b.open { "巨量阴线" } else { "长上影滞涨" }
                ),
            });
        }

        // 3b. Lifeline Volume Breakdown (MA20 / MA60)
        let broke_ma20 = b.ma20.map(|m| prev.close >= m && b.close < m * 0.992).unwrap_or(false);
        let broke_ma60 = b.ma60.map(|m| prev.close >= m && b.close < m * 0.992).unwrap_or(false);
        if (broke_ma20 || broke_ma60)
            && ret_d <= -0.032
            && v_mult20 >= 1.35
            && last_break_idx.map_or(true, |li| i - li >= 6)
        {
            last_break_idx = Some(i);
            let line_lbl = if broke_ma60 { "MA60季线" } else { "MA20生命线" };
            events.push(DailySignalEvent {
                trade_date: b.trade_date,
                price: b.close,
                code: "LIFELINE_BREAK",
                short_tag: "破位",
                title: "放量跌破生命线警报",
                severity: if broke_ma60 { "critical" } else { "warn" },
                category: "STRUCTURE",
                detail: format!(
                    "单日大跌 {:+.2}%（量能 {:.1}x）放量跌破{}，短中期趋势走坏",
                    ret_d * 100.0,
                    v_mult20,
                    line_lbl
                ),
            });
        }

        // 3c. Pocket Pivot Launch (口袋支点放量启动)
        let max_dn_vol_10 = bars[i - 10..i]
            .iter()
            .filter(|x| x.close < x.open || x.ret_1d.unwrap_or(0.0) < 0.0)
            .map(|x| x.volume)
            .max()
            .unwrap_or(0);
        let above_ma10_20 = b.ma10.map(|m| b.close > m).unwrap_or(false)
            && b.ma20.map(|m| b.close > m).unwrap_or(false);
        let near_ma10 = b.ma10.map(|m| (b.low / m - 1.0).abs() <= 0.045 || prev.close <= m * 1.02).unwrap_or(false);
        if ret_d >= 0.028
            && above_ma10_20
            && near_ma10
            && max_dn_vol_10 > 0
            && b.volume > max_dn_vol_10
            && b.ret_20d.unwrap_or(0.0) <= 0.25
            && last_pivot_idx.map_or(true, |li| i - li >= 8)
        {
            last_pivot_idx = Some(i);
            events.push(DailySignalEvent {
                trade_date: b.trade_date,
                price: b.low,
                code: "POCKET_PIVOT_LAUNCH",
                short_tag: "支点",
                title: "口袋支点放量启动信号",
                severity: "good",
                category: "STRUCTURE",
                detail: format!(
                    "当日涨 {:+.2}% 站稳MA10/MA20，成交量超越近10日最大阴线量（{:.1}x20日均量）",
                    ret_d * 100.0,
                    v_mult20
                ),
            });
        }
    }

    // 4. Current CYQ extreme trap warning on latest bar
    if let Some(c) = cyq {
        if let Some(last) = bars.last() {
            if c.winner_ratio_pct <= 12.0 && c.price_vs_avg_cost_pct <= -10.0 {
                events.push(DailySignalEvent {
                    trade_date: last.trade_date,
                    price: last.close,
                    code: "CYQ_DEEP_WATER_TRAP",
                    short_tag: "深套",
                    title: "筹码全员深套警告",
                    severity: "warn",
                    category: "STRUCTURE",
                    detail: format!(
                        "获利盘仅 {:.1}%，现价低于平均成本 {:.2} 达 {:.1}%，反抽上方筹码峰抛压沉重",
                        c.winner_ratio_pct, c.avg_cost, c.price_vs_avg_cost_pct
                    ),
                });
            }
        }
    }

    events.sort_by_key(|e| e.trade_date);
    if events.len() > 14 {
        events = events[events.len() - 14..].to_vec();
    }
    events
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn cyq_and_indicators_produce_valid_ranges() {
        let mut bars = Vec::new();
        for i in 0..80 {
            let base = 10.0 + (i as f64) * 0.05;
            bars.push(RawDailyBar {
                trade_date: 20260101 + i,
                open: base - 0.1,
                high: base + 0.3,
                low: base - 0.3,
                close: base + 0.05,
                amount: 3e8,
                volume: 30_000_000,
                ret_1d: Some(0.005),
                ret_5d: Some(0.02),
                ret_20d: Some(0.08),
                turnover_rate: Some(4.5),
                float_mv: Some(8e9),
                drawdown_from_20d_high: Some(-0.01),
                vol_ratio_5d: Some(1.0),
                streak_limit_up: 0,
                is_limit_up: false,
                is_limit_down: false,
                breakout_20d: false,
            });
        }
        let (out, cyq) = compute_daily_technicals_and_cyq(&bars, 60);
        assert_eq!(out.len(), 60);
        let last = out.last().unwrap();
        assert!(last.ma60.is_some());
        assert!(last.boll_upper.is_some());
        assert!(last.macd_dif.is_some());
        assert!(last.kdj_k.is_some());
        assert!(last.rsi_6.is_some());

        let c = cyq.expect("cyq present");
        assert!(c.winner_ratio_pct >= 80.0 && c.winner_ratio_pct <= 100.0);
        let sum_w: f64 = c.bins.iter().map(|b| b.weight_pct).sum();
        assert!((sum_w - 100.0).abs() < 2.0);
        assert!(c.conc_90_pct > 0.0 && c.conc_90_pct < 50.0);
    }

    #[test]
    fn capm_alpha_beta_recovers_asymmetric_upside_downside_beta() {
        let mut stock_rets = Vec::new();
        let mut bench = HashMap::new();
        for i in 0..80 {
            let dt = 20260101 + i;
            let rm = if i % 2 == 0 {
                0.01 + ((i % 5) as f64) * 0.004
            } else {
                -0.01 - ((i % 5) as f64) * 0.004
            };
            // Synthetic asymmetric stock: 1.5x on up days, 0.5x on down days + 0.001 daily alpha
            let rs = if rm > 0.0 { 1.5 * rm + 0.001 } else { 0.5 * rm + 0.001 };
            bench.insert(dt, rm);
            stock_rets.push((dt, rs));
        }
        let ab = compute_capm_alpha_beta(&stock_rets, &bench, "000300.SH", "沪深300", 60)
            .expect("capm computed");
        assert!(ab.alpha_ann_pct > 15.0);
        assert!(ab.upside_beta.unwrap() > 1.4 && ab.upside_beta.unwrap() < 1.6);
        assert!(ab.downside_beta.unwrap() > 0.4 && ab.downside_beta.unwrap() < 0.6);
        assert!(ab.beta_asymmetry.unwrap() > 0.8);
    }
}
