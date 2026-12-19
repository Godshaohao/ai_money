use std::collections::HashMap;
use std::fs::{self, File};
use std::io::BufWriter;
use std::path::Path;
use std::sync::Arc;

use arrow_array::{Float64Array, Int32Array, RecordBatch, StringArray, UInt8Array};
use arrow_schema::{DataType, Field, Schema};
use parquet::arrow::ArrowWriter;
use parquet::basic::{Compression, ZstdLevel};
use parquet::file::properties::WriterProperties;
use rayon::prelude::*;

use crate::gbbq_keys::GBBQ_KEY_WORDS;

const GBBQ_RECORD_SIZE: usize = 29;
const BATCH_TARGET_ROWS: usize = 500_000;

#[derive(Clone, Debug)]
pub struct GbbqRecord {
    pub ts_code: String,
    pub symbol: String,
    pub market: String,
    pub date: i32,
    pub category: u8,
    pub v1: f64, // cat=1: cash_div_per_10; else: prev_float_10k
    pub v2: f64, // cat=1: rights_price;    else: prev_total_10k
    pub v3: f64, // cat=1: bonus_per_10;    else: post_float_10k
    pub v4: f64, // cat=1: rights_per_10;   else: post_total_10k
}

#[derive(Clone, Debug)]
pub struct AdjFactorSeries {
    pub ts_code: String,
    pub trade_dates: Vec<i32>,
    pub hfq_factors: Vec<f64>,
    pub qfq_factors: Vec<f64>,
}

#[inline]
fn decrypt_record(enc: &[u8]) -> [u8; GBBQ_RECORD_SIZE] {
    let mut clear = [0u8; GBBQ_RECORD_SIZE];
    for block_idx in 0..3 {
        let off = block_idx * 8;
        let w0 = u32::from_le_bytes([enc[off], enc[off + 1], enc[off + 2], enc[off + 3]]);
        let w1 = u32::from_le_bytes([enc[off + 4], enc[off + 5], enc[off + 6], enc[off + 7]]);
        let mut num = GBBQ_KEY_WORDS[0x11] ^ w0;
        let mut numold = w1;
        for k in (1..=16).rev() {
            let b3 = (num >> 24) as usize;
            let b2 = ((num >> 16) & 0xff) as usize;
            let b1 = ((num >> 8) & 0xff) as usize;
            let b0 = (num & 0xff) as usize;
            let mut eax = GBBQ_KEY_WORDS[0x112 + b2].wrapping_add(GBBQ_KEY_WORDS[0x12 + b3]);
            eax ^= GBBQ_KEY_WORDS[0x212 + b1];
            eax = eax.wrapping_add(GBBQ_KEY_WORDS[0x312 + b0]);
            eax ^= GBBQ_KEY_WORDS[k];
            let prev = num;
            num = numold ^ eax;
            numold = prev;
        }
        numold ^= GBBQ_KEY_WORDS[0];
        clear[off..off + 4].copy_from_slice(&numold.to_le_bytes());
        clear[off + 4..off + 8].copy_from_slice(&num.to_le_bytes());
    }
    clear[24..29].copy_from_slice(&enc[24..29]);
    clear
}

