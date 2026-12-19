use std::path::Path;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use serde::Serialize;

use crate::db::open_readonly;
use crate::queries::{query_stock_daily_context_before, DailyContextLevels};

#[derive(Debug, Clone, Serialize)]
pub struct IntradayPoint {
    pub time: String,
    pub price: f64,
    pub avg_price: f64,
    pub vwap_upper_1: f64,
    pub vwap_lower_1: f64,
    pub vwap_upper_2: f64,
    pub vwap_lower_2: f64,
    pub volume_lots: i64,
    pub cum_volume_lots: i64,
    pub cum_amount: f64,
    pub cum_delta_lots: i64,
}

#[derive(Debug, Clone, Serialize)]
pub struct PriceVolBin {
    pub price: f64,
    pub vol_lots: i64,
    pub pct_of_total: f64,
    pub is_above_close: bool,
}

#[derive(Debug, Clone, Serialize)]
pub struct SessionSlice {
    pub name: &'static str,
    pub range: &'static str,
    pub ret_pct: Option<f64>,
    pub vol_share_pct: f64,
    pub end_vs_vwap_pct: Option<f64>,
    pub net_delta_lots: i64,
}

#[derive(Debug, Clone, Serialize)]
pub struct IntradayMarker {
    pub index: usize,
    pub time: String,
    pub price: f64,
    pub kind: &'static str, // "BULL_TRAP_SPIKE" | "WASHOUT_DIP" | "SUSPECT_WASH_VOL"
    pub short_tag: &'static str,
    pub detail: String,
    pub vol_mult: f64,
}

#[derive(Debug, Clone, Serialize)]
pub struct PatternTag {
    pub code: &'static str,
    pub label: String,
    pub tone: &'static str, // "bad" | "warn" | "good" | "info"
    pub reason: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct IntradayMicrostructure {
    pub smart_money_q: Option<f64>,
    pub smart_money_label: String,
    pub above_vwap_ratio_pct: f64,
    pub close_vs_vwap_pct: f64,
    pub max_up_dev_vwap_pct: f64,
    pub pullback_from_high_pct: f64,
    pub rebound_from_low_pct: f64,
    pub up_down_vol_ratio: Option<f64>,
    pub pv_corr: Option<f64>,
    pub morning_ret_pct: Option<f64>,
    pub afternoon_ret_pct: Option<f64>,
    pub apm_diff_pct: Option<f64>,
    pub avg_minute_vol_lots: f64,
    pub suspect_wash_count: usize,
    // Pro V2 additions: Intraday Volume Profile + 4-Session Breakdown + CVD + Slope ratio
    pub poc_price: f64,
    pub va70_low: f64,
    pub va70_high: f64,
    pub trapped_vol_ratio_pct: f64,
    pub volume_profile: Vec<PriceVolBin>,
    pub sessions: Vec<SessionSlice>,
    pub cvd_end_lots: i64,
    pub cvd_divergence: String,
    pub rally_drop_slope_ratio: Option<f64>,
    pub pattern_tags: Vec<PatternTag>,
    pub markers: Vec<IntradayMarker>,
    pub boundary_note: &'static str,
}

#[derive(Debug, Clone, Serialize)]
pub struct OrderLevel {
    pub price: f64,
    pub lots: i64,
}

#[derive(Debug, Clone, Serialize)]
pub struct OrderBookSnapshot {
    pub quote_time: String,
    pub bids: Vec<OrderLevel>,
    pub asks: Vec<OrderLevel>,
    pub bid_total_lots: i64,
    pub ask_total_lots: i64,
    pub order_imbalance_pct: Option<f64>,
    pub outer_lots: i64,
    pub inner_lots: i64,
    pub outer_ratio_pct: Option<f64>,
    pub limit_up_price: Option<f64>,
    pub limit_down_price: Option<f64>,
    pub seal_amount_yi: Option<f64>,
    pub seal_to_amount_pct: Option<f64>,
    pub turnover_pct: Option<f64>,
    pub vol_ratio: Option<f64>,
    pub float_mv_yi: Option<f64>,
}

#[derive(Debug, Clone, Serialize)]
pub struct StrategySignal {
    pub index: usize,
    pub time: String,
    pub price: f64,
    pub strategy_id: &'static str,
    pub strategy_name: &'static str,
    /// "LONG_WATCH" | "T0_BUY" | "T0_SELL" | "RISK_WATCH"
    pub direction: &'static str,
    pub short_tag: &'static str,
    pub reason: String,
    pub invalidation_price: Option<f64>,
    /// Post-hoc evaluation ONLY (never alters signal generation)
    pub eval_30m_pct: f64,
    pub mfe_pct: f64,
    pub eval_to_close_pct: f64,
    pub is_favorable_30m: bool,
    pub is_favorable_to_close: bool,
}

#[derive(Debug, Clone, Serialize)]
pub struct StrategySummary {
    pub orb_high: Option<f64>,
    pub orb_low: Option<f64>,
    pub orb_end_time: &'static str,
    pub long_signal_count: usize,
    pub short_signal_count: usize,
    pub favorable_count: usize,
    pub favorable_30m_count: usize,
    pub intraday_amp_pct: f64,
    pub t0_cost_threshold_pct: f64,
    pub t0_feasible: bool,
    pub simulated_t0_gross_pct: Option<f64>,
    pub simulated_t0_net_pct: Option<f64>,
    pub simulated_t0_pair_desc: Option<String>,
    pub signals: Vec<StrategySignal>,
    pub causal_note: &'static str,
}

#[derive(Debug, Clone, Serialize)]
pub struct RealtimeForecast {
    /// "STRONG_TREND_SURGE" | "HIGH_TIGHT_ACCUM" | "MEAN_REVERT_RANGE" | "DISTRIBUTION_FADE"
    pub intraday_regime: &'static str,
    pub intraday_regime_cn: &'static str,
    pub microprice: Option<f64>,
    pub microprice_bias_bps: Option<f64>,
    pub weighted_book_imbalance_pct: Option<f64>,
    pub prob_continue_up_pct: f64,
    pub prob_limit_up_pct: f64,
    pub prob_fade_risk_pct: f64,
    pub drivers: Vec<String>,
    pub forecast_note: &'static str,
}

#[derive(Debug, Clone, Serialize)]
pub struct IntradayResponse {
    pub ok: bool,
    pub source: &'static str,
    pub ts_code: String,
    pub tc_code: String,
    pub name: String,
    pub trade_date: String,
    pub is_trading_session: bool,
    pub price: f64,
    pub prev_close: f64,
    pub open: Option<f64>,
    pub high: Option<f64>,
    pub low: Option<f64>,
    pub pct_chg: f64,
    pub total_amount: Option<f64>,
    pub points: Vec<IntradayPoint>,
    pub microstructure: IntradayMicrostructure,
    pub order_book: Option<OrderBookSnapshot>,
    pub daily_levels: Option<DailyContextLevels>,
    pub strategy: StrategySummary,
    pub forecast: RealtimeForecast,
}

fn round_n(v: f64, digits: i32) -> f64 {
    let m = 10_f64.powi(digits);
    (v * m).round() / m
}

pub(crate) fn is_cn_trading_session_now() -> bool {
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs() as i64)
        .unwrap_or(0)
        + 8 * 3600;
    let days = secs.div_euclid(86400);
    let weekday = ((days + 3).rem_euclid(7)) + 1;
    if weekday >= 6 {
        return false;
    }
    let min_of_day = (secs.rem_euclid(86400)) / 60;
    (555..=695).contains(&min_of_day) || (775..=905).contains(&min_of_day)
}

fn pearson_corr(xs: &[f64], ys: &[f64]) -> Option<f64> {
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
    if sxx <= 1e-12 || syy <= 1e-12 {
        return None;
    }
    Some((sxy / (sxx * syy).sqrt()).clamp(-1.0, 1.0))
}

