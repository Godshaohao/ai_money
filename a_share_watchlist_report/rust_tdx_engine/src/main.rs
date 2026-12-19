mod gbbq;
mod gbbq_keys;

use std::fs::{self, File};
use std::io::BufWriter;
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::time::Instant;

use arrow_array::{Float64Array, Int32Array, Int64Array, RecordBatch, StringArray};
use arrow_schema::{DataType, Field, Schema};
use clap::Parser;
use parquet::arrow::ArrowWriter;
use parquet::basic::{Compression, ZstdLevel};
use parquet::file::properties::WriterProperties;
use rayon::prelude::*;
use serde::Serialize;

const TDX_RECORD_SIZE: usize = 32;
const BATCH_TARGET_ROWS: usize = 500_000;

const CORE_INDEX_STEMS: &[&str] = &[
    "sh000001",
    "sh000016",
    "sh000300",
    "sh000852",
    "sh000905",
    "sz399001",
    "sz399006",
    "sz399300",
];

#[derive(Parser, Debug)]
#[command(name = "tdx_ingest", about = "Parallel Rust parser for Tongdaxin .day and gbbq files to ZSTD Parquet")]
struct Args {
    /// Directory containing extracted market subfolders (sh/, sz/, zs/)
    #[arg(long)]
    input_dir: PathBuf,

    /// Directory to write output Parquet files
    #[arg(long)]
    output_dir: PathBuf,

    /// Comma-separated market subfolders to scan
    #[arg(long, default_value = "sh,sz,zs")]
    markets: String,

    /// Optional path to extracted Tongdaxin gbbq binary file (for adj_factor and share_capital)
    #[arg(long)]
    gbbq_file: Option<PathBuf>,