pub fn parse_gbbq_bytes(raw: &[u8]) -> Result<Vec<GbbqRecord>, Box<dyn std::error::Error + Send + Sync>> {
    if raw.len() < 4 {
        return Err("gbbq file too small".into());
    }
    let count = u32::from_le_bytes([raw[0], raw[1], raw[2], raw[3]]) as usize;
    let payload = &raw[4..];
    let max_records = (payload.len() / GBBQ_RECORD_SIZE).min(count);

    let records: Vec<GbbqRecord> = (0..max_records)
        .into_par_iter()
        .filter_map(|idx| {
            let off = idx * GBBQ_RECORD_SIZE;
            let clear = decrypt_record(&payload[off..off + GBBQ_RECORD_SIZE]);
            let market_id = clear[0];
            let market = match market_id {
                0 => "SZ",
                1 => "SH",
                2 => "BJ",
                _ => return None,
            };
            let raw_code = &clear[1..8];
            let nul_pos = raw_code.iter().position(|&b| b == 0).unwrap_or(raw_code.len());
            let code = std::str::from_utf8(&raw_code[..nul_pos]).ok()?.trim();
            if code.len() != 6 || !code.bytes().all(|b| b.is_ascii_digit()) {
                return None;
            }
            let date = u32::from_le_bytes([clear[8], clear[9], clear[10], clear[11]]) as i32;
            if !(19900101..=21001231).contains(&date) {
                return None;
            }
            let category = clear[12];
            let v1 = f32::from_le_bytes([clear[13], clear[14], clear[15], clear[16]]) as f64;
            let v2 = f32::from_le_bytes([clear[17], clear[18], clear[19], clear[20]]) as f64;
            let v3 = f32::from_le_bytes([clear[21], clear[22], clear[23], clear[24]]) as f64;
            let v4 = f32::from_le_bytes([clear[25], clear[26], clear[27], clear[28]]) as f64;
            if !v1.is_finite() || !v2.is_finite() || !v3.is_finite() || !v4.is_finite() {
                return None;
            }
            Some(GbbqRecord {
                ts_code: format!("{}.{}", code, market),
                symbol: code.to_string(),
                market: market.to_string(),
                date,
                category,
                v1,
                v2,
                v3,
                v4,
            })
        })
        .collect();

    Ok(records)
}

pub fn compute_stock_adj_factors(
    ts_code: &str,
    trade_dates: &[i32],
    closes: &[f64],
    actions: &[&GbbqRecord],
) -> AdjFactorSeries {
    let n = trade_dates.len();
    let mut hfq = vec![1.0_f64; n];
    if n == 0 {
        return AdjFactorSeries {
            ts_code: ts_code.to_string(),
            trade_dates: Vec::new(),
            hfq_factors: Vec::new(),
            qfq_factors: Vec::new(),
        };
    }

    let mut sorted_actions: Vec<&GbbqRecord> = actions.to_vec();
    sorted_actions.sort_by_key(|a| a.date);

    let mut act_idx = 0usize;
    // Skip corporate actions strictly on or before listing day (no prior close to adjust).
    while act_idx < sorted_actions.len() && sorted_actions[act_idx].date <= trade_dates[0] {
        act_idx += 1;
    }

    let mut cum_hfq = 1.0_f64;
    for i in 1..n {
        let prev_close = closes[i - 1];
        let cur_date = trade_dates[i];
        while act_idx < sorted_actions.len() && sorted_actions[act_idx].date <= cur_date {
            let a = sorted_actions[act_idx];
            act_idx += 1;
            if prev_close <= 0.0 {
                continue;
            }
            let cash_div = a.v1 / 10.0;
            let rights_price = a.v2;
            let bonus_ratio = a.v3 / 10.0;
            let rights_ratio = a.v4 / 10.0;
            let denom = 1.0 + bonus_ratio + rights_ratio;
            if denom <= 0.0 {
                continue;
            }
            let xr_price = (prev_close - cash_div + rights_price * rights_ratio) / denom;
            if xr_price > 0.0 {
                let mult = prev_close / xr_price;
                if mult.is_finite() && mult > 0.0 {
                    cum_hfq *= mult;
                }
            }
        }
        hfq[i] = cum_hfq;
    }

    let latest_hfq = *hfq.last().unwrap_or(&1.0);
    let qfq: Vec<f64> = if latest_hfq > 0.0 {
        hfq.iter().map(|&f| f / latest_hfq).collect()
    } else {
        vec![1.0; n]
    };

    AdjFactorSeries {
        ts_code: ts_code.to_string(),
        trade_dates: trade_dates.to_vec(),
        hfq_factors: hfq,
        qfq_factors: qfq,
    }
}