pub fn enrich_and_analyze_microstructure(
    points: &mut [IntradayPoint],
    prev_close: f64,
    is_index: bool,
) -> IntradayMicrostructure {
    const BOUNDARY_NOTE: &str =
        "基于 1 分钟分时（价/量/VWAP）计算：日内筹码峰 POC、VWAP±2σ通道、聪明钱比值 Q、CVD 代理与疑似巨量零波动均为客观代理特征，无法替代付费 Level-2 逐笔/十档撤单实锤，仅供复盘参考。";

    if points.is_empty() {
        return IntradayMicrostructure {
            smart_money_q: None,
            smart_money_label: "数据不足".to_string(),
            above_vwap_ratio_pct: 0.0,
            close_vs_vwap_pct: 0.0,
            max_up_dev_vwap_pct: 0.0,
            pullback_from_high_pct: 0.0,
            rebound_from_low_pct: 0.0,
            up_down_vol_ratio: None,
            pv_corr: None,
            morning_ret_pct: None,
            afternoon_ret_pct: None,
            apm_diff_pct: None,
            avg_minute_vol_lots: 0.0,
            suspect_wash_count: 0,
            poc_price: prev_close,
            va70_low: prev_close,
            va70_high: prev_close,
            trapped_vol_ratio_pct: 0.0,
            volume_profile: Vec::new(),
            sessions: Vec::new(),
            cvd_end_lots: 0,
            cvd_divergence: "样本不足".to_string(),
            rally_drop_slope_ratio: None,
            pattern_tags: Vec::new(),
            markers: Vec::new(),
            boundary_note: BOUNDARY_NOTE,
        };
    }

    let n = points.len();
    let base_prev = if prev_close > 0.0 { prev_close } else { points[0].price };

    // 1. Compute VWAP ±1σ/±2σ bands & cumulative signed volume (CVD proxy)
    let mut cum_v_f = 0.0_f64;
    let mut cum_pv_sq = 0.0_f64;
    let mut cum_delta: i64 = 0;

    let mut rets: Vec<f64> = Vec::with_capacity(n);
    let mut vols: Vec<f64> = Vec::with_capacity(n);
    let mut above_vwap_cnt = 0usize;
    let mut max_up_dev = f64::NEG_INFINITY;
    let mut day_high = f64::NEG_INFINITY;
    let mut day_low = f64::INFINITY;
    let mut up_vol_sum = 0.0;
    let mut up_cnt = 0usize;
    let mut down_vol_sum = 0.0;
    let mut down_cnt = 0usize;
    let mut up_ret_sum = 0.0;
    let mut down_ret_sum = 0.0;

    let mut cont_vol_sum = 0.0;
    let mut cont_vol_cnt = 0usize;
    let mut morning_end_price: Option<f64> = None;

    for i in 0..n {
        let prev_p = if i == 0 { base_prev } else { points[i - 1].price };
        let price = points[i].price;
        let avg_p = points[i].avg_price;
        let vol_i = points[i].volume_lots.max(0);
        let v = vol_i as f64;
        let r = if prev_p > 0.0 { price / prev_p - 1.0 } else { 0.0 };
        rets.push(r);
        vols.push(v);

        // Volume-weighted standard deviation around VWAP
        let w = v.max(1.0);
        cum_v_f += w;
        cum_pv_sq += w * (price - avg_p).powi(2);
        let sd = (cum_pv_sq / cum_v_f).sqrt();
        points[i].vwap_upper_1 = round_n(avg_p + sd, 4);
        points[i].vwap_lower_1 = round_n((avg_p - sd).max(0.01), 4);
        points[i].vwap_upper_2 = round_n(avg_p + 2.0 * sd, 4);
        points[i].vwap_lower_2 = round_n((avg_p - 2.0 * sd).max(0.01), 4);

        // Signed volume delta (skip minute 0 gap distortion or sign by open vs prev_close)
        let sign: i64 = if price > prev_p + 1e-9 {
            1
        } else if price < prev_p - 1e-9 {
            -1
        } else if price > avg_p + 1e-9 {
            1
        } else if price < avg_p - 1e-9 {
            -1
        } else {
            0
        };
        cum_delta += sign * vol_i;
        points[i].cum_delta_lots = cum_delta;

        if price >= avg_p - 1e-9 {
            above_vwap_cnt += 1;
        }
        if avg_p > 0.0 {
            let dev = (price / avg_p - 1.0) * 100.0;
            if dev > max_up_dev {
                max_up_dev = dev;
            }
        }
        if price > day_high {
            day_high = price;
        }
        if price < day_low {
            day_low = price;
        }
        if i > 0 {
            if r > 0.0 {
                up_vol_sum += v;
                up_ret_sum += r;
                up_cnt += 1;
            } else if r < 0.0 {
                down_vol_sum += v;
                down_ret_sum += -r;
                down_cnt += 1;
            }
        }
        if points[i].time.as_str() > "09:30" && points[i].time.as_str() < "14:57" {
            cont_vol_sum += v;
            cont_vol_cnt += 1;
        }
        if points[i].time.as_str() <= "11:30" {
            morning_end_price = Some(price);
        }
    }

    let avg_minute_vol = if cont_vol_cnt > 0 {
        cont_vol_sum / (cont_vol_cnt as f64)
    } else {
        vols.iter().sum::<f64>() / (n as f64)
    };

    let last = &points[n - 1];
    let above_vwap_ratio_pct = round_n((above_vwap_cnt as f64) / (n as f64) * 100.0, 1);
    let close_vs_vwap_pct = if last.avg_price > 0.0 {
        round_n((last.price / last.avg_price - 1.0) * 100.0, 2)
    } else {
        0.0
    };
    let max_up_dev_vwap_pct = if max_up_dev.is_finite() { round_n(max_up_dev, 2) } else { 0.0 };
    let pullback_from_high_pct = if day_high > 0.0 { round_n((last.price / day_high - 1.0) * 100.0, 2) } else { 0.0 };
    let rebound_from_low_pct = if day_low > 0.0 { round_n((last.price / day_low - 1.0) * 100.0, 2) } else { 0.0 };

    let up_down_vol_ratio = if up_cnt > 0 && down_cnt > 0 && down_vol_sum > 0.0 {
        let avg_up = up_vol_sum / (up_cnt as f64);
        let avg_dn = down_vol_sum / (down_cnt as f64);
        if avg_dn > 1e-6 { Some(round_n(avg_up / avg_dn, 2)) } else { None }
    } else {
        None
    };

    let rally_drop_slope_ratio = if up_cnt > 0 && down_cnt > 0 && down_ret_sum > 1e-9 {
        let avg_up_r = up_ret_sum / (up_cnt as f64);
        let avg_dn_r = down_ret_sum / (down_cnt as f64);
        Some(round_n(avg_up_r / avg_dn_r, 2))
    } else {
        None
    };

    let pv_corr = if n > 10 {
        pearson_corr(&rets[1..], &vols[1..]).map(|c| round_n(c, 3))
    } else {
        None
    };

    let (morning_ret_pct, afternoon_ret_pct, apm_diff_pct) = match morning_end_price {
        Some(mp) if base_prev > 0.0 && mp > 0.0 && last.time.as_str() >= "13:01" => {
            let m_ret = (mp / base_prev - 1.0) * 100.0;
            let a_ret = (last.price / mp - 1.0) * 100.0;
            (Some(round_n(m_ret, 2)), Some(round_n(a_ret, 2)), Some(round_n(m_ret - a_ret, 2)))
        }
        Some(mp) if base_prev > 0.0 => (Some(round_n((mp / base_prev - 1.0) * 100.0, 2)), None, None),
        _ => (None, None, None),
    };

    // 2. Intraday Volume Profile (24 bins) + POC + VA70 + Trapped Volume Ratio
    let total_vol: f64 = vols.iter().sum();
    let num_vp_bins = 24usize;
    let mut vp_counts = vec![0_i64; num_vp_bins];
    let span = (day_high - day_low).max(1e-4);
    let step = span / ((num_vp_bins - 1) as f64);
    let mut trapped_vol: f64 = 0.0;
    for (p, &v) in points.iter().zip(vols.iter()) {
        let idx = (((p.price - day_low) / step).round() as isize).clamp(0, (num_vp_bins - 1) as isize) as usize;
        vp_counts[idx] += v as i64;
        if p.price > last.price + 1e-6 {
            trapped_vol += v;
        }
    }
    let mut poc_idx = 0usize;
    let mut poc_vol = -1_i64;
    let mut volume_profile = Vec::with_capacity(num_vp_bins);
    for (k, &vc) in vp_counts.iter().enumerate() {
        let px = day_low + (k as f64) * step;
        if vc > poc_vol {
            poc_vol = vc;
            poc_idx = k;
        }
        volume_profile.push(PriceVolBin {
            price: round_n(px, 2),
            vol_lots: vc,
            pct_of_total: if total_vol > 0.0 { round_n((vc as f64) / total_vol * 100.0, 2) } else { 0.0 },
            is_above_close: px > last.price + 1e-6,
        });
    }
    let poc_price = round_n(day_low + (poc_idx as f64) * step, 2);

    // Expand Value Area 70% outward from POC
    let mut lo_va = poc_idx;
    let mut hi_va = poc_idx;
    let mut va_acc = vp_counts[poc_idx] as f64;
    let target_va = total_vol * 0.70;
    while va_acc < target_va && (lo_va > 0 || hi_va + 1 < num_vp_bins) {
        let left_v = if lo_va > 0 { vp_counts[lo_va - 1] } else { -1 };
        let right_v = if hi_va + 1 < num_vp_bins { vp_counts[hi_va + 1] } else { -1 };
        if right_v >= left_v && hi_va + 1 < num_vp_bins {
            hi_va += 1;
            va_acc += vp_counts[hi_va] as f64;
        } else if lo_va > 0 {
            lo_va -= 1;
            va_acc += vp_counts[lo_va] as f64;
        } else {
            break;
        }
    }
    let va70_low = round_n(day_low + (lo_va as f64) * step, 2);
    let va70_high = round_n(day_low + (hi_va as f64) * step, 2);
    let trapped_vol_ratio_pct = if total_vol > 0.0 {
        round_n(trapped_vol / total_vol * 100.0, 1)
    } else {
        0.0
    };

    // 3. 4-Session Intraday Breakdown
    let session_defs: [(&str, &str, &str, &str); 4] = [
        ("开盘30分", "09:30-10:00", "09:30", "10:00"),
        ("早盘中段", "10:00-11:30", "10:01", "11:30"),
        ("午盘开局", "13:00-14:00", "13:00", "14:00"),
        ("尾盘定势", "14:00-15:00", "14:01", "15:00"),
    ];
    let mut sessions = Vec::with_capacity(4);
    for (sname, srange, t0, t1) in session_defs {
        let mut first_idx: Option<usize> = None;
        let mut last_idx: Option<usize> = None;
        let mut s_vol = 0.0;
        let mut s_delta: i64 = 0;
        for (i, p) in points.iter().enumerate() {
            if p.time.as_str() >= t0 && p.time.as_str() <= t1 {
                if first_idx.is_none() {
                    first_idx = Some(i);
                }
                last_idx = Some(i);
                s_vol += vols[i];
                let prev_d = if i == 0 { 0 } else { points[i - 1].cum_delta_lots };
                s_delta += p.cum_delta_lots - prev_d;
            }
        }
        let (ret_pct, end_vs_vwap) = match (first_idx, last_idx) {
            (Some(fi), Some(li)) => {
                let ref_p = if fi == 0 { base_prev } else { points[fi - 1].price };
                let end_p = points[li].price;
                let rp = if ref_p > 0.0 { Some(round_n((end_p / ref_p - 1.0) * 100.0, 2)) } else { None };
                let ev = if points[li].avg_price > 0.0 {
                    Some(round_n((end_p / points[li].avg_price - 1.0) * 100.0, 2))
                } else {
                    None
                };
                (rp, ev)
            }
            _ => (None, None),
        };
        sessions.push(SessionSlice {
            name: sname,
            range: srange,
            ret_pct,
            vol_share_pct: if total_vol > 0.0 { round_n(s_vol / total_vol * 100.0, 1) } else { 0.0 },
            end_vs_vwap_pct: end_vs_vwap,
            net_delta_lots: s_delta,
        });
    }

    // 4. CVD Divergence check (compare price & CVD between mid-day and close)
    let cvd_divergence = if n >= 60 {
        let mid = n / 2;
        let p_chg = last.price - points[mid].price;
        let d_chg = last.cum_delta_lots - points[mid].cum_delta_lots;
        if p_chg > 0.0 && d_chg < 0 {
            "午后量价顶背离(价涨净量缩)".to_string()
        } else if p_chg < 0.0 && d_chg > 0 {
            "午后底背离承接(价跌净量升)".to_string()
        } else if last.cum_delta_lots > 0 {
            "净量能偏多同步".to_string()
        } else {
            "净量能偏空同步".to_string()
        }
    } else {
        "样本不足".to_string()
    };

    // 5. Smart Money Q
    let total_pv: f64 = points.iter().zip(vols.iter()).map(|(p, &v)| p.price * v).sum();
    let vwap_all = if total_vol > 0.0 { total_pv / total_vol } else { 0.0 };
    let smart_money_q = if total_vol > 0.0 && vwap_all > 0.0 && n >= 15 {
        let mut scored: Vec<(usize, f64, f64)> = points
            .iter()
            .enumerate()
            .filter_map(|(i, _)| {
                let v = vols[i];
                if v > 0.0 { Some((i, rets[i].abs() / v.sqrt(), v)) } else { None }
            })
            .collect();
        scored.sort_by(|a, b| b.1.total_cmp(&a.1));
        let target_vol = total_vol * 0.20;
        let mut acc_v = 0.0;
        let mut acc_pv = 0.0;
        for (idx, _, v) in scored {
            let take = v.min((target_vol - acc_v).max(0.0));
            if take <= 0.0 {
                break;
            }
            acc_v += take;
            acc_pv += points[idx].price * take;
            if acc_v >= target_vol {
                break;
            }
        }
        if acc_v > 0.0 { Some(round_n((acc_pv / acc_v) / vwap_all, 4)) } else { None }
    } else {
        None
    };

    let smart_money_label = match smart_money_q {
        Some(q) if q <= 0.996 => "低位承接/吸筹倾向".to_string(),
        Some(q) if q >= 1.004 => "高位活跃/派发风险".to_string(),
        Some(_) => "量价成本均衡".to_string(),
        None => "样本不足".to_string(),
    };

    // 6. Multi-wave Spikes, Dips, and Suspected Wash-trade Markers (spaced >= 15 mins apart)
    let spike_ret_th = if is_index { 0.006 } else { 0.022 };
    let spike_dev_th = if is_index { 0.004 } else { 0.014 };
    let dip_ret_th = if is_index { -0.005 } else { -0.018 };
    let wash_vol_mult_th = if is_index { 5.5 } else { 6.0 };
    let wash_ret_max = if is_index { 0.0005 } else { 0.0015 };

    let mut spike_cands: Vec<(usize, f64, f64)> = Vec::new();
    let mut dip_cands: Vec<(usize, f64, f64)> = Vec::new();
    let mut markers: Vec<IntradayMarker> = Vec::new();
    let mut suspect_wash_count = 0usize;

    for i in 0..n {
        let p = &points[i];
        let v_mult = if avg_minute_vol > 0.0 { vols[i] / avg_minute_vol } else { 0.0 };

        if i >= 5 {
            let p_prev5 = points[i - 5].price;
            if p_prev5 > 0.0 && p.avg_price > 0.0 {
                let jump5 = p.price / p_prev5 - 1.0;
                let dev_vwap = p.price / p.avg_price - 1.0;
                if jump5 >= spike_ret_th && dev_vwap >= spike_dev_th {
                    spike_cands.push((i, jump5, v_mult));
                }
                if jump5 <= dip_ret_th && v_mult >= 1.8 {
                    dip_cands.push((i, jump5, v_mult));
                }
            }
        }

        let pct_from_prev = if base_prev > 0.0 { (p.price / base_prev - 1.0).abs() } else { 0.0 };
        let at_price_limit = !is_index && pct_from_prev >= 0.096;
        if p.time.as_str() > "09:31"
            && p.time.as_str() < "14:57"
            && !at_price_limit
            && v_mult >= wash_vol_mult_th
            && rets[i].abs() <= wash_ret_max
        {
            suspect_wash_count += 1;
            if markers.iter().filter(|m| m.kind == "SUSPECT_WASH_VOL").count() < 4 {
                markers.push(IntradayMarker {
                    index: i,
                    time: p.time.clone(),
                    price: p.price,
                    kind: "SUSPECT_WASH_VOL",
                    short_tag: "量",
                    detail: format!(
                        "{} 疑似巨量零波动（{:.1}x均量，分钟涨跌 {:+.2}%，1分钟代理预警）",
                        p.time, v_mult, rets[i] * 100.0
                    ),
                    vol_mult: round_n(v_mult, 1),
                });
            }
        }
    }

    // Pick up to 2 well-separated (>=15m) strongest spikes & dips
    spike_cands.sort_by(|a, b| b.1.total_cmp(&a.1));
    let mut picked_spikes: Vec<usize> = Vec::new();
    for (idx, jump5, v_mult) in spike_cands {
        if picked_spikes.len() >= 2 {
            break;
        }
        if picked_spikes.iter().all(|&pi| pi.abs_diff(idx) >= 15) {
            picked_spikes.push(idx);
            let p = &points[idx];
            let over_2sd = p.price >= p.vwap_upper_2;
            markers.push(IntradayMarker {
                index: idx,
                time: p.time.clone(),
                price: p.price,
                kind: "BULL_TRAP_SPIKE",
                short_tag: "冲",
                detail: format!(
                    "{} 脉冲急拉（5分钟 {:+.2}%，偏离均价 {:+.2}%{}，量能 {:.1}x）",
                    p.time,
                    jump5 * 100.0,
                    if p.avg_price > 0.0 { (p.price / p.avg_price - 1.0) * 100.0 } else { 0.0 },
                    if over_2sd { "·穿+2σ带" } else { "" },
                    v_mult
                ),
                vol_mult: round_n(v_mult, 1),
            });
        }
    }

    dip_cands.sort_by(|a, b| a.1.total_cmp(&b.1));
    let mut picked_dips: Vec<usize> = Vec::new();
    for (idx, drop5, v_mult) in dip_cands {
        if picked_dips.len() >= 2 {
            break;
        }
        if picked_dips.iter().all(|&pi| pi.abs_diff(idx) >= 15) {
            picked_dips.push(idx);
            let p = &points[idx];
            markers.push(IntradayMarker {
                index: idx,
                time: p.time.clone(),
                price: p.price,
                kind: "WASHOUT_DIP",
                short_tag: "砸",
                detail: format!("{} 放量急砸（5分钟 {:+.2}%，量能 {:.1}x）", p.time, drop5 * 100.0, v_mult),
                vol_mult: round_n(v_mult, 1),
            });
        }
    }

    markers.sort_by_key(|m| m.index);

    // 7. Composite Pattern Tags
    let mut pattern_tags: Vec<PatternTag> = Vec::new();
    let pb_th = if is_index { -0.5 } else { -2.2 };
    let reb_th = if is_index { 0.45 } else { 1.8 };

    if !picked_spikes.is_empty() && (pullback_from_high_pct <= pb_th || close_vs_vwap_pct < -0.3) {
        pattern_tags.push(PatternTag {
            code: "BULL_TRAP_DISTRIBUTION",
            label: "钓鱼线诱多/冲高回落".to_string(),
            tone: "bad",
            reason: format!(
                "盘中急拉偏离均价最高 {:+.2}%，收盘距高点回撤 {:.2}%，当日套牢盘达 {:.1}%",
                max_up_dev_vwap_pct, pullback_from_high_pct, trapped_vol_ratio_pct
            ),
        });
    }

    if trapped_vol_ratio_pct >= 72.0 && close_vs_vwap_pct < -0.5 {
        pattern_tags.push(PatternTag {
            code: "HEAVY_INTRADAY_TRAP",
            label: format!("当日套牢盘沉重 ({:.0}%)", trapped_vol_ratio_pct),
            tone: "bad",
            reason: format!(
                "当日 {:.1}% 成交量成本位于收盘价({:.2})上方，筹码密集峰 POC={:.2}",
                trapped_vol_ratio_pct, last.price, poc_price
            ),
        });
    }

    if (!picked_dips.is_empty() || smart_money_q.map(|q| q <= 0.996).unwrap_or(false))
        && close_vs_vwap_pct >= -0.15
        && rebound_from_low_pct >= reb_th
    {
        pattern_tags.push(PatternTag {
            code: "WASHOUT_ACCUMULATION",
            label: "打压吸筹/洗盘回收".to_string(),
            tone: "good",
            reason: format!(
                "低位承接后距低点反弹 {:+.2}%，收盘站回均价（{:+.2}%），聪明钱Q={}",
                rebound_from_low_pct,
                close_vs_vwap_pct,
                smart_money_q.map(|v| format!("{v:.4}")).unwrap_or_else(|| "N/A".to_string())
            ),
        });
    }

    if let Some(ratio) = up_down_vol_ratio {
        if ratio <= 0.80 && close_vs_vwap_pct < 0.0 {
            pattern_tags.push(PatternTag {
                code: "DISTRIBUTION_SCISSORS",
                label: "涨缩跌放·均价压制".to_string(),
                tone: "bad",
                reason: format!("上涨分钟均量为下跌分钟的 {:.2}x，收盘位于均价下方（{:+.2}%）", ratio, close_vs_vwap_pct),
            });
        } else if ratio >= 1.25 && above_vwap_ratio_pct >= 65.0 && close_vs_vwap_pct >= 0.0 {
            pattern_tags.push(PatternTag {
                code: "STRONG_ACCUMULATION_TREND",
                label: "放量推升·均价强托".to_string(),
                tone: "good",
                reason: format!("全天 {:.0}% 时段运行于均价上方，涨/跌分钟量比 {:.2}x", above_vwap_ratio_pct, ratio),
            });
        }
    }

    if let (Some(apm), Some(aft)) = (apm_diff_pct, afternoon_ret_pct) {
        let apm_th = if is_index { 0.6 } else { 2.2 };
        let aft_fade_th = if is_index { -0.25 } else { -0.8 };
        let aft_lift_th = if is_index { 0.25 } else { 0.8 };
        if apm >= apm_th && aft <= aft_fade_th {
            pattern_tags.push(PatternTag {
                code: "MORNING_HIGH_AFTERNOON_FADE",
                label: "早强午弱·重心下移".to_string(),
                tone: "warn",
                reason: format!("早盘 {:+.2}% vs 午后 {:+.2}%（上下午差 {:+.2}%）", morning_ret_pct.unwrap_or(0.0), aft, apm),
            });
        } else if apm <= -apm_th && aft >= aft_lift_th {
            pattern_tags.push(PatternTag {
                code: "MORNING_DIP_AFTERNOON_LIFT",
                label: "早压午拉·资金回流".to_string(),
                tone: "good",
                reason: format!("早盘 {:+.2}% vs 午后 {:+.2}%（午后显著回流）", morning_ret_pct.unwrap_or(0.0), aft),
            });
        }
    }

    if suspect_wash_count > 0 {
        pattern_tags.push(PatternTag {
            code: "SUSPECT_WASH_TRADING",
            label: format!("疑似巨量对倒异动 ({suspect_wash_count}处)"),
            tone: "warn",
            reason: format!(
                "连续竞价时段出现 {suspect_wash_count} 处成交量≥{:.1}x均量但几乎零价格推动的分钟（1分钟代理特征）",
                wash_vol_mult_th
            ),
        });
    }

    if pattern_tags.is_empty() {
        pattern_tags.push(PatternTag {
            code: "BALANCED_INTRADAY",
            label: "分时结构平稳·无极端异动".to_string(),
            tone: "info",
            reason: format!("均价上方停留 {:.0}%，POC={:.2}，当日套牢盘 {:.1}%", above_vwap_ratio_pct, poc_price, trapped_vol_ratio_pct),
        });
    }

    IntradayMicrostructure {
        smart_money_q,
        smart_money_label,
        above_vwap_ratio_pct,
        close_vs_vwap_pct,
        max_up_dev_vwap_pct,
        pullback_from_high_pct,
        rebound_from_low_pct,
        up_down_vol_ratio,
        pv_corr,
        morning_ret_pct,
        afternoon_ret_pct,
        apm_diff_pct,
        avg_minute_vol_lots: round_n(avg_minute_vol, 1),
        suspect_wash_count,
        poc_price,
        va70_low,
        va70_high,
        trapped_vol_ratio_pct,
        volume_profile,
        sessions,
        cvd_end_lots: cum_delta,
        cvd_divergence,
        rally_drop_slope_ratio,
        pattern_tags,
        markers,
        boundary_note: BOUNDARY_NOTE,
    }
}

