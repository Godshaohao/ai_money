use std::path::Path;
use std::time::Duration;

use serde::Serialize;

use crate::intraday::{is_cn_trading_session_now, resolve_tc_code};

#[derive(Debug, Clone, Serialize)]
pub struct Bar5m {
    /// Beijing local time formatted "YYYY-MM-DD HH:MM"
    pub time_label: String,
    /// Display-aligned unix timestamp (Beijing wall clock encoded as UTC seconds for lightweight-charts)
    pub time_ts: i64,
    pub open: f64,
    pub high: f64,
    pub low: f64,
    pub close: f64,
    pub volume_lots: f64,
    pub ema20: Option<f64>,
    pub ema60: Option<f64>,
    pub boll_upper: Option<f64>,
    pub boll_lower: Option<f64>,
    pub macd_dif: Option<f64>,
    pub macd_dea: Option<f64>,
    pub macd_hist: Option<f64>,
    pub rsi_12: Option<f64>,
    pub vol_ma20: Option<f64>,
}

#[derive(Debug, Clone, Serialize)]
pub struct SwingPoint {
    pub index: usize,
    pub time_ts: i64,
    pub time_label: String,
    pub price: f64,
    /// "HIGH" | "LOW"
    pub kind: &'static str,
    /// "HH" | "LH" | "HL" | "LL" | "H" | "L"
    pub label: &'static str,
    /// Index at which this pivot was causally frozen (index + right_bars)
    pub confirmed_at: usize,
}