fn writer_props() -> WriterProperties {
    WriterProperties::builder()
        .set_compression(Compression::ZSTD(ZstdLevel::try_new(3).expect("valid zstd level")))
        .set_max_row_group_size(BATCH_TARGET_ROWS)
        .build()
}

pub fn write_corporate_action_parquet(
    path: &Path,
    actions: &[&GbbqRecord],
) -> Result<usize, Box<dyn std::error::Error + Send + Sync>> {
    let schema = Arc::new(Schema::new(vec![
        Field::new("ts_code", DataType::Utf8, false),
        Field::new("symbol", DataType::Utf8, false),
        Field::new("market", DataType::Utf8, false),
        Field::new("ex_date", DataType::Int32, false),
        Field::new("category", DataType::UInt8, false),
        Field::new("cash_div_per_10", DataType::Float64, false),
        Field::new("rights_price", DataType::Float64, false),
        Field::new("bonus_per_10", DataType::Float64, false),
        Field::new("rights_per_10", DataType::Float64, false),
    ]));
    let tmp_path = path.with_extension("parquet.tmp");
    let file = File::create(&tmp_path)?;
    let mut writer = ArrowWriter::try_new(BufWriter::with_capacity(2 * 1024 * 1024, file), schema.clone(), Some(writer_props()))?;

    let batch = RecordBatch::try_new(
        schema,
        vec![
            Arc::new(StringArray::from(actions.iter().map(|r| r.ts_code.as_str()).collect::<Vec<_>>())),
            Arc::new(StringArray::from(actions.iter().map(|r| r.symbol.as_str()).collect::<Vec<_>>())),
            Arc::new(StringArray::from(actions.iter().map(|r| r.market.as_str()).collect::<Vec<_>>())),
            Arc::new(Int32Array::from(actions.iter().map(|r| r.date).collect::<Vec<_>>())),
            Arc::new(UInt8Array::from(actions.iter().map(|r| r.category).collect::<Vec<_>>())),
            Arc::new(Float64Array::from(actions.iter().map(|r| r.v1).collect::<Vec<_>>())),
            Arc::new(Float64Array::from(actions.iter().map(|r| r.v2).collect::<Vec<_>>())),
            Arc::new(Float64Array::from(actions.iter().map(|r| r.v3).collect::<Vec<_>>())),
            Arc::new(Float64Array::from(actions.iter().map(|r| r.v4).collect::<Vec<_>>())),
        ],
    )?;
    writer.write(&batch)?;
    writer.close()?;
    fs::rename(&tmp_path, path)?;
    Ok(actions.len())
}

pub fn write_share_capital_parquet(
    path: &Path,
    events: &[&GbbqRecord],
) -> Result<usize, Box<dyn std::error::Error + Send + Sync>> {
    let schema = Arc::new(Schema::new(vec![
        Field::new("ts_code", DataType::Utf8, false),
        Field::new("symbol", DataType::Utf8, false),
        Field::new("market", DataType::Utf8, false),
        Field::new("change_date", DataType::Int32, false),
        Field::new("category", DataType::UInt8, false),
        Field::new("prev_float_10k", DataType::Float64, false),
        Field::new("prev_total_10k", DataType::Float64, false),
        Field::new("post_float_10k", DataType::Float64, false),
        Field::new("post_total_10k", DataType::Float64, false),
    ]));
    let tmp_path = path.with_extension("parquet.tmp");
    let file = File::create(&tmp_path)?;
    let mut writer = ArrowWriter::try_new(BufWriter::with_capacity(2 * 1024 * 1024, file), schema.clone(), Some(writer_props()))?;

    let batch = RecordBatch::try_new(
        schema,
        vec![
            Arc::new(StringArray::from(events.iter().map(|r| r.ts_code.as_str()).collect::<Vec<_>>())),
            Arc::new(StringArray::from(events.iter().map(|r| r.symbol.as_str()).collect::<Vec<_>>())),
            Arc::new(StringArray::from(events.iter().map(|r| r.market.as_str()).collect::<Vec<_>>())),
            Arc::new(Int32Array::from(events.iter().map(|r| r.date).collect::<Vec<_>>())),
            Arc::new(UInt8Array::from(events.iter().map(|r| r.category).collect::<Vec<_>>())),
            Arc::new(Float64Array::from(events.iter().map(|r| r.v1).collect::<Vec<_>>())),
            Arc::new(Float64Array::from(events.iter().map(|r| r.v2).collect::<Vec<_>>())),
            Arc::new(Float64Array::from(events.iter().map(|r| r.v3).collect::<Vec<_>>())),
            Arc::new(Float64Array::from(events.iter().map(|r| r.v4).collect::<Vec<_>>())),
        ],
    )?;
    writer.write(&batch)?;
    writer.close()?;
    fs::rename(&tmp_path, path)?;
    Ok(events.len())
}