    /// Emit JSON summary to stdout
    #[arg(long)]
    json: bool,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum AssetCategory {
    Stock,
    CoreIndex,
    SectorIndex,
}

struct ParsedFile {
    category: AssetCategory,
    symbol: String,
    ts_code: String,
    market: String,
    board: String,
    asset_type: String,
    trade_dates: Vec<i32>,
    opens: Vec<f64>,
    highs: Vec<f64>,
    lows: Vec<f64>,
    closes: Vec<f64>,
    amounts: Vec<f64>,
    volumes: Vec<i64>,
    raw_bytes: u64,
}

#[derive(Serialize)]
struct IngestSummary {
    ok: bool,
    elapsed_ms: u128,
    parse_ms: u128,
    gbbq_decrypt_ms: u128,
    adj_compute_ms: u128,
    write_ms: u128,
    files_scanned: usize,
    files_parsed: usize,
    total_raw_bytes: u64,
    stock_files: usize,
    stock_rows: usize,
    index_files: usize,
    index_rows: usize,
    board_files: usize,
    board_rows: usize,
    corporate_action_rows: usize,
    share_capital_rows: usize,
    adj_factor_rows: usize,
    total_rows: usize,
    latest_trade_date: Option<i32>,
    rows_per_sec: f64,
    mb_per_sec: f64,
    output_dir: String,
}

fn classify_instrument(stem_lower: &str, market_dir: &str) -> (AssetCategory, String, String, String, String, String) {
    let market_upper = market_dir.to_uppercase();
    let code = if stem_lower.len() > 2
        && (stem_lower.starts_with("sh") || stem_lower.starts_with("sz") || stem_lower.starts_with("bj"))
    {
        &stem_lower[2..]
    } else {
        stem_lower
    };

    if market_dir == "zs" {
        let ts_code = format!("{}.TDX", code);
        return (
            AssetCategory::SectorIndex,
            code.to_string(),
            ts_code,
            "ZS".to_string(),
            "SECTOR_INDEX".to_string(),
            "sector_index".to_string(),
        );
    }

    if CORE_INDEX_STEMS.contains(&stem_lower) {
        let ts_code = format!("{}.{}", code, market_upper);
        return (
            AssetCategory::CoreIndex,
            code.to_string(),
            ts_code,
            market_upper,
            "INDEX".to_string(),
            "index".to_string(),
        );
    }

    let board = if stem_lower.starts_with("sh600")
        || stem_lower.starts_with("sh601")
        || stem_lower.starts_with("sh603")
        || stem_lower.starts_with("sh605")
    {
        "SH_MAIN"
    } else if stem_lower.starts_with("sz000")
        || stem_lower.starts_with("sz001")
        || stem_lower.starts_with("sz002")
        || stem_lower.starts_with("sz003")
    {
        "SZ_MAIN"
    } else if stem_lower.starts_with("sz300") || stem_lower.starts_with("sz301") {
        "CHINEXT"
    } else if stem_lower.starts_with("sh688") || stem_lower.starts_with("sh689") {
        "STAR"
    } else if stem_lower.starts_with("bj") {
        "BSE"
    } else {
        "OTHER"
    };

    let ts_code = format!("{}.{}", code, market_upper);
    (
        AssetCategory::Stock,
        code.to_string(),
        ts_code,
        market_upper,
        board.to_string(),
        "stock".to_string(),
    )
}

fn parse_day_file(path: &Path, market_dir: &str) -> Option<ParsedFile> {
    let raw = fs::read(path).ok()?;
    let raw_len = raw.len();
    if raw_len < TDX_RECORD_SIZE || raw_len % TDX_RECORD_SIZE != 0 {
        return None;
    }

    let stem_lower = path.file_stem()?.to_str()?.to_lowercase();
    let (category, symbol, ts_code, market, board, asset_type) =
        classify_instrument(&stem_lower, market_dir);

    let n = raw_len / TDX_RECORD_SIZE;
    let mut trade_dates = Vec::with_capacity(n);
    let mut opens = Vec::with_capacity(n);
    let mut highs = Vec::with_capacity(n);
    let mut lows = Vec::with_capacity(n);
    let mut closes = Vec::with_capacity(n);
    let mut amounts = Vec::with_capacity(n);
    let mut volumes = Vec::with_capacity(n);

    for chunk in raw.chunks_exact(TDX_RECORD_SIZE) {
        let date = u32::from_le_bytes([chunk[0], chunk[1], chunk[2], chunk[3]]) as i32;
        if !(19900101..=21001231).contains(&date) {
            continue;
        }
        let open_i = u32::from_le_bytes([chunk[4], chunk[5], chunk[6], chunk[7]]);
        let high_i = u32::from_le_bytes([chunk[8], chunk[9], chunk[10], chunk[11]]);
        let low_i = u32::from_le_bytes([chunk[12], chunk[13], chunk[14], chunk[15]]);
        let close_i = u32::from_le_bytes([chunk[16], chunk[17], chunk[18], chunk[19]]);
        let amount_f = f32::from_le_bytes([chunk[20], chunk[21], chunk[22], chunk[23]]);
        let vol_i = u32::from_le_bytes([chunk[24], chunk[25], chunk[26], chunk[27]]);

        trade_dates.push(date);
        opens.push((open_i as f64) / 100.0);
        highs.push((high_i as f64) / 100.0);
        lows.push((low_i as f64) / 100.0);
        closes.push((close_i as f64) / 100.0);
        amounts.push(amount_f as f64);
        volumes.push(vol_i as i64);
    }

    if trade_dates.is_empty() {
        return None;
    }

    Some(ParsedFile {
        category,
        symbol,
        ts_code,
        market,
        board,
        asset_type,
        trade_dates,
        opens,
        highs,
        lows,
        closes,
        amounts,
        volumes,
        raw_bytes: raw_len as u64,
    })
}

fn bar_schema() -> Arc<Schema> {
    Arc::new(Schema::new(vec![
        Field::new("ts_code", DataType::Utf8, false),
        Field::new("symbol", DataType::Utf8, false),
        Field::new("market", DataType::Utf8, false),
        Field::new("board", DataType::Utf8, false),
        Field::new("trade_date", DataType::Int32, false),
        Field::new("open", DataType::Float64, false),
        Field::new("high", DataType::Float64, false),
        Field::new("low", DataType::Float64, false),
        Field::new("close", DataType::Float64, false),
        Field::new("amount", DataType::Float64, false),
        Field::new("volume", DataType::Int64, false),
    ]))
}

fn summary_schema() -> Arc<Schema> {
    Arc::new(Schema::new(vec![
        Field::new("ts_code", DataType::Utf8, false),
        Field::new("symbol", DataType::Utf8, false),
        Field::new("market", DataType::Utf8, false),
        Field::new("board", DataType::Utf8, false),
        Field::new("asset_type", DataType::Utf8, false),
        Field::new("first_date", DataType::Int32, false),
        Field::new("last_date", DataType::Int32, false),
        Field::new("bar_count", DataType::Int32, false),
        Field::new("latest_close", DataType::Float64, false),
        Field::new("latest_amount", DataType::Float64, false),
        Field::new("latest_volume", DataType::Int64, false),
    ]))
}

fn writer_props() -> WriterProperties {
    WriterProperties::builder()
        .set_compression(Compression::ZSTD(ZstdLevel::try_new(3).expect("valid zstd level")))
        .set_max_row_group_size(BATCH_TARGET_ROWS)
        .build()
}

fn write_bar_parquet(path: &Path, files: &[&ParsedFile]) -> Result<usize, Box<dyn std::error::Error + Send + Sync>> {
    let schema = bar_schema();
    let tmp_path = path.with_extension("parquet.tmp");
    let file = File::create(&tmp_path)?;
    let buf_writer = BufWriter::with_capacity(4 * 1024 * 1024, file);
    let mut writer = ArrowWriter::try_new(buf_writer, schema.clone(), Some(writer_props()))?;

    let mut ts_codes: Vec<&str> = Vec::with_capacity(BATCH_TARGET_ROWS);
    let mut symbols: Vec<&str> = Vec::with_capacity(BATCH_TARGET_ROWS);
    let mut markets: Vec<&str> = Vec::with_capacity(BATCH_TARGET_ROWS);
    let mut boards: Vec<&str> = Vec::with_capacity(BATCH_TARGET_ROWS);
    let mut dates: Vec<i32> = Vec::with_capacity(BATCH_TARGET_ROWS);
    let mut opens: Vec<f64> = Vec::with_capacity(BATCH_TARGET_ROWS);
    let mut highs: Vec<f64> = Vec::with_capacity(BATCH_TARGET_ROWS);
    let mut lows: Vec<f64> = Vec::with_capacity(BATCH_TARGET_ROWS);
    let mut closes: Vec<f64> = Vec::with_capacity(BATCH_TARGET_ROWS);
    let mut amounts: Vec<f64> = Vec::with_capacity(BATCH_TARGET_ROWS);
    let mut volumes: Vec<i64> = Vec::with_capacity(BATCH_TARGET_ROWS);

    let mut total_rows = 0usize;

    let flush = |writer: &mut ArrowWriter<BufWriter<File>>,
                 ts_codes: &mut Vec<&str>,
                 symbols: &mut Vec<&str>,
                 markets: &mut Vec<&str>,
                 boards: &mut Vec<&str>,
                 dates: &mut Vec<i32>,
                 opens: &mut Vec<f64>,
                 highs: &mut Vec<f64>,
                 lows: &mut Vec<f64>,
                 closes: &mut Vec<f64>,
                 amounts: &mut Vec<f64>,
                 volumes: &mut Vec<i64>|
     -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
        if dates.is_empty() {
            return Ok(());
        }
        let batch = RecordBatch::try_new(
            schema.clone(),
            vec![
                Arc::new(StringArray::from(ts_codes.clone())),
                Arc::new(StringArray::from(symbols.clone())),
                Arc::new(StringArray::from(markets.clone())),
                Arc::new(StringArray::from(boards.clone())),
                Arc::new(Int32Array::from(std::mem::take(dates))),
                Arc::new(Float64Array::from(std::mem::take(opens))),
                Arc::new(Float64Array::from(std::mem::take(highs))),
                Arc::new(Float64Array::from(std::mem::take(lows))),
                Arc::new(Float64Array::from(std::mem::take(closes))),
                Arc::new(Float64Array::from(std::mem::take(amounts))),
                Arc::new(Int64Array::from(std::mem::take(volumes))),
            ],
        )?;
        writer.write(&batch)?;
        ts_codes.clear();
        symbols.clear();
        markets.clear();
        boards.clear();
        Ok(())
    };