#[derive(Debug, Clone, Serialize)]
pub struct StructureEvent {
    pub index: usize,
    pub time_ts: i64,
    pub time_label: String,
    pub price: f64,
    /// "BOS_UP" | "BOS_DOWN" | "CHOCH_UP" | "CHOCH_DOWN" | "HUB_3BUY" | "HUB_3SELL"
    /// | "SWEEP_LOW" | "SWEEP_HIGH" | "DIV_BULL" | "DIV_BEAR"
    pub code: &'static str,
    pub short_tag: &'static str,
    pub title: &'static str,
    /// "good" | "bad" | "warn" | "info"
    pub tone: &'static str,
    pub detail: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct ChanHub {
    pub start_time_ts: i64,
    pub end_time_ts: i64,
    pub start_label: String,
    pub end_label: String,
    /// Hub lower edge (max of swing lows)
    pub zd: f64,
    /// Hub upper edge (min of swing highs)
    pub zg: f64,
    /// Hub center
    pub mid: f64,
    pub width_pct: f64,
    pub is_latest: bool,
}

#[derive(Debug, Clone, Serialize)]
pub struct FairValueGap {
    pub index: usize,
    pub time_ts: i64,
    pub time_label: String,
    /// "BULL" | "BEAR"
    pub direction: &'static str,
    pub low: f64,
    pub high: f64,
    pub gap_pct: f64,
    pub mitigated: bool,
}

#[derive(Debug, Clone, Serialize)]
pub struct Structure5mSummary {
    /// "UPTREND" | "DOWNTREND" | "RANGE"
    pub trend_state: &'static str,
    pub trend_label_cn: &'static str,
    pub latest_price: f64,
    pub period_ret_pct: f64,
    pub poc_price: f64,
    pub va70_low: f64,
    pub va70_high: f64,
    pub trapped_vol_ratio_pct: f64,
    pub active_hub: Option<ChanHub>,
    pub unmitigated_bull_fvg_count: usize,
    pub unmitigated_bear_fvg_count: usize,
    pub bos_count: usize,
    pub choch_count: usize,
    pub sweep_count: usize,
    pub div_count: usize,
    pub diagnosis: Vec<String>,
}

#[derive(Debug, Clone, Serialize)]
pub struct Structure5mResponse {
    pub ok: bool,
    pub source: &'static str,
    pub ts_code: String,
    pub tc_code: String,
    pub name: String,
    pub period: String,
    pub period_label: &'static str,
    pub is_trading_session: bool,
    pub bars: Vec<Bar5m>,
    pub swings: Vec<SwingPoint>,
    pub hubs: Vec<ChanHub>,
    pub fvgs: Vec<FairValueGap>,
    pub events: Vec<StructureEvent>,
    pub summary: Structure5mSummary,
    pub elapsed_ms: u64,
    pub causal_note: &'static str,
}

fn r2(v: f64) -> f64 {
    (v * 100.0).round() / 100.0
}

fn r3(v: f64) -> f64 {
    (v * 1000.0).round() / 1000.0
}

/// Convert civil date + HH:MM to Unix seconds (treated as UTC so lightweight-charts renders exact Beijing wall clock).
fn ymdhm_to_display_ts(s: &str) -> Option<(i64, String)> {
    if s.len() < 12 {
        return None;
    }
    let y: i64 = s[0..4].parse().ok()?;
    let m: i64 = s[4..6].parse().ok()?;
    let d: i64 = s[6..8].parse().ok()?;
    let hh: i64 = s[8..10].parse().ok()?;
    let mm: i64 = s[10..12].parse().ok()?;

    // Howard Hinnant civil-from-days inverse algorithm
    let y_adj = if m <= 2 { y - 1 } else { y };
    let era = if y_adj >= 0 { y_adj } else { y_adj - 399 } / 400;
    let yoe = y_adj - era * 400;
    let mp = if m > 2 { m - 3 } else { m + 9 };
    let doy = (153 * mp + 2) / 5 + d - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    let days_since_epoch = era * 146097 + doe - 719468;
    let ts = days_since_epoch * 86400 + hh * 3600 + mm * 60;
    let label = format!("{y:04}-{m:02}-{d:02} {hh:02}:{mm:02}");
    Some((ts, label))
}

fn calc_ema(vals: &[f64], period: usize) -> Vec<f64> {
    if vals.is_empty() {
        return Vec::new();
    }
    let alpha = 2.0 / ((period as f64) + 1.0);
    let mut out = Vec::with_capacity(vals.len());
    let mut prev = vals[0];
    out.push(prev);
    for &v in &vals[1..] {
        prev = alpha * v + (1.0 - alpha) * prev;
        out.push(prev);
    }
    out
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

fn calc_rsi(closes: &[f64], period: usize) -> Vec<Option<f64>> {
    let n = closes.len();
    let mut out = vec![None; n];
    if n <= period {
        return out;
    }
    let mut avg_g = 0.0;
    let mut avg_l = 0.0;
    for i in 1..=period {
        let d = closes[i] - closes[i - 1];
        if d > 0.0 {
            avg_g += d;
        } else {
            avg_l += -d;
        }
    }
    avg_g /= period as f64;
    avg_l /= period as f64;
    let to_rsi = |g: f64, l: f64| -> f64 {
        if l <= 1e-12 {
            if g <= 1e-12 { 50.0 } else { 100.0 }
        } else {
            100.0 - 100.0 / (1.0 + g / l)
        }
    };
    out[period] = Some(r2(to_rsi(avg_g, avg_l)));
    let pf = period as f64;
    for i in (period + 1)..n {
        let d = closes[i] - closes[i - 1];
        let g = if d > 0.0 { d } else { 0.0 };
        let l = if d < 0.0 { -d } else { 0.0 };
        avg_g = (avg_g * (pf - 1.0) + g) / pf;
        avg_l = (avg_l * (pf - 1.0) + l) / pf;
        out[i] = Some(r2(to_rsi(avg_g, avg_l)));
    }
    out
}

#[derive(Debug, Clone)]
pub(crate) struct RawBar5m {
    pub time_label: String,
    pub time_ts: i64,
    pub open: f64,
    pub high: f64,
    pub low: f64,
    pub close: f64,
    pub volume_lots: f64,
}

/// Parse Tencent mkline array rows:
/// Exact field order verified live: [0]=YYYYMMDDHHMM, [1]=Open, [2]=Close, [3]=High, [4]=Low, [5]=Volume(lots)
pub(crate) fn parse_tencent_mkline_rows(rows: &[serde_json::Value]) -> Vec<RawBar5m> {
    let mut out = Vec::with_capacity(rows.len());
    for row in rows {
        let Some(arr) = row.as_array() else { continue };
        if arr.len() < 6 {
            continue;
        }
        let Some(tstr) = arr[0].as_str() else { continue };
        let Some((ts, label)) = ymdhm_to_display_ts(tstr) else { continue };
        let f = |idx: usize| -> Option<f64> {
            arr.get(idx).and_then(|v| {
                v.as_str()
                    .and_then(|s| s.parse::<f64>().ok())
                    .or_else(|| v.as_f64())
            })
        };
        let (Some(open), Some(close), Some(high), Some(low)) = (f(1), f(2), f(3), f(4)) else {
            continue;
        };
        let vol = f(5).unwrap_or(0.0).max(0.0);
        if open <= 0.0 || close <= 0.0 || high <= 0.0 || low <= 0.0 {
            continue;
        }
        out.push(RawBar5m {
            time_label: label,
            time_ts: ts,
            open: r3(open),
            high: r3(high.max(open).max(close)),
            low: r3(low.min(open).min(close)),
            close: r3(close),
            volume_lots: r2(vol),
        });
    }
    out
}

/// Strictly causal (non-repainting) 5-minute / multi-timeframe price structure analysis engine.
/// Every pivot requires `right_bars = 2` closed bars after it before being frozen.
/// BOS, CHoCH, Chan Hubs, 3-Buy/3-Sell, FVG, Liquidity Sweeps & 5m Divergences use ONLY past frozen state.
pub(crate) fn analyze_price_structure(
    raw: &[RawBar5m],
) -> (
    Vec<Bar5m>,
    Vec<SwingPoint>,
    Vec<ChanHub>,
    Vec<FairValueGap>,
    Vec<StructureEvent>,
    Structure5mSummary,
) {
    let n = raw.len();
    if n == 0 {
        return (
            Vec::new(),
            Vec::new(),
            Vec::new(),
            Vec::new(),
            Vec::new(),
            Structure5mSummary {
                trend_state: "RANGE",
                trend_label_cn: "数据不足",
                latest_price: 0.0,
                period_ret_pct: 0.0,
                poc_price: 0.0,
                va70_low: 0.0,
                va70_high: 0.0,
                trapped_vol_ratio_pct: 0.0,
                active_hub: None,
                unmitigated_bull_fvg_count: 0,
                unmitigated_bear_fvg_count: 0,
                bos_count: 0,
                choch_count: 0,
                sweep_count: 0,
                div_count: 0,
                diagnosis: Vec::new(),
            },
        );
    }

    let closes: Vec<f64> = raw.iter().map(|b| b.close).collect();
    let vols: Vec<f64> = raw.iter().map(|b| b.volume_lots).collect();
    let ema20_v = calc_ema(&closes, 20);
    let ema60_v = calc_ema(&closes, 60);
    let ma20_v = calc_sma(&closes, 20);
    let vol_ma20_v = calc_sma(&vols, 20);
    let ema12_v = calc_ema(&closes, 12);
    let ema26_v = calc_ema(&closes, 26);
    let dif_v: Vec<f64> = ema12_v.iter().zip(ema26_v.iter()).map(|(a, b)| a - b).collect();
    let dea_v = calc_ema(&dif_v, 9);
    let rsi12_v = calc_rsi(&closes, 12);

    let mut bars = Vec::with_capacity(n);
    for i in 0..n {
        let b = &raw[i];
        let (bu, bl) = if i >= 19 {
            if let Some(mid) = ma20_v[i] {
                let var = closes[i + 1 - 20..=i]
                    .iter()
                    .map(|&c| (c - mid).powi(2))
                    .sum::<f64>()
                    / 20.0;
                let sd = var.sqrt();
                (Some(r3(mid + 2.0 * sd)), Some(r3((mid - 2.0 * sd).max(0.01))))
            } else {
                (None, None)
            }
        } else {
            (None, None)
        };
        let (dif_o, dea_o, hist_o) = if i >= 25 {
            (Some(r3(dif_v[i])), Some(r3(dea_v[i])), Some(r3(2.0 * (dif_v[i] - dea_v[i]))))
        } else {
            (None, None, None)
        };
        bars.push(Bar5m {
            time_label: b.time_label.clone(),
            time_ts: b.time_ts,
            open: b.open,
            high: b.high,
            low: b.low,
            close: b.close,
            volume_lots: b.volume_lots,
            ema20: if i >= 19 { Some(r3(ema20_v[i])) } else { None },
            ema60: if i >= 59 { Some(r3(ema60_v[i])) } else { None },
            boll_upper: bu,
            boll_lower: bl,
            macd_dif: dif_o,
            macd_dea: dea_o,
            macd_hist: hist_o,
            rsi_12: rsi12_v[i],
            vol_ma20: vol_ma20_v[i],
        });
    }

    // Strict causal single-pass state machine (index `i` reads ONLY `0..=i`)
    const LEFT: usize = 3;
    const RIGHT: usize = 2;

    let mut swings: Vec<SwingPoint> = Vec::new();
    let mut fvgs: Vec<FairValueGap> = Vec::new();
    let mut events: Vec<StructureEvent> = Vec::new();
    let mut hubs: Vec<ChanHub> = Vec::new();

    // Causal tracking state
    let mut last_high: Option<SwingPoint> = None;
    let mut prev_high: Option<SwingPoint> = None;
    let mut last_low: Option<SwingPoint> = None;
    let mut prev_low: Option<SwingPoint> = None;
    // Track which confirmed swing index has already been broken so we emit BOS/CHoCH once per level
    let mut broken_high_idx: Option<usize> = None;
    let mut broken_low_idx: Option<usize> = None;
    let mut swept_high_idx: Option<usize> = None;
    let mut swept_low_idx: Option<usize> = None;
    let mut trend_dir: i8 = 0; // 1 = UP, -1 = DOWN, 0 = NEUTRAL
    let mut last_hub_3buy_idx: Option<usize> = None;
    let mut last_hub_3sell_idx: Option<usize> = None;
    let mut current_hub: Option<ChanHub> = None;

    for i in 0..n {
        let cur = &bars[i];
        let v_mult = cur
            .vol_ma20
            .filter(|&vm| vm > 0.0)
            .map(|vm| cur.volume_lots / vm)
            .unwrap_or(1.0);

        // 1. Causal Fair Value Gap detection & mitigation tracking
        for fvg in &mut fvgs {
            if !fvg.mitigated {
                if fvg.direction == "BULL" && cur.low <= fvg.high {
                    fvg.mitigated = true;
                } else if fvg.direction == "BEAR" && cur.high >= fvg.low {
                    fvg.mitigated = true;
                }
            }
        }
        if i >= 2 {
            let b0 = &bars[i - 2];
            let b1 = &bars[i - 1];
            let body1_pct = if b1.open > 0.0 {
                (b1.close - b1.open).abs() / b1.open * 100.0
            } else {
                0.0
            };
            if cur.low > b0.high * 1.0015 && body1_pct >= 0.45 {
                let gp = (cur.low - b0.high) / b0.high * 100.0;
                fvgs.push(FairValueGap {
                    index: i - 1,
                    time_ts: b1.time_ts,
                    time_label: b1.time_label.clone(),
                    direction: "BULL",
                    low: r3(b0.high),
                    high: r3(cur.low),
                    gap_pct: r2(gp),
                    mitigated: false,
                });
            } else if cur.high < b0.low * 0.9985 && body1_pct >= 0.45 {
                let gp = (b0.low - cur.high) / b0.low * 100.0;
                fvgs.push(FairValueGap {
                    index: i - 1,
                    time_ts: b1.time_ts,
                    time_label: b1.time_label.clone(),
                    direction: "BEAR",
                    low: r3(cur.high),
                    high: r3(b0.low),
                    gap_pct: r2(gp),
                    mitigated: false,
                });
            }
        }

        // 2. Causal Pivot Freezing at candidate p = i - RIGHT (requires LEFT prior & RIGHT after)
        if i >= LEFT + RIGHT {
            let p = i - RIGHT;
            let bp = &bars[p];
            let is_hi = (1..=LEFT).all(|k| bars[p - k].high <= bp.high)
                && (1..=RIGHT).all(|k| bars[p + k].high < bp.high);
            let is_lo = (1..=LEFT).all(|k| bars[p - k].low >= bp.low)
                && (1..=RIGHT).all(|k| bars[p + k].low > bp.low);

            if is_hi {
                // Enforce alternation: if last swing is also HIGH, keep the higher one only if strictly higher
                let push_new = match swings.last() {
                    Some(prev_sw) if prev_sw.kind == "HIGH" => false,
                    _ => true,
                };
                if push_new {
                    let lbl = match &last_high {
                        Some(lh) if bp.high > lh.price * 1.001 => "HH",
                        Some(_) => "LH",
                        None => "H",
                    };
                    let sp = SwingPoint {
                        index: p,
                        time_ts: bp.time_ts,
                        time_label: bp.time_label.clone(),
                        price: bp.high,
                        kind: "HIGH",
                        label: lbl,
                        confirmed_at: i,
                    };
                    // 5m Bearish Divergence check against previous confirmed HIGH (spacing 6..=60 bars)
                    if let Some(ref ph) = last_high {
                        let gap_bars = p.saturating_sub(ph.index);
                        if (6..=60).contains(&gap_bars) && bp.high > ph.price * 1.004 {
                            let d1 = bars[ph.index].macd_dif;
                            let d2 = bp.macd_dif;
                            let r1 = bars[ph.index].rsi_12;
                            let r2v = bp.rsi_12;
                            let macd_div = matches!((d1, d2), (Some(a), Some(b)) if a > 0.0 && b < a * 0.90);
                            let rsi_div = matches!((r1, r2v), (Some(a), Some(b)) if a >= 62.0 && b < a - 3.5);
                            if macd_div || rsi_div {
                                let kinds = match (macd_div, rsi_div) {
                                    (true, true) => "MACD+RSI双重顶背离",
                                    (true, false) => "MACD顶背离",
                                    _ => "RSI顶背离",
                                };
                                events.push(StructureEvent {
                                    index: p,
                                    time_ts: bp.time_ts,
                                    time_label: bp.time_label.clone(),
                                    price: bp.high,
                                    code: "DIV_BEAR",
                                    short_tag: "5m顶背",
                                    title: "5分钟波峰顶背离",
                                    tone: "warn",
                                    detail: format!(
                                        "波峰 {}({:.2})→{}({:.2}) 创新高但触发{}（于 {} 确认）",
                                        ph.time_label, ph.price, bp.time_label, bp.high, kinds, cur.time_label
                                    ),
                                });
                            }
                        }
                    }
                    prev_high = last_high.clone();
                    last_high = Some(sp.clone());
                    swings.push(sp);
                }
            } else if is_lo {
                let push_new = match swings.last() {
                    Some(prev_sw) if prev_sw.kind == "LOW" => false,
                    _ => true,
                };
                if push_new {
                    let lbl = match &last_low {
                        Some(ll) if bp.low < ll.price * 0.999 => "LL",
                        Some(_) => "HL",
                        None => "L",
                    };
                    let sp = SwingPoint {
                        index: p,
                        time_ts: bp.time_ts,
                        time_label: bp.time_label.clone(),
                        price: bp.low,
                        kind: "LOW",
                        label: lbl,
                        confirmed_at: i,
                    };
                    // 5m Bullish Divergence check against previous confirmed LOW
                    if let Some(ref pl) = last_low {
                        let gap_bars = p.saturating_sub(pl.index);
                        if (6..=60).contains(&gap_bars) && bp.low < pl.price * 0.996 {
                            let d1 = bars[pl.index].macd_dif;
                            let d2 = bp.macd_dif;
                            let r1 = bars[pl.index].rsi_12;
                            let r2v = bp.rsi_12;
                            let macd_div = matches!((d1, d2), (Some(a), Some(b)) if a < 0.0 && b > a * 0.88);
                            let rsi_div = matches!((r1, r2v), (Some(a), Some(b)) if a <= 38.0 && b > a + 3.5);
                            if macd_div || rsi_div {
                                let kinds = match (macd_div, rsi_div) {
                                    (true, true) => "MACD+RSI双重底背离",
                                    (true, false) => "MACD底背离",
                                    _ => "RSI底背离",
                                };
                                events.push(StructureEvent {
                                    index: p,
                                    time_ts: bp.time_ts,
                                    time_label: bp.time_label.clone(),
                                    price: bp.low,
                                    code: "DIV_BULL",
                                    short_tag: "5m底背",
                                    title: "5分钟波谷底背离",
                                    tone: "good",
                                    detail: format!(
                                        "波谷 {}({:.2})→{}({:.2}) 创新低但触发{}（于 {} 确认）",
                                        pl.time_label, pl.price, bp.time_label, bp.low, kinds, cur.time_label
                                    ),
                                });
                            }
                        }
                    }
                    prev_low = last_low.clone();
                    last_low = Some(sp.clone());
                    swings.push(sp);
                }
            }

            // 3. Update active Chan Consolidation Hub [ZD, ZG] whenever we have >= 2 highs & >= 2 lows
            if let (Some(h1), Some(h2), Some(l1), Some(l2)) =
                (&prev_high, &last_high, &prev_low, &last_low)
            {
                let zg = h1.price.min(h2.price);
                let zd = l1.price.max(l2.price);
                if zg > zd * 1.002 {
                    let s_idx = h1.index.min(l1.index);
                    let e_idx = h2.index.max(l2.index);
                    let width_pct = (zg - zd) / zd * 100.0;
                    if width_pct <= 14.0 {
                        let hub = ChanHub {
                            start_time_ts: bars[s_idx].time_ts,
                            end_time_ts: bars[e_idx].time_ts,
                            start_label: bars[s_idx].time_label.clone(),
                            end_label: bars[e_idx].time_label.clone(),
                            zd: r3(zd),
                            zg: r3(zg),
                            mid: r3((zd + zg) * 0.5),
                            width_pct: r2(width_pct),
                            is_latest: true,
                        };
                        let should_push = hubs
                            .last()
                            .map(|prev| (prev.zd - hub.zd).abs() > 0.01 || (prev.zg - hub.zg).abs() > 0.01)
                            .unwrap_or(true);
                        if should_push {
                            for h in &mut hubs {
                                h.is_latest = false;
                            }
                            hubs.push(hub.clone());
                        }
                        current_hub = Some(hub);
                    }
                }
            }
        }

        // 4. Causal BOS / CHoCH & Liquidity Sweep Detection against confirmed swings
        if let Some(ref lh) = last_high {
            if broken_high_idx != Some(lh.index) && cur.close > lh.price * 1.001 {
                broken_high_idx = Some(lh.index);
                let is_choch = trend_dir == -1;
                trend_dir = 1;
                events.push(StructureEvent {
                    index: i,
                    time_ts: cur.time_ts,
                    time_label: cur.time_label.clone(),
                    price: cur.high,
                    code: if is_choch { "CHOCH_UP" } else { "BOS_UP" },
                    short_tag: if is_choch { "CHoCH↑" } else { "BOS↑" },
                    title: if is_choch {
                        "5m 趋势性质转多 (CHoCH↑)"
                    } else {
                        "5m 多头结构突破 (BOS↑)"
                    },
                    tone: "good",
                    detail: format!(
                        "收盘 {:.2} 有效站上已确认波峰 {:.2}（{}），量能 {:.1}x，{}",
                        cur.close,
                        lh.price,
                        lh.time_label,
                        v_mult,
                        if is_choch { "下降结构首次被破坏" } else { "多头结构顺势延续" }
                    ),
                });
            } else if swept_high_idx != Some(lh.index)
                && cur.high > lh.price * 1.001
                && cur.close < lh.price * 0.999
                && (cur.high - cur.close.max(cur.open)) > (cur.high - cur.low) * 0.40
            {
                swept_high_idx = Some(lh.index);
                events.push(StructureEvent {
                    index: i,
                    time_ts: cur.time_ts,
                    time_label: cur.time_label.clone(),
                    price: cur.high,
                    code: "SWEEP_HIGH",
                    short_tag: "诱多扫",
                    title: "上扫前高诱多回落 (Sweep↑)",
                    tone: "warn",
                    detail: format!(
                        "上影线刺破前高 {:.2} 至 {:.2} 后实体回落收于 {:.2}，警惕假突破派发",
                        lh.price, cur.high, cur.close
                    ),
                });
            }
        }

        if let Some(ref ll) = last_low {
            if broken_low_idx != Some(ll.index) && cur.close < ll.price * 0.999 {
                broken_low_idx = Some(ll.index);
                let is_choch = trend_dir == 1;
                trend_dir = -1;
                events.push(StructureEvent {
                    index: i,
                    time_ts: cur.time_ts,
                    time_label: cur.time_label.clone(),
                    price: cur.low,
                    code: if is_choch { "CHOCH_DOWN" } else { "BOS_DOWN" },
                    short_tag: if is_choch { "CHoCH↓" } else { "BOS↓" },
                    title: if is_choch {
                        "5m 趋势性质转空 (CHoCH↓)"
                    } else {
                        "5m 空头结构破位 (BOS↓)"
                    },
                    tone: "bad",
                    detail: format!(
                        "收盘 {:.2} 有效跌破已确认波谷 {:.2}（{}），量能 {:.1}x，{}",
                        cur.close,
                        ll.price,
                        ll.time_label,
                        v_mult,
                        if is_choch { "上升结构首次转弱破位" } else { "空头下行结构延续" }
                    ),
                });
            } else if swept_low_idx != Some(ll.index)
                && cur.low < ll.price * 0.999
                && cur.close > ll.price * 1.001
                && (cur.close.min(cur.open) - cur.low) > (cur.high - cur.low) * 0.40
            {
                swept_low_idx = Some(ll.index);
                events.push(StructureEvent {
                    index: i,
                    time_ts: cur.time_ts,
                    time_label: cur.time_label.clone(),
                    price: cur.low,
                    code: "SWEEP_LOW",
                    short_tag: "洗盘扫",
                    title: "下扫前低假跌破回收 (Sweep↓)",
                    tone: "good",
                    detail: format!(
                        "下影线瞬间刺破前低 {:.2} 至 {:.2} 后收回 {:.2}，典型打止损洗盘承接",
                        ll.price, cur.low, cur.close
                    ),
                });
            }
        }

        // 5. Chan Hub 3-Buy / 3-Sell Retest Observations
        if let Some(ref hub) = current_hub {
            if i >= 2 {
                let prev_b = &bars[i - 1];
                // 3-Buy: above ZG, dipped close to ZG without breaking inside deeply, then bullish rebound
                if trend_dir == 1
                    && prev_b.low <= hub.zg * 1.008
                    && prev_b.low >= hub.zg * 0.993
                    && cur.close > hub.zg * 1.003
                    && cur.close > cur.open
                    && cur.close > prev_b.close
                    && last_hub_3buy_idx.map_or(true, |li| i - li >= 18)
                {
                    last_hub_3buy_idx = Some(i);
                    events.push(StructureEvent {
                        index: i,
                        time_ts: cur.time_ts,
                        time_label: cur.time_label.clone(),
                        price: cur.low,
                        code: "HUB_3BUY",
                        short_tag: "三买",
                        title: "5m 中枢上沿回踩不破 (类三买)",
                        tone: "good",
                        detail: format!(
                            "突破中枢 [{:.2}, {:.2}] 后回踩上沿 ZG={:.2} 企稳收阳（现价 {:.2}）",
                            hub.zd, hub.zg, hub.zg, cur.close
                        ),
                    });
                }
                // 3-Sell: below ZD, bounced close to ZD without reclaiming, then bearish turn
                if trend_dir == -1
                    && prev_b.high >= hub.zd * 0.992
                    && prev_b.high <= hub.zd * 1.007
                    && cur.close < hub.zd * 0.997
                    && cur.close < cur.open
                    && cur.close < prev_b.close
                    && last_hub_3sell_idx.map_or(true, |li| i - li >= 18)
                {
                    last_hub_3sell_idx = Some(i);
                    events.push(StructureEvent {
                        index: i,
                        time_ts: cur.time_ts,
                        time_label: cur.time_label.clone(),
                        price: cur.high,
                        code: "HUB_3SELL",
                        short_tag: "三卖",
                        title: "5m 中枢下沿反抽不过 (类三卖)",
                        tone: "bad",
                        detail: format!(
                            "跌破中枢 [{:.2}, {:.2}] 后反抽下沿 ZD={:.2} 遇阻收阴（现价 {:.2}）",
                            hub.zd, hub.zg, hub.zd, cur.close
                        ),
                    });
                }
            }
        }
    }

    // Multi-Day 5m Volume Profile (32 bins)
    let mut min_p = f64::INFINITY;
    let mut max_p = f64::NEG_INFINITY;
    let mut total_vol = 0.0;
    for b in &bars {
        if b.low < min_p {
            min_p = b.low;
        }
        if b.high > max_p {
            max_p = b.high;
        }
        total_vol += b.volume_lots;
    }
    let last_close = bars[n - 1].close;
    let first_open = bars[0].open;
    let period_ret_pct = if first_open > 0.0 {
        r2((last_close / first_open - 1.0) * 100.0)
    } else {
        0.0
    };

    let bins_n = 32usize;
    let span = (max_p - min_p).max(1e-4);
    let step = span / ((bins_n - 1) as f64);
    let mut vp = vec![0.0_f64; bins_n];
    let mut trapped_vol = 0.0_f64;
    for b in &bars {
        let typ = (b.high + b.low + b.close) / 3.0;
        let idx = (((typ - min_p) / step).round() as isize).clamp(0, (bins_n - 1) as isize) as usize;
        vp[idx] += b.volume_lots;
        if typ > last_close + 1e-6 {
            trapped_vol += b.volume_lots;
        }
    }
    let mut poc_idx = 0usize;
    for k in 1..bins_n {
        if vp[k] > vp[poc_idx] {
            poc_idx = k;
        }
    }
    let poc_price = r2(min_p + (poc_idx as f64) * step);
    let mut lo_va = poc_idx;
    let mut hi_va = poc_idx;
    let mut acc_va = vp[poc_idx];
    let target_va = total_vol * 0.70;
    while acc_va < target_va && (lo_va > 0 || hi_va + 1 < bins_n) {
        let lv = if lo_va > 0 { vp[lo_va - 1] } else { -1.0 };
        let rv = if hi_va + 1 < bins_n { vp[hi_va + 1] } else { -1.0 };
        if rv >= lv && hi_va + 1 < bins_n {
            hi_va += 1;
            acc_va += vp[hi_va];
        } else if lo_va > 0 {
            lo_va -= 1;
            acc_va += vp[lo_va];
        } else {
            break;
        }
    }
    let va70_low = r2(min_p + (lo_va as f64) * step);
    let va70_high = r2(min_p + (hi_va as f64) * step);
    let trapped_vol_ratio_pct = if total_vol > 0.0 {
        r2(trapped_vol / total_vol * 100.0)
    } else {
        0.0
    };

    // Keep latest 2 hubs & latest 10 FVGs (prefer unmitigated) & latest 28 events
    if hubs.len() > 2 {
        hubs = hubs[hubs.len() - 2..].to_vec();
    }
    let active_hub = hubs.last().cloned();

    let unmit_bull = fvgs.iter().filter(|f| !f.mitigated && f.direction == "BULL").count();
    let unmit_bear = fvgs.iter().filter(|f| !f.mitigated && f.direction == "BEAR").count();
    let mut keep_fvgs: Vec<FairValueGap> = fvgs.iter().filter(|f| !f.mitigated).cloned().collect();
    if keep_fvgs.len() > 8 {
        keep_fvgs = keep_fvgs[keep_fvgs.len() - 8..].to_vec();
    }

    let bos_count = events.iter().filter(|e| e.code.starts_with("BOS_")).count();
    let choch_count = events.iter().filter(|e| e.code.starts_with("CHOCH_")).count();
    let sweep_count = events.iter().filter(|e| e.code.starts_with("SWEEP_")).count();
    let div_count = events.iter().filter(|e| e.code.starts_with("DIV_")).count();

    let (trend_state, trend_label_cn) = match trend_dir {
        1 => ("UPTREND", "多头上升结构 (HH/HL)"),
        -1 => ("DOWNTREND", "空头下行结构 (LH/LL)"),
        _ => ("RANGE", "中枢震荡整理"),
    };

    // Build concise diagnostic bullets
    let mut diagnosis: Vec<String> = Vec::new();
    diagnosis.push(format!(
        "当前结构判定：【{}】；多日筹码主峰 POC={:.2}（70%区 {:.2}~{:.2}），上方套牢量占比 {:.1}%",
        trend_label_cn, poc_price, va70_low, va70_high, trapped_vol_ratio_pct
    ));
    if let Some(ref hub) = active_hub {
        let pos = if last_close > hub.zg {
            "位于中枢上沿上方（多头强势离开区）"
        } else if last_close < hub.zd {
            "跌破中枢下沿下方（空头破位弱势区）"
        } else {
            "运行于中枢箱体内部（等待方向选择）"
        };
        diagnosis.push(format!(
            "最近活跃缠论中枢 [{:.2}, {:.2}]（振幅 {:.1}%），现价 {:.2} {}",
            hub.zd, hub.zg, hub.width_pct, last_close, pos
        ));
    }
    if let Some(last_ev) = events.last() {
        diagnosis.push(format!(
            "最新结构事件：{} [{}] — {}",
            last_ev.time_label, last_ev.title, last_ev.detail
        ));
    }
    if unmit_bull > 0 || unmit_bear > 0 {
        diagnosis.push(format!(
            "未回补公允价值缺口(FVG)：下方看涨支撑缺口 {} 处 · 上方看跌阻力缺口 {} 处",
            unmit_bull, unmit_bear
        ));
    }

    events.sort_by_key(|e| e.index);
    if events.len() > 28 {
        events = events[events.len() - 28..].to_vec();
    }

    let summary = Structure5mSummary {
        trend_state,
        trend_label_cn,
        latest_price: last_close,
        period_ret_pct,
        poc_price,
        va70_low,
        va70_high,
        trapped_vol_ratio_pct,
        active_hub,
        unmitigated_bull_fvg_count: unmit_bull,
        unmitigated_bear_fvg_count: unmit_bear,
        bos_count,
        choch_count,
        sweep_count,
        div_count,
        diagnosis,
    };

    (bars, swings, hubs, keep_fvgs, events, summary)
}

pub fn query_structure_5m(
    db_path: &Path,
    query: &str,
    period: &str,
    count: usize,
) -> Result<Structure5mResponse, String> {
    let t0 = std::time::Instant::now();
    let (ts_code, tc_code) = resolve_tc_code(db_path, query)?;
    let (eff_period, period_label) = match period.trim().to_lowercase().as_str() {
        "m15" | "15m" | "15" => ("m15", "15分钟结构"),
        "m30" | "30m" | "30" => ("m30", "30分钟结构"),
        "m60" | "60m" | "60" => ("m60", "60分钟结构"),
        _ => ("m5", "5分钟结构"),
    };
    let eff_count = count.clamp(120, 640);
    let url = format!(
        "https://ifzq.gtimg.cn/appstock/app/kline/mkline?param={tc_code},{eff_period},,{eff_count}"
    );

    let cfg = ureq::Agent::config_builder()
        .timeout_global(Some(Duration::from_secs(8)))
        .build();
    let agent = ureq::Agent::new_with_config(cfg);
    let mut resp = agent
        .get(&url)
        .header("User-Agent", "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36")
        .header("Referer", "https://gu.qq.com/")
        .call()
        .map_err(|e| format!("拉取{period_label}K线失败: {e}"))?;
    let body = resp
        .body_mut()
        .read_to_string()
        .map_err(|e| format!("读取{period_label}响应失败: {e}"))?;
    let root: serde_json::Value =
        serde_json::from_str(&body).map_err(|e| format!("解析{period_label} JSON 失败: {e}"))?;

    let entry = root
        .get("data")
        .and_then(|d| d.get(&tc_code))
        .ok_or_else(|| format!("数据源未返回 {tc_code} {eff_period}"))?;
    let name = entry
        .get("qt")
        .and_then(|q| q.get(&tc_code))
        .and_then(|v| v.as_array())
        .and_then(|arr| arr.get(1))
        .and_then(|v| v.as_str())
        .unwrap_or(&ts_code)
        .to_string();

    let raw_rows = entry
        .get(eff_period)
        .and_then(|v| v.as_array())
        .ok_or_else(|| format!("响应缺少 {eff_period} 数组"))?;
    let raw_bars = parse_tencent_mkline_rows(raw_rows);
    if raw_bars.len() < 15 {
        return Err(format!("{name} 可用 {period_label} K 线不足（仅 {} 根）", raw_bars.len()));
    }

    let (bars, swings, hubs, fvgs, events, summary) = analyze_price_structure(&raw_bars);

    Ok(Structure5mResponse {
        ok: true,
        source: "tencent_mkline",
        ts_code,
        tc_code,
        name,
        period: eff_period.to_string(),
        period_label,
        is_trading_session: is_cn_trading_session_now(),
        bars,
        swings,
        hubs,
        fvgs,
        events,
        summary,
        elapsed_ms: t0.elapsed().as_millis() as u64,
        causal_note: "严格无未来函数（Left=3, Right=2 右窗冻结确认）：所有结构高低点、BOS/CHoCH、缠论中枢、FVG、扫损洗盘与5m背离仅依赖历史已收盘K线，触发后永不漂移重绘；仅供客观结构复盘参考。",
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_tencent_mkline_open_close_high_low_order_accurately() {
        let sample = serde_json::json!([
            ["202612181455", "7.01", "6.98", "7.04", "6.96", "12345.00", {}, "12.3"],
            ["202612181500", "6.98", "7.00", "7.02", "6.95", "24000.00", {}, "24.0"]
        ]);
        let bars = parse_tencent_mkline_rows(sample.as_array().unwrap());
        assert_eq!(bars.len(), 2);
        assert_eq!(bars[0].time_label, "2026-12-18 14:55");
        assert!((bars[0].open - 7.01).abs() < 1e-6);
        assert!((bars[0].close - 6.98).abs() < 1e-6);
        assert!((bars[0].high - 7.04).abs() < 1e-6);
        assert!((bars[0].low - 6.96).abs() < 1e-6);
        assert!(bars[1].time_ts - bars[0].time_ts == 300);
    }

    #[test]
    fn structure_bos_choch_and_swings_never_repaint_on_future_bars() {
        // Synthetic 80-bar 5m trajectory: downtrend -> CHoCH_UP -> uptrend BOS_UP
        let mut raw = Vec::with_capacity(80);
        for i in 0..80 {
            let base = if i < 20 {
                11.0 - (i as f64) * 0.04 + ((i % 6) as f64 - 2.5).abs() * 0.06
            } else if i < 40 {
                10.2 - ((i - 20) as f64) * 0.03 + (((i - 20) % 7) as f64 - 3.0).abs() * 0.07
            } else {
                9.7 + ((i - 40) as f64) * 0.055 + (((i - 40) % 6) as f64 - 2.5).abs() * 0.05
            };
            let ts = 1_797_000_000 + (i as i64) * 300;
            raw.push(RawBar5m {
                time_label: format!("2026-12-18 {:02}:{:02}", 9 + i / 12, (i % 12) * 5),
                time_ts: ts,
                open: r3(base - 0.02),
                high: r3(base + 0.06),
                low: r3(base - 0.06),
                close: r3(base + 0.02),
                volume_lots: 1000.0 + (i as f64) * 10.0,
            });
        }

        let (_, full_sw, _, _, full_ev, _) = analyze_price_structure(&raw);
        let (_, pref_sw, _, _, pref_ev, _) = analyze_price_structure(&raw[..55]);

        // Every swing confirmed at <= 54 must match identically between prefix and full!
        let full_sw_54: Vec<(usize, &str)> = full_sw
            .iter()
            .filter(|s| s.confirmed_at < 55)
            .map(|s| (s.index, s.kind))
            .collect();
        let pref_sw_all: Vec<(usize, &str)> = pref_sw.iter().map(|s| (s.index, s.kind)).collect();
        assert_eq!(full_sw_54, pref_sw_all, "swings must never repaint");

        // Every BOS/CHoCH event at index < 55 must match identically!
        let full_bos_54: Vec<(usize, &str)> = full_ev
            .iter()
            .filter(|e| e.index < 55 && (e.code.starts_with("BOS_") || e.code.starts_with("CHOCH_")))
            .map(|e| (e.index, e.code))
            .collect();
        let pref_bos_all: Vec<(usize, &str)> = pref_ev
            .iter()
            .filter(|e| e.code.starts_with("BOS_") || e.code.starts_with("CHOCH_"))
            .map(|e| (e.index, e.code))
            .collect();
        assert_eq!(full_bos_54, pref_bos_all, "BOS/CHoCH must never repaint");
        assert!(!full_bos_54.is_empty(), "expected BOS/CHoCH events on synthetic trend reversal");
    }
}