pub fn write_adj_factor_parquet(
    path: &Path,
    series_list: &[AdjFactorSeries],
) -> Result<usize, Box<dyn std::error::Error + Send + Sync>> {
    let schema = Arc::new(Schema::new(vec![
        Field::new("ts_code", DataType::Utf8, false),
        Field::new("trade_date", DataType::Int32, false),
        Field::new("hfq_factor", DataType::Float64, false),
        Field::new("qfq_factor", DataType::Float64, false),
    ]));
    let tmp_path = path.with_extension("parquet.tmp");
    let file = File::create(&tmp_path)?;
    let mut writer = ArrowWriter::try_new(BufWriter::with_capacity(4 * 1024 * 1024, file), schema.clone(), Some(writer_props()))?;

    let mut ts_codes: Vec<&str> = Vec::with_capacity(BATCH_TARGET_ROWS);
    let mut dates: Vec<i32> = Vec::with_capacity(BATCH_TARGET_ROWS);
    let mut hfqs: Vec<f64> = Vec::with_capacity(BATCH_TARGET_ROWS);
    let mut qfqs: Vec<f64> = Vec::with_capacity(BATCH_TARGET_ROWS);
    let mut total_rows = 0usize;

    let flush = |writer: &mut ArrowWriter<BufWriter<File>>,
                 ts_codes: &mut Vec<&str>,
                 dates: &mut Vec<i32>,
                 hfqs: &mut Vec<f64>,
                 qfqs: &mut Vec<f64>|
     -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
        if dates.is_empty() {
            return Ok(());
        }
        let batch = RecordBatch::try_new(
            schema.clone(),
            vec![
                Arc::new(StringArray::from(ts_codes.clone())),
                Arc::new(Int32Array::from(std::mem::take(dates))),
                Arc::new(Float64Array::from(std::mem::take(hfqs))),
                Arc::new(Float64Array::from(std::mem::take(qfqs))),
            ],
        )?;
        writer.write(&batch)?;
        ts_codes.clear();
        Ok(())
    };

    for s in series_list {
        let len = s.trade_dates.len();
        total_rows += len;
        ts_codes.extend(std::iter::repeat(s.ts_code.as_str()).take(len));
        dates.extend_from_slice(&s.trade_dates);
        hfqs.extend_from_slice(&s.hfq_factors);
        qfqs.extend_from_slice(&s.qfq_factors);
        if dates.len() >= BATCH_TARGET_ROWS {
            flush(&mut writer, &mut ts_codes, &mut dates, &mut hfqs, &mut qfqs)?;
        }
    }
    flush(&mut writer, &mut ts_codes, &mut dates, &mut hfqs, &mut qfqs)?;

    writer.close()?;
    fs::rename(&tmp_path, path)?;
    Ok(total_rows)
}

pub fn group_actions_by_ts_code<'a>(records: &'a [GbbqRecord]) -> HashMap<&'a str, Vec<&'a GbbqRecord>> {
    let mut map: HashMap<&'a str, Vec<&'a GbbqRecord>> = HashMap::new();
    for rec in records {
        if rec.category == 1 {
            map.entry(rec.ts_code.as_str()).or_default().push(rec);
        }
    }
    map
}