/// Strictly causal bar-by-bar intraday strategy signal engine (ZERO lookahead / non-repainting).
/// At minute index `i`, every trigger condition reads ONLY `points[0..=i]` and pre-open `daily_levels`.
/// Post-hoc evaluation (`eval_to_close_pct`) is computed strictly AFTER all signals are emitted.
pub fn compute_causal_intraday_strategies(
    points: &[IntradayPoint],
    prev_close: f64,
    is_index: bool,
    limit_up_price: Option<f64>,
    daily_levels: Option<&DailyContextLevels>,
) -> StrategySummary {
    const CAUSAL_NOTE: &str =
        "严格无未来函数（逐分钟因果状态机）：所有分时观察点在触发时刻仅使用历史及当分钟数据与盘前日线CYQ/均线，盘中触发后永不漂移重绘；事后跟踪收益仅作复盘参考，不构成实盘交易指令（A股须遵循T+1与约0.18%往返交易成本约束）。";
    const T0_COST_PCT: f64 = 0.18;

    let n = points.len();
    if n < 15 {
        return StrategySummary {
            orb_high: None,
            orb_low: None,
            orb_end_time: "09:45",
            long_signal_count: 0,
            short_signal_count: 0,
            favorable_count: 0,
            favorable_30m_count: 0,
            intraday_amp_pct: 0.0,
            t0_cost_threshold_pct: T0_COST_PCT,
            t0_feasible: false,
            simulated_t0_gross_pct: None,
            simulated_t0_net_pct: None,
            simulated_t0_pair_desc: None,
            signals: Vec::new(),
            causal_note: CAUSAL_NOTE,
        };
    }

    let mk_sig = |index: usize,
                  time: String,
                  price: f64,
                  strategy_id: &'static str,
                  strategy_name: &'static str,
                  direction: &'static str,
                  short_tag: &'static str,
                  reason: String,
                  invalidation_price: Option<f64>| StrategySignal {
        index,
        time,
        price,
        strategy_id,
        strategy_name,
        direction,
        short_tag,
        reason,
        invalidation_price,
        eval_30m_pct: 0.0,
        mfe_pct: 0.0,
        eval_to_close_pct: 0.0,
        is_favorable_30m: false,
        is_favorable_to_close: false,
    };

    let base_prev = if prev_close > 0.0 { prev_close } else { points[0].price };
    let mut signals: Vec<StrategySignal> = Vec::new();

    // Pre-open daily reference anchors
    let cyq_res = daily_levels.and_then(|d| d.cyq_upper_resistance);
    let cyq_poc = daily_levels.and_then(|d| d.cyq_poc);
    let daily_ma20 = daily_levels.and_then(|d| d.ma20);
    let daily_ma60 = daily_levels.and_then(|d| d.ma60);
    let daily_boll_lo = daily_levels.and_then(|d| d.boll_lower);
    let daily_winner_low = daily_levels
        .and_then(|d| d.cyq_winner_pct)
        .map(|w| w < 15.0)
        .unwrap_or(false);
    let daily_uptrend = daily_levels
        .map(|d| {
            d.ma5.zip(d.ma20).map(|(m5, m20)| m5 > m20 && d.prev_close > m20).unwrap_or(false)
        })
        .unwrap_or(false);

    // Causal state variables updated strictly monotonically at each bar i
    let mut ema3 = points[0].price;
    let mut ema13 = points[0].price;
    let mut ema5 = points[0].price;
    let mut macd_dea = 0.0_f64;
    let mut macd_hists: Vec<f64> = Vec::with_capacity(n);
    let mut macd_difs: Vec<f64> = Vec::with_capacity(n);

    let mut orb_high: Option<f64> = None;
    let mut orb_low: Option<f64> = None;
    let mut orb_breakout_emitted = false;
    let mut orb_breakdown_emitted = false;
    let mut ever_above_vwap_bars = 0usize;
    let mut consec_below_vwap = 0usize;
    let mut consec_above_vwap_strong = 0usize;
    let mut run_vol_sum = 0.0_f64;
    let mut run_vol_cnt = 0usize;
    let mut ever_underwater_deep = false;
    let mut ever_hit_limit_up = false;
    let mut currently_at_limit_up = false;
    let mut run_day_high = f64::NEG_INFINITY;
    let mut run_day_low = f64::INFINITY;

    // Causal confirmed local swing lows (confirmed with 2-bar lag: index i-2 is local min)
    let mut swing_lows: Vec<(usize, f64, f64)> = Vec::new(); // (idx, price, macd_hist)
    // Causal per-strategy last emit index for cooldown
    let mut last_emit_vwap_pb: Option<usize> = None;
    let mut last_emit_t0_sell: Option<usize> = None;
    let mut last_emit_t0_buy: Option<usize> = None;
    let mut last_emit_weak_strong: Option<usize> = None;
    let mut last_emit_vwap_rej: Option<usize> = None;
    let mut last_emit_cyq_res: Option<usize> = None;
    let mut last_emit_cyq_sup: Option<usize> = None;
    let mut last_emit_limit_evt: Option<usize> = None;
    let mut high_tight_emitted = false;

    let min_gap = 20usize;
    let dev_hi_th = if is_index { 0.007 } else { 0.022 };
    let dev_lo_th = if is_index { -0.007 } else { -0.020 };

    for i in 0..n {
        let p = &points[i];
        let price = p.price;
        let vwap = p.avg_price;
        let vol = p.volume_lots.max(0) as f64;

        if price > run_day_high {
            run_day_high = price;
        }
        if price < run_day_low {
            run_day_low = price;
        }

        // Update causal EMAs & 1m MACD(3,13,5)
        if i > 0 {
            ema3 = ema3 + (2.0 / 4.0) * (price - ema3);
            ema13 = ema13 + (2.0 / 14.0) * (price - ema13);
            ema5 = ema5 + (2.0 / 6.0) * (price - ema5);
        }
        let dif = ema3 - ema13;
        macd_dea = if i == 0 {
            dif
        } else {
            macd_dea + (2.0 / 6.0) * (dif - macd_dea)
        };
        let hist = (dif - macd_dea) * 2.0;
        macd_difs.push(dif);
        macd_hists.push(hist);

        // Lock Opening Range strictly within 09:30..=09:45
        if p.time.as_str() <= "09:45" {
            orb_high = Some(orb_high.map_or(price, |h| h.max(price)));
            orb_low = Some(orb_low.map_or(price, |l| l.min(price)));
        }

        if i > 0 {
            run_vol_sum += vol;
            run_vol_cnt += 1;
        }
        let run_avg_vol = if run_vol_cnt > 0 {
            (run_vol_sum / (run_vol_cnt as f64)).max(1.0)
        } else {
            vol.max(1.0)
        };

        if price >= vwap - 1e-9 {
            ever_above_vwap_bars += 1;
            consec_below_vwap = 0;
        } else {
            consec_below_vwap += 1;
        }
        if price >= vwap * 1.012 {
            consec_above_vwap_strong += 1;
        } else {
            consec_above_vwap_strong = 0;
        }
        let pct_from_prev = if base_prev > 0.0 {
            (price / base_prev - 1.0) * 100.0
        } else {
            0.0
        };
        if pct_from_prev <= -1.2 {
            ever_underwater_deep = true;
        }

        // Causal High-Tight Quiet Consolidation detector (High-Tight Flag / 蓄势中继):
        // Prevents false mean-reversion sell spam on strong trend days (e.g. 000818 10:40-13:25)!
        let recent_10m_vol_ratio = if i >= 10 {
            let s10: f64 = points[i - 9..=i].iter().map(|x| x.volume_lots.max(0) as f64).sum();
            (s10 / 10.0) / run_avg_vol
        } else {
            1.0
        };
        let impulse_hi_pct = if base_prev > 0.0 {
            (run_day_high / base_prev - 1.0) * 100.0
        } else {
            0.0
        };
        let pb_from_run_hi = if run_day_high > 0.0 {
            price / run_day_high - 1.0
        } else {
            0.0
        };
        let in_high_tight_flag = !is_index
            && consec_above_vwap_strong >= 8
            && impulse_hi_pct >= 3.2
            && pb_from_run_hi >= -0.036
            && recent_10m_vol_ratio <= 0.65
            && pct_from_prev >= 1.5;

        if in_high_tight_flag
            && !high_tight_emitted
            && consec_above_vwap_strong >= 14
            && recent_10m_vol_ratio <= 0.50
            && p.time.as_str() >= "10:15"
            && p.time.as_str() <= "14:25"
        {
            high_tight_emitted = true;
            signals.push(mk_sig(
                i,
                p.time.clone(),
                price,
                "HIGH_TIGHT_FLAG",
                "高位缩量蓄势中继",
                "LONG_WATCH",
                "蓄",
                format!(
                    "脉冲拉升后连续 {} 分钟稳居均价上方且量能萎缩至 {:.2}x 均量（回撤 {:.2}%），属强势蓄势平台，防高抛卖飞、观察二波突破",
                    consec_above_vwap_strong,
                    recent_10m_vol_ratio,
                    pb_from_run_hi * 100.0
                ),
                Some(round_n(vwap.max(run_day_high * 0.965), 2)),
            ));
        }

        // Confirm causal local swing low at i-2 (uses only i-4..=i, strictly causal!)
        if i >= 4 {
            let m = i - 2;
            let pm = points[m].price;
            if pm <= points[m - 1].price
                && pm <= points[m - 2].price
                && pm <= points[m + 1].price
                && pm < points[m + 2].price
            {
                swing_lows.push((m, pm, macd_hists[m]));
            }
        }

        // Trailing 10-min mean volume (skipping minute 0 auction spike if possible)
        let v_start = i.saturating_sub(10).max(1);
        let trail_vol_ma = if i > v_start {
            let sum_v: f64 = points[v_start..i].iter().map(|x| x.volume_lots.max(0) as f64).sum();
            (sum_v / ((i - v_start) as f64)).max(1.0)
        } else {
            vol.max(1.0)
        };
        let vol_ratio_trail = vol / trail_vol_ma;
        let cvd_5m = if i >= 5 {
            p.cum_delta_lots - points[i - 5].cum_delta_lots
        } else {
            p.cum_delta_lots
        };
        let dev_vwap = if vwap > 0.0 { price / vwap - 1.0 } else { 0.0 };

        // Limit-up tracking (S6 intraday seal/break event)
        if let Some(lu) = limit_up_price {
            if !is_index && lu > 0.0 {
                let at_lu = price >= lu - 0.005;
                if at_lu && !currently_at_limit_up {
                    let is_reseal = ever_hit_limit_up;
                    ever_hit_limit_up = true;
                    currently_at_limit_up = true;
                    if i >= 2
                        && p.time.as_str() >= "09:32"
                        && last_emit_limit_evt.map_or(true, |li| i - li >= 12)
                    {
                        last_emit_limit_evt = Some(i);
                        signals.push(StrategySignal {
                            index: i,
                            time: p.time.clone(),
                            price,
                            strategy_id: if is_reseal { "LIMIT_RESEAL" } else { "LIMIT_SEAL" },
                            strategy_name: if is_reseal { "涨停回封" } else { "盘中封板" },
                            direction: "LONG_WATCH",
                            short_tag: if is_reseal { "回封" } else { "封" },
                            reason: format!(
                                "{} {}触及涨停价 {:.2}（{:+.2}%），量能 {:.1}x",
                                p.time,
                                if is_reseal { "炸板后再次" } else { "首次" },
                                lu,
                                pct_from_prev,
                                vol_ratio_trail
                            ),
                            invalidation_price: Some(round_n(vwap, 2)),
                            eval_30m_pct: 0.0, mfe_pct: 0.0, eval_to_close_pct: 0.0, is_favorable_30m: false,
                            is_favorable_to_close: false,
                        });
                    }
                } else if !at_lu && currently_at_limit_up {
                    currently_at_limit_up = false;
                    if p.time.as_str() >= "09:33"
                        && last_emit_limit_evt.map_or(true, |li| i - li >= 8)
                    {
                        last_emit_limit_evt = Some(i);
                        signals.push(StrategySignal {
                            index: i,
                            time: p.time.clone(),
                            price,
                            strategy_id: "LIMIT_BREAK",
                            strategy_name: "涨停炸板",
                            direction: "RISK_WATCH",
                            short_tag: "炸",
                            reason: format!(
                                "{} 涨停板打开（现价 {:.2}，较涨停价 {:.2} 回落 {:.2}%），注意承接与封单变化",
                                p.time,
                                price,
                                lu,
                                (price / lu - 1.0) * 100.0
                            ),
                            invalidation_price: Some(round_n(vwap, 2)),
                            eval_30m_pct: 0.0, mfe_pct: 0.0, eval_to_close_pct: 0.0, is_favorable_30m: false,
                            is_favorable_to_close: false,
                        });
                    }
                }
            }
        }

        // Skip open auction noise & closing call auction for tactical signals
        if i < 16 || p.time.as_str() <= "09:45" || p.time.as_str() >= "14:52" {
            continue;
        }
        let prev_p = points[i - 1].price;
        let vwap_rising = i >= 10 && vwap > points[i - 10].avg_price * 1.0003;

        // S2: ORB Opening Range Breakout / Breakdown
        if let (Some(oh), Some(ol)) = (orb_high, orb_low) {
            if oh > ol * 1.002 {
                if !orb_breakout_emitted
                    && price > oh * 1.001
                    && price > vwap
                    && vwap_rising
                    && vol_ratio_trail >= 1.25
                    && pct_from_prev >= (if is_index { 0.25 } else { 1.0 })
                    && pct_from_prev <= (if is_index { 3.0 } else { 7.5 })
                {
                    orb_breakout_emitted = true;
                    signals.push(StrategySignal {
                        index: i,
                        time: p.time.clone(),
                        price,
                        strategy_id: "ORB_BREAKOUT",
                        strategy_name: "ORB开盘突破",
                        direction: "LONG_WATCH",
                        short_tag: "突",
                        reason: format!(
                            "放量突破前15分钟高点 {:.2}（均价线向上，量能 {:.1}x，涨幅 {:+.2}%）",
                            oh, vol_ratio_trail, pct_from_prev
                        ),
                        invalidation_price: Some(round_n(vwap.min(oh), 2)),
                        eval_30m_pct: 0.0, mfe_pct: 0.0, eval_to_close_pct: 0.0, is_favorable_30m: false,
                        is_favorable_to_close: false,
                    });
                    continue;
                }
                if !orb_breakdown_emitted
                    && price < ol * 0.999
                    && price < vwap
                    && vol_ratio_trail >= 1.15
                    && pct_from_prev <= (if is_index { -0.25 } else { -1.0 })
                {
                    orb_breakdown_emitted = true;
                    signals.push(StrategySignal {
                        index: i,
                        time: p.time.clone(),
                        price,
                        strategy_id: "ORB_BREAKDOWN",
                        strategy_name: "ORB跌破开盘低",
                        direction: "RISK_WATCH",
                        short_tag: "破",
                        reason: format!(
                            "放量跌破前15分钟低点 {:.2} 且受均价 {:.2} 压制（量能 {:.1}x）",
                            ol, vwap, vol_ratio_trail
                        ),
                        invalidation_price: Some(round_n(vwap, 2)),
                        eval_30m_pct: 0.0, mfe_pct: 0.0, eval_to_close_pct: 0.0, is_favorable_30m: false,
                        is_favorable_to_close: false,
                    });
                    continue;
                }
            }
        }

        // S5: Cross-Timeframe CYQ Upper Resistance + Intraday Overextension
        // Gated against quiet high-tight trend consolidation & strong daily uptrend without climax volume!
        if let Some(res_px) = cyq_res {
            let vol_climax_reject = vol / run_avg_vol >= 1.4 || vol_ratio_trail >= 1.6;
            let allow_cyq_sell = !in_high_tight_flag && (!daily_uptrend || vol_climax_reject);
            if !is_index
                && allow_cyq_sell
                && res_px > base_prev * 0.99
                && pct_from_prev < 8.0
                && last_emit_cyq_res.map_or(true, |li| i - li >= 55)
            {
                let recent_hi = points[i - 2..=i].iter().map(|x| x.price).fold(f64::NEG_INFINITY, f64::max);
                let near_cyq_res = recent_hi >= res_px * 0.975 && recent_hi <= res_px * 1.02;
                let stretched = recent_hi >= points[i - 1].vwap_upper_1 && dev_vwap >= 0.018;
                if near_cyq_res && stretched && price < prev_p && (cvd_5m <= 0 || hist < macd_hists[i - 1]) {
                    last_emit_cyq_res = Some(i);
                    last_emit_t0_sell = Some(i);
                    signals.push(mk_sig(
                        i,
                        p.time.clone(),
                        price,
                        "CYQ_RESIST_TRAP",
                        "CYQ套牢峰共振遇阻",
                        "T0_SELL",
                        "阻",
                        format!(
                            "分时放量急拉至 {:.2} 逼近日线CYQ核心套牢峰 {:.2}，且高于均价 {:+.2}% 遇阻回落，解套抛压共振",
                            recent_hi,
                            res_px,
                            dev_vwap * 100.0
                        ),
                        Some(round_n(res_px * 1.015, 2)),
                    ));
                    continue;
                }
            }
        }

        // S3a: VWAP +2σ Overextension / Bull-Trap Take-Profit (T0 High Sell)
        // Strictly suppressed during quiet high-tight consolidation unless real heavy-volume climax rejection!
        let heavy_sell_vol = vol / run_avg_vol >= 1.35 || vol_ratio_trail >= 1.65;
        let allow_t0_sell = !in_high_tight_flag && (!daily_uptrend || heavy_sell_vol);
        if !currently_at_limit_up
            && allow_t0_sell
            && pct_from_prev < (if is_index { 2.5 } else { 7.2 })
            && last_emit_t0_sell.map_or(true, |li| i - li >= min_gap)
        {
            let touched_hi_band = points[i - 3..=i].iter().any(|x| {
                let d = if x.avg_price > 0.0 { x.price / x.avg_price - 1.0 } else { 0.0 };
                (x.price >= x.vwap_upper_2 && d >= dev_hi_th * 0.7) || d >= dev_hi_th
            });
            let recent_peak = points[i - 3..=i].iter().map(|x| x.price).fold(f64::NEG_INFINITY, f64::max);
            let meaningful_pullback = recent_peak > 0.0 && (price / recent_peak - 1.0) <= -0.004;
            let momentum_fading = price < prev_p && meaningful_pullback && (hist < macd_hists[i - 1] || cvd_5m < 0);
            if touched_hi_band && momentum_fading {
                last_emit_t0_sell = Some(i);
                signals.push(mk_sig(
                    i,
                    p.time.clone(),
                    price,
                    "BIAS_DIV_T0_SELL",
                    "均价超买/背离高抛",
                    "T0_SELL",
                    "抛",
                    format!(
                        "短线急拉触及+2σ极值带（高点 {:.2}，偏离均价 {:+.2}%），放量滞涨/净量转弱，底仓高抛观察点",
                        recent_peak,
                        dev_vwap * 100.0
                    ),
                    Some(round_n(recent_peak * 1.005, 2)),
                ));
                continue;
            }
        }

        // S1: VWAP Pullback Support (Causal Trend Pullback)
        if ever_above_vwap_bars >= 6
            && pct_from_prev > -4.5
            && pct_from_prev < 8.5
            && last_emit_vwap_pb.map_or(true, |li| i - li >= min_gap)
        {
            let dipped_near_vwap = points[i - 3..i].iter().any(|x| {
                x.avg_price > 0.0
                    && x.price <= x.avg_price * 1.0025
                    && x.price >= x.avg_price * 0.985
            });
            let reclaimed = price > vwap * 1.0005 && price > prev_p && vol_ratio_trail >= 1.15 && cvd_5m > 0;
            if dipped_near_vwap && reclaimed {
                last_emit_vwap_pb = Some(i);
                signals.push(StrategySignal {
                    index: i,
                    time: p.time.clone(),
                    price,
                    strategy_id: "VWAP_PULLBACK",
                    strategy_name: "回踩均价承接",
                    direction: "LONG_WATCH",
                    short_tag: "承",
                    reason: format!(
                        "回踩分时均价 {:.2} 获支撑后放量收复（量能 {:.1}x，5分净量偏多）",
                        vwap, vol_ratio_trail
                    ),
                    invalidation_price: Some(round_n(vwap * 0.992, 2)),
                    eval_30m_pct: 0.0, mfe_pct: 0.0, eval_to_close_pct: 0.0, is_favorable_30m: false,
                    is_favorable_to_close: false,
                });
                continue;
            }
        }

        // S4a: Weak-to-Strong Underwater Reclaim
        if ever_underwater_deep
            && !is_index
            && price > base_prev * 1.002
            && price > vwap
            && points[i - 3..i].iter().any(|x| x.price <= base_prev)
            && vol_ratio_trail >= 1.30
            && cvd_5m > 0
            && last_emit_weak_strong.map_or(true, |li| i - li >= 35)
        {
            last_emit_weak_strong = Some(i);
            signals.push(StrategySignal {
                index: i,
                time: p.time.clone(),
                price,
                strategy_id: "WEAK_TO_STRONG",
                strategy_name: "水下弱转强翻红",
                direction: "LONG_WATCH",
                short_tag: "强",
                reason: format!(
                    "早盘水下洗盘后放量翻红并站上均价 {:.2}（量能 {:.1}x，CVD转正）",
                    vwap, vol_ratio_trail
                ),
                invalidation_price: Some(round_n(base_prev.min(vwap), 2)),
                eval_30m_pct: 0.0, mfe_pct: 0.0, eval_to_close_pct: 0.0, is_favorable_30m: false,
                is_favorable_to_close: false,
            });
            continue;
        }

        // S4b: VWAP Ceiling Rejection (Bearish bounce failure)
        if consec_below_vwap >= 12
            && price < vwap * 0.996
            && price < prev_p
            && points[i - 3..i]
                .iter()
                .any(|x| x.avg_price > 0.0 && x.price >= x.avg_price * 0.995 && x.price <= x.avg_price * 1.002)
            && last_emit_vwap_rej.map_or(true, |li| i - li >= 28)
        {
            last_emit_vwap_rej = Some(i);
            signals.push(StrategySignal {
                index: i,
                time: p.time.clone(),
                price,
                strategy_id: "VWAP_REJECT",
                strategy_name: "反抽均价不过",
                direction: "RISK_WATCH",
                short_tag: "弱",
                reason: format!(
                    "连续运行于均价下方，反抽逼近均价 {:.2} 遇阻回落，分时重心偏弱",
                    vwap
                ),
                invalidation_price: Some(round_n(vwap * 1.005, 2)),
                eval_30m_pct: 0.0, mfe_pct: 0.0, eval_to_close_pct: 0.0, is_favorable_30m: false,
                is_favorable_to_close: false,
            });
            continue;
        }

        // S3b: Deep Oversold Double-Bottom / Divergence T0 Buy (with strict downtrend circuit breaker!)
        let broken_ma60_low_winner = daily_ma60.map(|m60| price < m60).unwrap_or(false) && daily_winner_low;
        if !broken_ma60_low_winner
            && p.time.as_str() >= "09:55"
            && p.time.as_str() <= "14:40"
            && last_emit_t0_buy.map_or(true, |li| i - li >= 25)
        {
            let touched_lo_band = points[i - 6..=i].iter().any(|x| {
                let d = if x.avg_price > 0.0 { x.price / x.avg_price - 1.0 } else { 0.0 };
                (x.price <= x.vwap_lower_2 && d <= dev_lo_th * 0.7) || d <= dev_lo_th
            });
            let double_bottom_or_div = if swing_lows.len() >= 2 {
                let (i2, p2, h2) = swing_lows[swing_lows.len() - 1];
                let (i1, p1, h1) = swing_lows[swing_lows.len() - 2];
                i - i2 <= 8 && i2 >= i1 + 10 && (p2 >= p1 * 0.995 || h2 > h1)
            } else {
                false
            };
            if touched_lo_band
                && double_bottom_or_div
                && price > ema5
                && price > prev_p
                && vol_ratio_trail >= 1.10
            {
                last_emit_t0_buy = Some(i);
                let recent_lo = points[i - 6..=i].iter().map(|x| x.price).fold(f64::INFINITY, f64::min);
                signals.push(StrategySignal {
                    index: i,
                    time: p.time.clone(),
                    price,
                    strategy_id: "BIAS_DIV_T0_BUY",
                    strategy_name: "双底/背离超卖低吸",
                    direction: "T0_BUY",
                    short_tag: "吸",
                    reason: format!(
                        "触及-2σ超卖带后形成分时双底/动能背离（低点 {:.2}），放量站回5分均线，底仓低吸观察点",
                        recent_lo
                    ),
                    invalidation_price: Some(round_n(recent_lo * 0.995, 2)),
                    eval_30m_pct: 0.0, mfe_pct: 0.0, eval_to_close_pct: 0.0, is_favorable_30m: false,
                    is_favorable_to_close: false,
                });
                continue;
            }
        }

        // S5b: Daily Support Resonance (MA20 / BOLL Lower / CYQ POC)
        if !is_index && !broken_ma60_low_winner && last_emit_cyq_sup.map_or(true, |li| i - li >= 35) {
            let mut best_sup: Option<(&'static str, f64)> = None;
            for (lbl, opt_v) in [
                ("日线BOLL下轨", daily_boll_lo),
                ("日线MA20", daily_ma20),
                ("日线CYQ主峰", cyq_poc),
            ] {
                if let Some(sv) = opt_v {
                    if sv > 0.0 && sv < base_prev * 0.995 {
                        let recent_lo = points[i - 4..=i].iter().map(|x| x.price).fold(f64::INFINITY, f64::min);
                        if recent_lo >= sv * 0.988 && recent_lo <= sv * 1.012 {
                            best_sup = Some((lbl, sv));
                            break;
                        }
                    }
                }
            }
            if let Some((sup_name, sup_px)) = best_sup {
                if price > ema5 && price > prev_p && vol_ratio_trail >= 1.10 && hist > macd_hists[i - 1] {
                    last_emit_cyq_sup = Some(i);
                    signals.push(StrategySignal {
                        index: i,
                        time: p.time.clone(),
                        price,
                        strategy_id: "CYQ_SUPPORT_HOLD",
                        strategy_name: "日线支撑位共振企稳",
                        direction: "T0_BUY",
                        short_tag: "支",
                        reason: format!(
                            "回踩{}（{:.2}）附近缩量企稳并站回分时EMA5（动能转强）",
                            sup_name, sup_px
                        ),
                        invalidation_price: Some(round_n(sup_px * 0.985, 2)),
                        eval_30m_pct: 0.0, mfe_pct: 0.0, eval_to_close_pct: 0.0, is_favorable_30m: false,
                        is_favorable_to_close: false,
                    });
                }
            }
        }
    }

    // Keep at most 10 signals (already strictly chronological & cooldown-filtered)
    if signals.len() > 10 {
        signals.truncate(10);
    }

    // Strictly post-hoc evaluation ledger (never feeds back into signal generation!)
    let last_price = points[n - 1].price;
    let mut long_signal_count = 0usize;
    let mut short_signal_count = 0usize;
    let mut favorable_count = 0usize;
    let mut favorable_30m_count = 0usize;

    for sig in &mut signals {
        let eval_pct = if sig.price > 0.0 {
            round_n((last_price / sig.price - 1.0) * 100.0, 2)
        } else {
            0.0
        };
        let idx_30 = (sig.index + 30).min(n - 1);
        let eval_30m = if sig.price > 0.0 {
            round_n((points[idx_30].price / sig.price - 1.0) * 100.0, 2)
        } else {
            0.0
        };
        let is_long = sig.direction == "LONG_WATCH" || sig.direction == "T0_BUY";
        let mfe = if sig.price > 0.0 {
            let fwd = &points[sig.index..n];
            if is_long {
                let mx = fwd.iter().map(|x| x.price).fold(sig.price, f64::max);
                round_n((mx / sig.price - 1.0) * 100.0, 2)
            } else {
                let mn = fwd.iter().map(|x| x.price).fold(sig.price, f64::min);
                round_n((sig.price / mn - 1.0) * 100.0, 2)
            }
        } else {
            0.0
        };
        if is_long {
            long_signal_count += 1;
        } else {
            short_signal_count += 1;
        }
        let is_seal = sig.strategy_id == "LIMIT_SEAL" || sig.strategy_id == "LIMIT_RESEAL";
        let fav = if is_seal {
            eval_pct >= -0.05
        } else if is_long {
            eval_pct > 0.0
        } else {
            eval_pct < 0.0
        };
        let fav_30m = if is_seal {
            eval_30m >= -0.05
        } else if is_long {
            eval_30m > 0.0 || mfe >= 1.0
        } else {
            eval_30m < 0.0 || mfe >= 1.0
        };
        if fav {
            favorable_count += 1;
        }
        if fav_30m {
            favorable_30m_count += 1;
        }
        sig.eval_30m_pct = eval_30m;
        sig.mfe_pct = mfe;
        sig.eval_to_close_pct = eval_pct;
        sig.is_favorable_30m = fav_30m;
        sig.is_favorable_to_close = fav;
    }

    // Simulated intraday T+0 pair (chronological first valid pair: Sell->Buy or Buy->Sell)
    let mut sim_gross: Option<f64> = None;
    let mut sim_net: Option<f64> = None;
    let mut sim_desc: Option<String> = None;
    for idx_a in 0..signals.len() {
        let a = &signals[idx_a];
        let a_is_buy = a.direction == "T0_BUY" || a.direction == "LONG_WATCH";
        let a_is_sell = a.direction == "T0_SELL" || a.direction == "RISK_WATCH";
        if let Some(b) = signals[idx_a + 1..].iter().find(|b| {
            let b_is_buy = b.direction == "T0_BUY" || b.direction == "LONG_WATCH";
            let b_is_sell = b.direction == "T0_SELL" || b.direction == "RISK_WATCH";
            (a_is_buy && b_is_sell) || (a_is_sell && b_is_buy)
        }) {
            let gross = if a_is_buy {
                (b.price / a.price - 1.0) * 100.0
            } else {
                (a.price / b.price - 1.0) * 100.0
            };
            let net = gross - T0_COST_PCT;
            sim_gross = Some(round_n(gross, 2));
            sim_net = Some(round_n(net, 2));
            sim_desc = Some(if a_is_buy {
                format!("正T模拟：{} 低吸({:.2}) → {} 高抛({:.2})", a.time, a.price, b.time, b.price)
            } else {
                format!("反T模拟：{} 高抛({:.2}) → {} 接回({:.2})", a.time, a.price, b.time, b.price)
            });
            break;
        }
    }

    let intraday_amp_pct = if base_prev > 0.0 && run_day_high.is_finite() && run_day_low.is_finite() {
        round_n((run_day_high - run_day_low) / base_prev * 100.0, 2)
    } else {
        0.0
    };

    StrategySummary {
        orb_high: orb_high.map(|v| round_n(v, 2)),
        orb_low: orb_low.map(|v| round_n(v, 2)),
        orb_end_time: "09:45",
        long_signal_count,
        short_signal_count,
        favorable_count,
        favorable_30m_count,
        intraday_amp_pct,
        t0_cost_threshold_pct: T0_COST_PCT,
        t0_feasible: intraday_amp_pct >= 2.5,
        simulated_t0_gross_pct: sim_gross,
        simulated_t0_net_pct: sim_net,
        simulated_t0_pair_desc: sim_desc,
        signals,
        causal_note: CAUSAL_NOTE,
    }
}

fn sigmoid(x: f64) -> f64 {
    1.0 / (1.0 + (-x).exp())
}

/// Real-time causal probability forecast combining Stoikov Microprice, 5-level weighted book imbalance,
/// online intraday regime classification (Trend / High-Tight Accum / Range / Distribution),
/// VWAP/CVD momentum, and pre-open daily CYQ/MA context.
pub fn compute_realtime_forecast(
    points: &[IntradayPoint],
    micro: &IntradayMicrostructure,
    ob: Option<&OrderBookSnapshot>,
    daily: Option<&DailyContextLevels>,
    prev_close: f64,
    is_index: bool,
) -> RealtimeForecast {
    const FORECAST_NOTE: &str =
        "实时概率预测函数融合 Stoikov 微价格、5档加权盘口失衡、分时均价/CVD动能与盘前日线CYQ语境，输出条件概率估计（非确定性价格点位保证，请结合下方历史相似K-NN扇形带交叉印证）。";

    if points.is_empty() {
        return RealtimeForecast {
            intraday_regime: "MEAN_REVERT_RANGE",
            intraday_regime_cn: "数据不足",
            microprice: None,
            microprice_bias_bps: None,
            weighted_book_imbalance_pct: None,
            prob_continue_up_pct: 50.0,
            prob_limit_up_pct: 0.0,
            prob_fade_risk_pct: 50.0,
            drivers: Vec::new(),
            forecast_note: FORECAST_NOTE,
        };
    }

    let n = points.len();
    let last = &points[n - 1];
    let base_prev = if prev_close > 0.0 { prev_close } else { points[0].price };
    let pct_chg = if base_prev > 0.0 {
        (last.price / base_prev - 1.0) * 100.0
    } else {
        0.0
    };

    // 1. Stoikov Microprice & Exponentially Weighted 5-Level Order Book Imbalance
    let (microprice, microprice_bias_bps, weighted_book_imbalance_pct) = if let Some(book) = ob {
        let b1 = book.bids.first();
        let a1 = book.asks.first();
        let (mp, bias) = match (b1, a1) {
            (Some(b), Some(a)) if b.price > 0.0 && a.price > 0.0 && b.lots + a.lots > 0 => {
                let mid = (b.price + a.price) * 0.5;
                let mp_v = (a.price * (b.lots as f64) + b.price * (a.lots as f64))
                    / ((b.lots + a.lots) as f64);
                let bps = if mid > 0.0 { (mp_v / mid - 1.0) * 10_000.0 } else { 0.0 };
                (Some(round_n(mp_v, 4)), Some(round_n(bps, 1)))
            }
            _ => (None, None),
        };
        let weights = [1.0, 0.70, 0.50, 0.35, 0.25];
        let mut w_bid = 0.0;
        let mut w_ask = 0.0;
        for (k, &w) in weights.iter().enumerate() {
            if let Some(b) = book.bids.get(k) {
                w_bid += w * (b.lots.max(0) as f64);
            }
            if let Some(a) = book.asks.get(k) {
                w_ask += w * (a.lots.max(0) as f64);
            }
        }
        let w_imb = if w_bid + w_ask > 0.0 {
            Some(round_n((w_bid - w_ask) / (w_bid + w_ask) * 100.0, 1))
        } else {
            None
        };
        (mp, bias, w_imb)
    } else {
        (None, None, None)
    };

    // 2. Online Intraday Regime Classifier
    let recent_15_vol = if n >= 15 {
        let s: f64 = points[n - 15..n].iter().map(|p| p.volume_lots.max(0) as f64).sum();
        s / 15.0
    } else {
        micro.avg_minute_vol_lots.max(1.0)
    };
    let vol_contraction = if micro.avg_minute_vol_lots > 0.0 {
        recent_15_vol / micro.avg_minute_vol_lots
    } else {
        1.0
    };
    let daily_uptrend = daily
        .and_then(|d| d.ma5.zip(d.ma20).map(|(m5, m20)| m5 > m20 && d.prev_close > m20))
        .unwrap_or(false);
    let at_limit_up = ob
        .and_then(|b| b.limit_up_price)
        .map(|lu| !is_index && last.price >= lu - 0.005)
        .unwrap_or(false);

    let (intraday_regime, intraday_regime_cn) = if at_limit_up
        || (pct_chg >= 4.0 && micro.close_vs_vwap_pct >= 1.2 && micro.above_vwap_ratio_pct >= 65.0)
    {
        if vol_contraction <= 0.65 && !at_limit_up && micro.pullback_from_high_pct >= -3.8 {
            ("HIGH_TIGHT_ACCUM", "高位缩量蓄势·防卖飞")
        } else {
            ("STRONG_TREND_SURGE", "强趋势主升·均价强托")
        }
    } else if micro.close_vs_vwap_pct >= 0.8
        && micro.above_vwap_ratio_pct >= 58.0
        && vol_contraction <= 0.60
        && micro.pullback_from_high_pct >= -3.2
    {
        ("HIGH_TIGHT_ACCUM", "高位缩量蓄势·观察二波")
    } else if micro.trapped_vol_ratio_pct >= 68.0
        || (micro.close_vs_vwap_pct <= -0.8 && micro.pullback_from_high_pct <= -3.0)
    {
        ("DISTRIBUTION_FADE", "高位派发/弱势阴跌")
    } else {
        ("MEAN_REVERT_RANGE", "震荡均值回归·适合做T")
    };

    // 3. Standardized Log-Odds Probability Scores (transparent additive linear drivers)
    let mut drivers: Vec<String> = Vec::new();
    let mut z_up = 0.0_f64;

    // Driver A: VWAP stance & intraday above-vwap persistence
    let vwap_term = (micro.close_vs_vwap_pct / 2.2).clamp(-1.4, 1.4)
        + ((micro.above_vwap_ratio_pct - 50.0) / 40.0).clamp(-0.9, 0.9);
    z_up += vwap_term * 0.65;
    if micro.close_vs_vwap_pct >= 1.0 {
        drivers.push(format!("站稳VWAP上方 {:+.2}%（全天 {:.0}% 时段居均价上）", micro.close_vs_vwap_pct, micro.above_vwap_ratio_pct));
    } else if micro.close_vs_vwap_pct <= -0.8 {
        drivers.push(format!("受制于VWAP下方 {:+.2}%，当日套牢盘 {:.1}%", micro.close_vs_vwap_pct, micro.trapped_vol_ratio_pct));
    }

    // Driver B: CVD & trapped volume pressure
    let trap_term = ((50.0 - micro.trapped_vol_ratio_pct) / 35.0).clamp(-1.2, 1.2);
    z_up += trap_term * 0.55;
    if micro.cvd_end_lots > 0 {
        z_up += 0.35;
    } else if micro.cvd_end_lots < 0 {
        z_up -= 0.35;
    }

    // Driver C: Stoikov Microprice + 5-level weighted book imbalance + Outer/Inner ratio
    if let Some(bps) = microprice_bias_bps {
        z_up += (bps / 12.0).clamp(-0.6, 0.6);
    }
    if let Some(imb) = weighted_book_imbalance_pct {
        z_up += (imb / 65.0).clamp(-0.6, 0.6);
        if imb.abs() >= 30.0 {
            drivers.push(format!(
                "五档加权委比 {:+.1}%{}",
                imb,
                microprice_bias_bps
                    .map(|b| format!("（Stoikov微价偏离 {:+.1}bps）", b))
                    .unwrap_or_default()
            ));
        }
    }
    if let Some(out_r) = ob.and_then(|b| b.outer_ratio_pct) {
        z_up += ((out_r - 50.0) / 14.0).clamp(-0.7, 0.7);
        if out_r >= 55.0 || out_r <= 45.0 {
            drivers.push(format!("主动外盘占比 {:.1}%（{}）", out_r, if out_r >= 55.0 { "买盘主动" } else { "卖盘偏重" }));
        }
    }

    // Driver D: Pre-open Daily Context (Trend & CYQ winner%)
    if daily_uptrend {
        z_up += 0.35;
        drivers.push("日线均线多头（MA5>MA20）提供趋势顺风".to_string());
    }
    if let Some(w) = daily.and_then(|d| d.cyq_winner_pct) {
        if w >= 75.0 {
            z_up += 0.25;
        } else if w <= 18.0 {
            z_up -= 0.35;
            drivers.push(format!("盘前日线CYQ获利盘仅 {:.1}%，上方解套抛压重", w));
        }
    }

    let prob_continue_up_pct = if at_limit_up {
        round_n(85.0 + ob.and_then(|b| b.seal_amount_yi).unwrap_or(0.0).min(1.2) * 10.0, 1).min(97.0)
    } else {
        round_n(sigmoid(z_up) * 100.0, 1)
    };

    // Fade / Bull-Trap Risk Probability
    let mut z_fade = -0.35 - z_up * 0.65;
    if micro.max_up_dev_vwap_pct >= 3.5 && micro.pullback_from_high_pct <= -2.5 {
        z_fade += 0.95;
    }
    if micro.trapped_vol_ratio_pct >= 72.0 {
        z_fade += 0.85;
    }
    if intraday_regime == "HIGH_TIGHT_ACCUM" {
        z_fade -= 0.75;
        drivers.push(format!("近15分钟缩量至 {:.2}x 均量且回撤浅，判定高位蓄势而非派发", vol_contraction));
    }
    let prob_fade_risk_pct = if at_limit_up {
        let seal_yi = ob.and_then(|b| b.seal_amount_yi).unwrap_or(0.0);
        round_n((22.0 - seal_yi * 14.0).clamp(4.0, 35.0), 1)
    } else {
        round_n(sigmoid(z_fade) * 100.0, 1)
    };

    // Intraday Limit-Up Probability (only meaningful for stocks, not indices)
    let prob_limit_up_pct = if is_index {
        0.0
    } else if at_limit_up {
        round_n(100.0 - prob_fade_risk_pct * 0.6, 1).clamp(70.0, 98.0)
    } else if let Some(lu) = ob.and_then(|b| b.limit_up_price) {
        let dist_to_lu_pct = if last.price > 0.0 {
            (lu / last.price - 1.0) * 100.0
        } else {
            10.0
        };
        if dist_to_lu_pct >= 7.5 || pct_chg < 0.0 {
            round_n((sigmoid(-3.2 - dist_to_lu_pct * 0.35) * 100.0).clamp(0.5, 6.0), 1)
        } else {
            let z_lu = 1.6 - dist_to_lu_pct * 0.72 + (micro.close_vs_vwap_pct * 0.22).clamp(-0.8, 1.0)
                + if intraday_regime == "STRONG_TREND_SURGE" || intraday_regime == "HIGH_TIGHT_ACCUM" { 0.55 } else { -0.45 }
                + ob.and_then(|b| b.outer_ratio_pct).map(|r| (r - 50.0) * 0.05).unwrap_or(0.0);
            round_n((sigmoid(z_lu) * 100.0).clamp(1.0, 88.0), 1)
        }
    } else {
        0.0
    };

    RealtimeForecast {
        intraday_regime,
        intraday_regime_cn,
        microprice,
        microprice_bias_bps,
        weighted_book_imbalance_pct,
        prob_continue_up_pct,
        prob_limit_up_pct,
        prob_fade_risk_pct,
        drivers,
        forecast_note: FORECAST_NOTE,
    }
}

fn parse_order_book_from_qt(
    qt: Option<&Vec<serde_json::Value>>,
    price: f64,
    total_amount: Option<f64>,
    is_index: bool,
) -> Option<OrderBookSnapshot> {
    if is_index {
        return None;
    }
    let arr = qt?;
    let s = |idx: usize| -> Option<&str> { arr.get(idx).and_then(|v| v.as_str()) };
    let f = |idx: usize| -> Option<f64> { s(idx).and_then(|v| v.parse::<f64>().ok()) };
    let i = |idx: usize| -> i64 { s(idx).and_then(|v| v.parse::<f64>().ok()).unwrap_or(0.0).round() as i64 };

    let mut bids = Vec::with_capacity(5);
    let mut asks = Vec::with_capacity(5);
    for lvl in 0..5 {
        let bp = f(9 + lvl * 2).unwrap_or(0.0);
        let bl = i(10 + lvl * 2).max(0);
        bids.push(OrderLevel { price: bp, lots: bl });
        let ap = f(19 + lvl * 2).unwrap_or(0.0);
        let al = i(20 + lvl * 2).max(0);
        asks.push(OrderLevel { price: ap, lots: al });
    }
    let bid_total_lots: i64 = bids.iter().map(|l| l.lots).sum();
    let ask_total_lots: i64 = asks.iter().map(|l| l.lots).sum();
    let order_imbalance_pct = if bid_total_lots + ask_total_lots > 0 {
        Some(round_n(
            ((bid_total_lots - ask_total_lots) as f64) / ((bid_total_lots + ask_total_lots) as f64) * 100.0,
            1,
        ))
    } else {
        None
    };

    let outer_lots = i(7).max(0);
    let inner_lots = i(8).max(0);
    let outer_ratio_pct = if outer_lots + inner_lots > 0 {
        Some(round_n((outer_lots as f64) / ((outer_lots + inner_lots) as f64) * 100.0, 1))
    } else {
        None
    };

    let limit_up_price = f(47).filter(|v| *v > 0.0);
    let limit_down_price = f(48).filter(|v| *v > 0.0);
    let seal_amount_yi = if let Some(lu) = limit_up_price {
        if price >= lu - 0.005 && bids[0].lots > 0 {
            Some(round_n(bids[0].price * (bids[0].lots as f64) * 100.0 / 1e8, 3))
        } else if let Some(ld) = limit_down_price {
            if price <= ld + 0.005 && asks[0].lots > 0 {
                Some(-round_n(asks[0].price * (asks[0].lots as f64) * 100.0 / 1e8, 3))
            } else {
                None
            }
        } else {
            None
        }
    } else {
        None
    };
    let seal_to_amount_pct = match (seal_amount_yi, total_amount) {
        (Some(sy), Some(amt)) if amt > 0.0 => Some(round_n((sy.abs() * 1e8) / amt * 100.0, 1)),
        _ => None,
    };

    let raw_ts = s(30).unwrap_or("");
    let quote_time = if raw_ts.len() >= 14 {
        format!("{}:{}:{}", &raw_ts[8..10], &raw_ts[10..12], &raw_ts[12..14])
    } else {
        raw_ts.to_string()
    };

    Some(OrderBookSnapshot {
        quote_time,
        bids,
        asks,
        bid_total_lots,
        ask_total_lots,
        order_imbalance_pct,
        outer_lots,
        inner_lots,
        outer_ratio_pct,
        limit_up_price,
        limit_down_price,
        seal_amount_yi,
        seal_to_amount_pct,
        turnover_pct: f(38),
        vol_ratio: f(49),
        float_mv_yi: f(44),
    })
}

pub(crate) fn resolve_tc_code(db_path: &Path, raw: &str) -> Result<(String, String), String> {
    let q = raw.trim();
    if q.is_empty() {
        return Err("Empty query".to_string());
    }
    let lower = q.to_lowercase();

    match lower.as_str() {
        "sh000001" | "000001.sh" | "上证指数" | "上证" | "大盘" => {
            return Ok(("000001.SH".to_string(), "sh000001".to_string()));
        }
        "sz399001" | "399001.sz" | "深证成指" | "深成指" => {
            return Ok(("399001.SZ".to_string(), "sz399001".to_string()));
        }
        "sz399006" | "399006.sz" | "创业板指" | "创业板" => {
            return Ok(("399006.SZ".to_string(), "sz399006".to_string()));
        }
        "sh000300" | "000300.sh" | "沪深300" => {
            return Ok(("000300.SH".to_string(), "sh000300".to_string()));
        }
        _ => {}
    }

    if lower.len() == 8
        && (lower.starts_with("sh") || lower.starts_with("sz"))
        && lower[2..].chars().all(|c| c.is_ascii_digit())
    {
        let suffix = if lower.starts_with("sh") { "SH" } else { "SZ" };
        return Ok((format!("{}.{suffix}", &lower[2..]), lower));
    }

    let upper = q.to_uppercase();
    if upper.len() == 9 && (upper.ends_with(".SH") || upper.ends_with(".SZ")) {
        let sym = &upper[..6];
        if sym.chars().all(|c| c.is_ascii_digit()) {
            let prefix = if upper.ends_with(".SH") { "sh" } else { "sz" };
            return Ok((upper.clone(), format!("{prefix}{sym}")));
        }
    }

    let con = open_readonly(db_path)?;
    let sym_pad = if q.chars().all(|c| c.is_ascii_digit()) && q.len() <= 6 {
        format!("{:0>6}", q)
    } else {
        upper.split('.').next().unwrap_or(&upper).to_string()
    };

    let ts_code: String = con
        .query_row(
            "SELECT ts_code FROM stock_basic
             WHERE ts_code = ? OR symbol = ? OR name = ? OR name LIKE ?
             ORDER BY CASE WHEN ts_code = ? OR symbol = ? OR name = ? THEN 0 ELSE 1 END, ts_code
             LIMIT 1",
            duckdb::params![upper, sym_pad, q, format!("%{q}%"), upper, sym_pad, q],
            |r| r.get(0),
        )
        .map_err(|_| format!("未找到股票或指数：{q}"))?;

    let parts: Vec<&str> = ts_code.split('.').collect();
    if parts.len() != 2 {
        return Err(format!("Unsupported ts_code format: {ts_code}"));
    }
    let tc_code = format!("{}{}", parts[1].to_lowercase(), parts[0]);
    Ok((ts_code, tc_code))
}

pub fn query_intraday(db_path: &Path, query: &str) -> Result<IntradayResponse, String> {
    let (ts_code, tc_code) = resolve_tc_code(db_path, query)?;
    let url = format!("https://web.ifzq.gtimg.cn/appstock/app/minute/query?code={tc_code}");

    let cfg = ureq::Agent::config_builder()
        .timeout_global(Some(Duration::from_secs(8)))
        .build();
    let agent = ureq::Agent::new_with_config(cfg);
    let mut resp = agent
        .get(&url)
        .header("User-Agent", "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36")
        .header("Referer", "https://gu.qq.com/")
        .call()
        .map_err(|e| format!("拉取实时分时行情失败: {e}"))?;

    let body = resp
        .body_mut()
        .read_to_string()
        .map_err(|e| format!("读取分时响应失败: {e}"))?;

    let root: serde_json::Value =
        serde_json::from_str(&body).map_err(|e| format!("解析分时 JSON 失败: {e}"))?;

    let entry = root
        .get("data")
        .and_then(|d| d.get(&tc_code))
        .ok_or_else(|| format!("分时数据源未返回 {tc_code}"))?;

    let data_obj = entry
        .get("data")
        .ok_or_else(|| format!("分时数据缺少 data 字段: {tc_code}"))?;

    let trade_date = data_obj.get("date").and_then(|v| v.as_str()).unwrap_or("").to_string();

    let qt = entry.get("qt").and_then(|q| q.get(&tc_code)).and_then(|v| v.as_array());
    let qt_str = |idx: usize| -> Option<&str> { qt.and_then(|arr| arr.get(idx)).and_then(|v| v.as_str()) };
    let qt_f64 = |idx: usize| -> Option<f64> { qt_str(idx).and_then(|s| s.parse::<f64>().ok()) };

    let name = qt_str(1).unwrap_or(&ts_code).to_string();
    let prev_close = qt_f64(4)
        .or_else(|| data_obj.get("prec").and_then(|v| v.as_str()).and_then(|s| s.parse::<f64>().ok()))
        .unwrap_or(0.0);
    let live_price = qt_f64(3).unwrap_or(prev_close);
    let open = qt_f64(5);
    let high = qt_f64(33);
    let low = qt_f64(34);
    let pct_chg = qt_f64(32).unwrap_or_else(|| {
        if prev_close > 0.0 {
            ((live_price / prev_close - 1.0) * 10000.0).round() / 100.0
        } else {
            0.0
        }
    });
    let total_amount = qt_f64(37).map(|wan| wan * 10_000.0);

    let is_index = tc_code.starts_with("sh000") || tc_code.starts_with("sz399");
    let raw_lines = data_obj.get("data").and_then(|v| v.as_array()).cloned().unwrap_or_default();

    let mut points = Vec::with_capacity(242);
    let mut prev_cum_vol: i64 = 0;
    let mut run_price_sum = 0.0;

    for val in raw_lines {
        let Some(line) = val.as_str() else { continue };
        let parts: Vec<&str> = line.split_whitespace().collect();
        if parts.len() < 3 {
            continue;
        }
        let hhmm = parts[0];
        if hhmm.len() != 4 || hhmm > "1500" {
            continue;
        }
        let Ok(price) = parts[1].parse::<f64>() else { continue };
        let cum_vol_lots = parts[2].parse::<i64>().unwrap_or(prev_cum_vol);
        let cum_amount = parts.get(3).and_then(|s| s.parse::<f64>().ok()).unwrap_or(0.0);
        let delta_vol = (cum_vol_lots - prev_cum_vol).max(0);
        prev_cum_vol = cum_vol_lots;

        run_price_sum += price;
        let avg_price = if !is_index && cum_vol_lots > 0 && cum_amount > 0.0 {
            let vwap = cum_amount / ((cum_vol_lots as f64) * 100.0);
            if prev_close > 0.0 && (vwap - price).abs() / prev_close < 0.25 {
                (vwap * 10000.0).round() / 10000.0
            } else {
                (run_price_sum / ((points.len() + 1) as f64) * 10000.0).round() / 10000.0
            }
        } else {
            (run_price_sum / ((points.len() + 1) as f64) * 10000.0).round() / 10000.0
        };

        points.push(IntradayPoint {
            time: format!("{}:{}", &hhmm[..2], &hhmm[2..]),
            price,
            avg_price,
            vwap_upper_1: avg_price,
            vwap_lower_1: avg_price,
            vwap_upper_2: avg_price,
            vwap_lower_2: avg_price,
            volume_lots: delta_vol,
            cum_volume_lots: cum_vol_lots,
            cum_amount,
            cum_delta_lots: 0,
        });
    }

    let final_price = if live_price > 0.0 {
        live_price
    } else {
        points.last().map(|p| p.price).unwrap_or(prev_close)
    };
    let microstructure = enrich_and_analyze_microstructure(&mut points, prev_close, is_index);
    let order_book = parse_order_book_from_qt(qt, final_price, total_amount, is_index);
    let trade_date_int = trade_date.parse::<i32>().ok();
    let daily_levels = if is_index {
        None
    } else {
        query_stock_daily_context_before(db_path, &ts_code, trade_date_int)
    };
    let limit_up_price = order_book.as_ref().and_then(|ob| ob.limit_up_price);
    let strategy = compute_causal_intraday_strategies(
        &points,
        prev_close,
        is_index,
        limit_up_price,
        daily_levels.as_ref(),
    );
    let forecast = compute_realtime_forecast(
        &points,
        &microstructure,
        order_book.as_ref(),
        daily_levels.as_ref(),
        prev_close,
        is_index,
    );

    Ok(IntradayResponse {
        ok: true,
        source: "tencent_ifzq",
        ts_code,
        tc_code,
        name,
        trade_date,
        is_trading_session: is_cn_trading_session_now(),
        price: final_price,
        prev_close,
        open,
        high,
        low,
        pct_chg,
        total_amount,
        points,
        microstructure,
        order_book,
        daily_levels,
        strategy,
        forecast,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn mk_points(prices: &[f64], vols: &[i64]) -> Vec<IntradayPoint> {
        let mut cum_v = 0;
        let mut cum_pv = 0.0;
        prices
            .iter()
            .zip(vols.iter())
            .enumerate()
            .map(|(i, (&p, &v))| {
                cum_v += v;
                cum_pv += p * (v as f64);
                let total_m = 9 * 60 + 30 + i;
                let hh = total_m / 60;
                let mm = total_m % 60;
                let ap = if cum_v > 0 { cum_pv / (cum_v as f64) } else { p };
                IntradayPoint {
                    time: format!("{hh:02}:{mm:02}"),
                    price: p,
                    avg_price: ap,
                    vwap_upper_1: ap,
                    vwap_lower_1: ap,
                    vwap_upper_2: ap,
                    vwap_lower_2: ap,
                    volume_lots: v,
                    cum_volume_lots: cum_v,
                    cum_amount: cum_pv * 100.0,
                    cum_delta_lots: 0,
                }
            })
            .collect()
    }

    #[test]
    fn detects_bull_trap_vp_and_wash_vol_while_ignoring_open_auction() {
        let mut prices = vec![10.0; 40];
        let mut vols = vec![100; 40];
        vols[0] = 2000;
        prices[11] = 10.10;
        prices[12] = 10.22;
        prices[13] = 10.35;
        prices[14] = 10.48;
        for i in 15..40 {
            prices[i] = 10.48 - ((i - 14) as f64) * 0.03;
            vols[i] = 160;
        }
        prices[25] = prices[24];
        vols[25] = 1800;

        let mut pts = mk_points(&prices, &vols);
        let ms = enrich_and_analyze_microstructure(&mut pts, 10.0, false);

        assert!(ms.markers.iter().any(|m| m.kind == "BULL_TRAP_SPIKE"));
        assert_eq!(ms.suspect_wash_count, 1);
        assert!(ms.markers.iter().any(|m| m.kind == "SUSPECT_WASH_VOL" && m.index == 25));
        assert!(ms.pattern_tags.iter().any(|t| t.code == "BULL_TRAP_DISTRIBUTION"));
        assert!(!ms.volume_profile.is_empty());
        assert_eq!(ms.sessions.len(), 4);
        assert!(ms.va70_high >= ms.va70_low);
        assert!(pts[20].vwap_upper_2 >= pts[20].vwap_upper_1);
    }

    #[test]
    fn causal_strategy_signals_never_repaint_on_future_bars() {
        // Build an 80-minute intraday trajectory with ORB breakout + overextended spike + fade
        let mut prices = Vec::with_capacity(80);
        let mut vols = Vec::with_capacity(80);
        for i in 0..80 {
            let p = if i <= 15 {
                10.0 + ((i % 4) as f64) * 0.03
            } else if i <= 25 {
                10.12 + ((i - 15) as f64) * 0.04
            } else if i <= 35 {
                10.52 - ((i - 25) as f64) * 0.045
            } else if i <= 48 {
                10.07 + ((i - 35) as f64) * 0.055
            } else {
                10.78 - ((i - 48) as f64) * 0.025
            };
            let v = if i == 17 || i == 36 || i == 47 { 650 } else { 180 };
            prices.push(p);
            vols.push(v);
        }

        let mut full_pts = mk_points(&prices, &vols);
        enrich_and_analyze_microstructure(&mut full_pts, 10.0, false);
        let full_strat = compute_causal_intraday_strategies(&full_pts, 10.0, false, Some(11.0), None);
        assert!(!full_strat.signals.is_empty(), "expected at least one causal signal");

        // Run strictly on the first 50 bars and verify EVERY signal emitted up to index 49 is identical!
        let mut prefix_pts = mk_points(&prices[..50], &vols[..50]);
        enrich_and_analyze_microstructure(&mut prefix_pts, 10.0, false);
        let prefix_strat = compute_causal_intraday_strategies(&prefix_pts, 10.0, false, Some(11.0), None);

        let full_up_to_49: Vec<(usize, &str)> = full_strat
            .signals
            .iter()
            .filter(|s| s.index < 50)
            .map(|s| (s.index, s.strategy_id))
            .collect();
        let prefix_all: Vec<(usize, &str)> = prefix_strat
            .signals
            .iter()
            .map(|s| (s.index, s.strategy_id))
            .collect();
        assert_eq!(full_up_to_49, prefix_all, "causal signals must NEVER repaint when future bars arrive");
    }
}