    for pf in files {
        let len = pf.trade_dates.len();
        total_rows += len;
        ts_codes.extend(std::iter::repeat(pf.ts_code.as_str()).take(len));
        symbols.extend(std::iter::repeat(pf.symbol.as_str()).take(len));
        markets.extend(std::iter::repeat(pf.market.as_str()).take(len));
        boards.extend(std::iter::repeat(pf.board.as_str()).take(len));
        dates.extend_from_slice(&pf.trade_dates);
        opens.extend_from_slice(&pf.opens);
        highs.extend_from_slice(&pf.highs);
        lows.extend_from_slice(&pf.lows);
        closes.extend_from_slice(&pf.closes);
        amounts.extend_from_slice(&pf.amounts);
        volumes.extend_from_slice(&pf.volumes);

        if dates.len() >= BATCH_TARGET_ROWS {
            flush(
                &mut writer,
                &mut ts_codes,
                &mut symbols,
                &mut markets,
                &mut boards,
                &mut dates,
                &mut opens,
                &mut highs,
                &mut lows,
                &mut closes,
                &mut amounts,
                &mut volumes,
            )?;
        }
    }

    flush(
        &mut writer,
        &mut ts_codes,
        &mut symbols,
        &mut markets,
        &mut boards,
        &mut dates,
        &mut opens,
        &mut highs,
        &mut lows,
        &mut closes,
        &mut amounts,
        &mut volumes,
    )?;

    writer.close()?;
    fs::rename(&tmp_path, path)?;
    Ok(total_rows)
}

fn write_summary_parquet(path: &Path, files: &[ParsedFile]) -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
    let schema = summary_schema();
    let tmp_path = path.with_extension("parquet.tmp");
    let file = File::create(&tmp_path)?;
    let buf_writer = BufWriter::with_capacity(1024 * 1024, file);
    let mut writer = ArrowWriter::try_new(buf_writer, schema.clone(), Some(writer_props()))?;

    let ts_codes: Vec<&str> = files.iter().map(|f| f.ts_code.as_str()).collect();
    let symbols: Vec<&str> = files.iter().map(|f| f.symbol.as_str()).collect();
    let markets: Vec<&str> = files.iter().map(|f| f.market.as_str()).collect();
    let boards: Vec<&str> = files.iter().map(|f| f.board.as_str()).collect();
    let asset_types: Vec<&str> = files.iter().map(|f| f.asset_type.as_str()).collect();
    let first_dates: Vec<i32> = files.iter().map(|f| *f.trade_dates.first().unwrap_or(&0)).collect();
    let last_dates: Vec<i32> = files.iter().map(|f| *f.trade_dates.last().unwrap_or(&0)).collect();
    let bar_counts: Vec<i32> = files.iter().map(|f| f.trade_dates.len() as i32).collect();
    let latest_closes: Vec<f64> = files.iter().map(|f| *f.closes.last().unwrap_or(&0.0)).collect();
    let latest_amounts: Vec<f64> = files.iter().map(|f| *f.amounts.last().unwrap_or(&0.0)).collect();
    let latest_volumes: Vec<i64> = files.iter().map(|f| *f.volumes.last().unwrap_or(&0)).collect();

    let batch = RecordBatch::try_new(
        schema,
        vec![
            Arc::new(StringArray::from(ts_codes)),
            Arc::new(StringArray::from(symbols)),
            Arc::new(StringArray::from(markets)),
            Arc::new(StringArray::from(boards)),
            Arc::new(StringArray::from(asset_types)),
            Arc::new(Int32Array::from(first_dates)),
            Arc::new(Int32Array::from(last_dates)),
            Arc::new(Int32Array::from(bar_counts)),
            Arc::new(Float64Array::from(latest_closes)),
            Arc::new(Float64Array::from(latest_amounts)),
            Arc::new(Int64Array::from(latest_volumes)),
        ],
    )?;
    writer.write(&batch)?;
    writer.close()?;
    fs::rename(&tmp_path, path)?;
    Ok(())
}

fn collect_day_files(dir: &Path, market: &str, out: &mut Vec<(PathBuf, String)>) {
    if let Ok(entries) = fs::read_dir(dir) {
        for entry in entries.flatten() {
            let p = entry.path();
            if p.is_dir() {
                collect_day_files(&p, market, out);
            } else if p.extension().and_then(|e| e.to_str()).map(|e| e.eq_ignore_ascii_case("day")).unwrap_or(false) {
                out.push((p, market.to_string()));
            }
        }
    }
}

fn main() -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
    let total_start = Instant::now();
    let args = Args::parse();
    fs::create_dir_all(&args.output_dir)?;

    let mut file_tasks: Vec<(PathBuf, String)> = Vec::new();
    for market in args.markets.split(',').map(|s| s.trim().to_lowercase()).filter(|s| !s.is_empty()) {
        let market_dir = args.input_dir.join(&market);
        if market_dir.exists() {
            collect_day_files(&market_dir, &market, &mut file_tasks);
        }
    }
    file_tasks.sort_by(|a, b| a.0.cmp(&b.0));
    let files_scanned = file_tasks.len();

    let parse_start = Instant::now();
    let parsed: Vec<ParsedFile> = file_tasks
        .par_iter()
        .filter_map(|(path, market)| parse_day_file(path, market))
        .collect();
    let parse_ms = parse_start.elapsed().as_millis();

    let total_raw_bytes: u64 = parsed.iter().map(|p| p.raw_bytes).sum();
    let latest_trade_date: Option<i32> = parsed.iter().filter_map(|p| p.trade_dates.last().copied()).max();

    let stocks: Vec<&ParsedFile> = parsed.iter().filter(|p| p.category == AssetCategory::Stock).collect();
    let indices: Vec<&ParsedFile> = parsed.iter().filter(|p| p.category == AssetCategory::CoreIndex).collect();
    let boards: Vec<&ParsedFile> = parsed.iter().filter(|p| p.category == AssetCategory::SectorIndex).collect();

    // Optional GBBQ decryption & parallel adj_factor computation (timed separately)
    let mut gbbq_decrypt_ms: u128 = 0;
    let mut adj_compute_ms: u128 = 0;
    let mut gbbq_records: Vec<gbbq::GbbqRecord> = Vec::new();
    let mut adj_series: Vec<gbbq::AdjFactorSeries> = Vec::new();
    if let Some(gbbq_path) = args.gbbq_file.as_ref() {
        if gbbq_path.exists() {
            let dec_start = Instant::now();
            let raw = fs::read(gbbq_path)?;
            gbbq_records = gbbq::parse_gbbq_bytes(&raw)?;
            gbbq_decrypt_ms = dec_start.elapsed().as_millis();

            let adj_start = Instant::now();
            let action_map = gbbq::group_actions_by_ts_code(&gbbq_records);
            adj_series = stocks
                .par_iter()
                .map(|pf| {
                    let acts = action_map.get(pf.ts_code.as_str()).map(|v| v.as_slice()).unwrap_or(&[]);
                    gbbq::compute_stock_adj_factors(&pf.ts_code, &pf.trade_dates, &pf.closes, acts)
                })
                .collect();
            adj_compute_ms = adj_start.elapsed().as_millis();
        }
    }

    let write_start = Instant::now();
    let daily_bar_path = args.output_dir.join("daily_bar.parquet");
    let index_daily_path = args.output_dir.join("index_daily.parquet");
    let board_daily_path = args.output_dir.join("board_daily.parquet");
    let summary_path = args.output_dir.join("instrument_summary.parquet");

    let corp_actions: Vec<&gbbq::GbbqRecord> = gbbq_records.iter().filter(|r| r.category == 1).collect();
    let share_cap_events: Vec<&gbbq::GbbqRecord> = gbbq_records
        .iter()
        .filter(|r| r.category != 1 && (r.v3 > 0.0 || r.v4 > 0.0))
        .collect();
    let has_gbbq = !gbbq_records.is_empty();

    let corp_path = args.output_dir.join("corporate_action.parquet");
    let cap_path = args.output_dir.join("share_capital.parquet");
    let adj_path = args.output_dir.join("adj_factor.parquet");

    let (((stock_res, index_res), (board_res, summary_res)), (corp_res, (cap_res, adj_res))) = rayon::join(
        || {
            rayon::join(
                || {
                    rayon::join(
                        || write_bar_parquet(&daily_bar_path, &stocks),
                        || write_bar_parquet(&index_daily_path, &indices),
                    )
                },
                || {
                    rayon::join(
                        || write_bar_parquet(&board_daily_path, &boards),
                        || write_summary_parquet(&summary_path, &parsed),
                    )
                },
            )
        },
        || {
            rayon::join(
                || {
                    if has_gbbq {
                        gbbq::write_corporate_action_parquet(&corp_path, &corp_actions)
                    } else {
                        Ok(0)
                    }
                },
                || {
                    rayon::join(
                        || {
                            if has_gbbq {
                                gbbq::write_share_capital_parquet(&cap_path, &share_cap_events)
                            } else {
                                Ok(0)
                            }
                        },
                        || {
                            if has_gbbq {
                                gbbq::write_adj_factor_parquet(&adj_path, &adj_series)
                            } else {
                                Ok(0)
                            }
                        },
                    )
                },
            )
        },
    );

    let stock_rows = stock_res?;
    let index_rows = index_res?;
    let board_rows = board_res?;
    summary_res?;
    let corporate_action_rows = corp_res?;
    let share_capital_rows = cap_res?;
    let adj_factor_rows = adj_res?;
    let write_ms = write_start.elapsed().as_millis();

    let elapsed_ms = total_start.elapsed().as_millis();
    let total_rows = stock_rows + index_rows + board_rows;
    let secs = (elapsed_ms.max(1) as f64) / 1000.0;
    let summary = IngestSummary {
        ok: true,
        elapsed_ms,
        parse_ms,
        gbbq_decrypt_ms,
        adj_compute_ms,
        write_ms,
        files_scanned,
        files_parsed: parsed.len(),
        total_raw_bytes,
        stock_files: stocks.len(),
        stock_rows,
        index_files: indices.len(),
        index_rows,
        board_files: boards.len(),
        board_rows,
        corporate_action_rows,
        share_capital_rows,
        adj_factor_rows,
        total_rows,
        latest_trade_date,
        rows_per_sec: (total_rows as f64) / secs,
        mb_per_sec: (total_raw_bytes as f64 / (1024.0 * 1024.0)) / secs,
        output_dir: args.output_dir.to_string_lossy().to_string(),
    };

    if args.json {
        println!("{}", serde_json::to_string_pretty(&summary)?);
    } else {
        println!(
            "Rust TDX ingest OK in {} ms (parse={} ms, gbbq_decrypt={} ms, adj_compute={} ms, write={} ms): {} files -> {} bar rows, {} adj rows, {} corp_actions, {} share_cap",
            summary.elapsed_ms,
            summary.parse_ms,
            summary.gbbq_decrypt_ms,
            summary.adj_compute_ms,
            summary.write_ms,
            summary.files_parsed,
            summary.total_rows,
            summary.adj_factor_rows,
            summary.corporate_action_rows,
            summary.share_capital_rows,
        );
    }
    Ok(())
}
