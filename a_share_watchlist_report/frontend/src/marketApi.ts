export type MarketHealth = {
  ok: boolean;
  engine: string;
  read_only: boolean;
  duckdb_version: string;
  db_path: string;
  latest_trade_date: number | null;
  tables_count: number;
};

export type OverviewPoint = {
  trade_date: number;
  cycle_state: string | null;
  cycle_label_cn: string | null;
  up_count: number;
  down_count: number;
  up_ratio: number | null;
  median_ret_1d: number | null;
  total_amount: number | null;
  limit_up_count: number;
  limit_down_count: number;
  first_board_count: number;
  second_board_count: number;
  third_plus_board_count: number;
  max_streak: number;
  first_to_second_rate: number | null;
  second_to_third_rate: number | null;
  prev_limit_up_next_ret: number | null;
  above_ma20_ratio: number | null;
  loss_effect_index: number | null;
  profit_effect_index: number | null;
  loss_regime: string | null;
  loss_regime_cn: string | null;
  a_kill_count: number | null;
  recent_strong_count: number | null;
  a_kill_avg_dd_5d: number | null;
  a_kill_worst_dd_5d: number | null;
  worst_a_kill_ts_code: string | null;
  worst_a_kill_name: string | null;
  recent_strong_limit_down_count: number | null;
  recent_strong_one_word_ld_count: number | null;
  score_akill_spread: number | null;
  score_akill_depth: number | null;
  score_nuclear_ld: number | null;
  score_relay_loss: number | null;
  score_streak_freeze: number | null;
  rule_reason: string | null;
};

export type MarketOverviewResponse = {
  ok: boolean;
  engine: string;
  as_of_date: number;
  latest: OverviewPoint | null;
  structure_warnings: string[];
  series: OverviewPoint[];
};

export type AKillEventRow = {
  trade_date: number;
  ts_code: string;
  symbol: string;
  name: string | null;
  board: string;
  close: number;
  ret_1d: number | null;
  amount: number;
  turnover_rate: number | null;
  turnover_sum_5d: number | null;
  dd_from_5d_high: number;
  dd_from_10d_high: number | null;
  dd_from_20d_high: number | null;
  hist_max_streak_20d: number;
  limit_down_cnt_5d: number;
  one_word_ld_cnt_5d: number;
  down_limit_streak: number;
  is_limit_down_today: boolean;
  is_one_word_ld_today: boolean;
  a_kill_severity: string;
};

export type LossEffectEmpiricalRow = {
  regime: string;
  regime_cn: string;
  days: number;
  avg_loss_effect_idx: number | null;
  avg_akill_cnt: number | null;
  avg_akill_dd5d_pct: number | null;
  next_day_median_ret_pct: number | null;
  next_day_lu_premium_pct: number | null;
  next_day_1to2_rate_pct: number | null;
  hs300_fwd_5d_pct: number | null;
};

export type LossEffectResponse = {
  ok: boolean;
  as_of_date: number;
  latest: OverviewPoint | null;
  series: OverviewPoint[];
  top_a_kill_stocks: AKillEventRow[];
  empirical_validation_2018_now: LossEffectEmpiricalRow[] | null;
};

export type BoardStateRow = {
  trade_date: number;
  board_id: string;
  board_name: string;
  board_type: string;
  board_state: string;
  board_state_cn: string;
  ret_1d: number | null;
  ret_5d: number | null;
  ret_20d: number | null;
  rs_vs_hs300_5d: number | null;
  pct_rank_5d: number | null;
  rank_change_5d: number | null;
  amount_ratio_5d: number | null;
  persistence_5d: number | null;
  up_ratio: number | null;
  limit_up_count: number | null;
  leader_ts_code: string | null;
  leader_name: string | null;
  state_reason: string | null;
};

export type DomainDigest = {
  domain: string;
  lead_board: BoardStateRow | null;
};

export type BoardsResponse = {
  ok: boolean;
  trade_date: number;
  board_type: string;
  state_filter: string;
  state_distribution: Record<string, number>;
  fixed_nine_domains: DomainDigest[];
  items: BoardStateRow[];
};

export type LeaderCandidateRow = {
  trade_date: number;
  ts_code: string;
  symbol: string;
  name: string | null;
  board: string;
  leader_role: string;
  role_label_cn: string;
  role_rank: number;
  close: number;
  ret_1d: number | null;
  ret_5d: number | null;
  ret_20d: number | null;
  amount: number;
  turnover_rate: number | null;
  turnover_sum_5d: number | null;
  float_mv: number | null;
  streak_limit_up: number;
  related_board_name: string | null;
  evidence: string | null;
  risk_flags: string | null;
};

export type LadderRow = {
  ts_code: string;
  symbol: string;
  name: string | null;
  board: string;
  close: number;
  pct_chg: number | null;
  amount: number;
  turnover_rate: number | null;
  streak_count: number;
  prev_streak_count: number;
  promoted: boolean;
  first_limit_time: string | null;
  break_count: number | null;
  seal_amount: number | null;
};

export type LeadersResponse = {
  ok: boolean;
  trade_date: number;
  has_pit_board_snapshot: boolean;
  role_counts: Record<string, number>;
  candidates: LeaderCandidateRow[];
  ladder: LadderRow[];
};

export type CyqBin = {
  price: number;
  weight_pct: number;
  is_profit: boolean;
};

export type CyqSummary = {
  lookback_bars: number;
  winner_ratio_pct: number;
  avg_cost: number;
  price_vs_avg_cost_pct: number;
  poc_price: number;
  upper_resistance_peak: number | null;
  cost_90_low: number;
  cost_90_high: number;
  conc_90_pct: number;
  cost_70_low: number;
  cost_70_high: number;
  conc_70_pct: number;
  bins: CyqBin[];
  diagnosis: string[];
};

export type EnrichedDailyBar = {
  trade_date: number;
  open: number;
  high: number;
  low: number;
  close: number;
  amount: number;
  volume: number;
  ret_1d: number | null;
  ret_5d: number | null;
  ret_20d: number | null;
  ma5: number | null;
  ma10: number | null;
  ma20: number | null;
  ma60: number | null;
  boll_mid: number | null;
  boll_upper: number | null;
  boll_lower: number | null;
  macd_dif: number | null;
  macd_dea: number | null;
  macd_hist: number | null;
  kdj_k: number | null;
  kdj_d: number | null;
  kdj_j: number | null;
  rsi_6: number | null;
  rsi_12: number | null;
  rsi_24: number | null;
  vol_ma5: number | null;
  vol_ma20: number | null;
  turnover_rate: number | null;
  float_mv: number | null;
  drawdown_from_20d_high: number | null;
  vol_ratio_5d: number | null;
  streak_limit_up: number;
  is_limit_up: boolean;
  is_limit_down: boolean;
  is_one_word_ld: boolean;
  breakout_20d: boolean;
};

export type AlphaBetaMetrics = {
  benchmark_code: string;
  benchmark_name: string;
  window_days: number;
  sample_days: number;
  alpha_ann_pct: number;
  beta: number;
  upside_beta: number | null;
  downside_beta: number | null;
  beta_asymmetry: number | null;
  ivol_ann_pct: number;
  info_ratio: number | null;
  r_squared: number;
  corr: number;
  lead_lag_score: number | null;
  style_label: string;
};

export type DailySignalEvent = {
  trade_date: number;
  price: number;
  code: string;
  short_tag: string;
  title: string;
  severity: "critical" | "warn" | "good" | "info";
  category: "DIVERGENCE" | "STRUCTURE" | "MARGIN";
  detail: string;
};

export type StockMarginSummary = {
  as_of_date: number;
  margin_balance_yi: number;
  margin_buy_yi: number;
  margin_net_buy_1d_yi: number | null;
  margin_net_buy_5d_yi: number | null;
  short_balance_yi: number | null;
  margin_to_float_mv_pct: number | null;
  margin_buy_to_amount_pct: number | null;
  crowding_label: string;
  trap_warning: string | null;
};

export type StockDetailResponse = {
  ok: boolean;
  stock: {
    ts_code: string;
    symbol: string;
    name: string | null;
    market: string;
    board: string;
    is_st: boolean;
    list_status: string;
  };
  boards: Array<{
    board_id: string;
    name: string | null;
    board_type: string | null;
    snapshot_date: number;
  }>;
  bars: EnrichedDailyBar[];
  cyq?: CyqSummary | null;
  alpha_beta_market?: AlphaBetaMetrics | null;
  alpha_beta_market_120d?: AlphaBetaMetrics | null;
  alpha_beta_board?: AlphaBetaMetrics | null;
  margin?: StockMarginSummary | null;
  major_signals?: DailySignalEvent[];
  recent_a_kill_events: AKillEventRow[];
};

export type ScanRow = {
  ts_code: string;
  symbol: string;
  name: string | null;
  board: string;
  close: number;
  ret_1d: number | null;
  ret_5d: number | null;
  ret_20d: number | null;
  ret_20d_pct_rank: number | null;
  amount: number;
  vol_ratio_5d: number | null;
  turnover_rate: number | null;
  float_mv: number | null;
  drawdown_from_20d_high: number | null;
  streak_limit_up: number;
  above_ma20: boolean | null;
  breakout_20d: boolean | null;
};

export type ScanResponse = {
  ok: boolean;
  trade_date: number;
  sort_by: string;
  items: ScanRow[];
};

export type ReturnSummary = {
  trades: number;
  win_rate_pct: number | null;
  mean_net_ret_pct: number | null;
  median_net_ret_pct: number | null;
  profit_factor: number | null;
  max_loss_pct: number | null;
  max_gain_pct: number | null;
  std_ret_pct: number | null;
  sharpe_per_trade: number | null;
};

export type BacktestResponse = {
  ok: boolean;
  engine: string;
  strategy: string;
  strategy_name: string;
  category: string;
  description: string;
  extra_note: string | null;
  start_date: number;
  end_date: number;
  hold_days: number;
  oos_split_date: number;
  max_loss_effect: number | null;
  costs: {
    commission_rate: number;
    stamp_duty_rate: number;
    slippage_rate: number;
    round_trip_cost_pct: number;
  };
  execution_audit: {
    total_signals: number;
    filled_trades: number;
    blocked_limit_up_open: number;
    blocked_suspended: number;
    blocked_no_exit_horizon: number;
    delayed_limit_down_exits: number;
    fill_rate_pct: number;
  };
  overall: ReturnSummary;
  in_sample: ReturnSummary;
  out_of_sample: ReturnSummary;
  by_market_cycle: Record<string, ReturnSummary>;
  by_loss_regime: Record<string, ReturnSummary>;
  horizon_sweep: Array<{
    hold_days: number;
    filled_trades: number;
    win_rate_pct: number | null;
    mean_net_ret_pct: number | null;
    median_net_ret_pct: number | null;
    profit_factor: number | null;
    sharpe_per_trade: number | null;
  }>;
  elapsed_ms: number;
};

export type ArenaStrategyRow = {
  strategy: string;
  strategy_name: string;
  category: string;
  description: string;
  extra_note: string | null;
  round_trip_cost_pct: number;
  total_signals: number;
  filled_trades: number;
  fill_rate_pct: number;
  blocked_limit_up_open: number;
  overall: ReturnSummary;
  in_sample: ReturnSummary;
  out_of_sample: ReturnSummary;
  elapsed_ms: number;
};

export type BacktestCompareResponse = {
  ok: boolean;
  engine: string;
  start_date: number;
  end_date: number;
  hold_days: number;
  oos_split_date: number;
  max_loss_effect: number | null;
  strategies: ArenaStrategyRow[];
  total_elapsed_ms: number;
};

async function getJson<T>(url: string): Promise<T> {
  const res = await fetch(url);
  if (!res.ok) {
    let msg = `请求失败 (${res.status})`;
    try {
      const body = (await res.json()) as { error?: string };
      if (body.error) msg = body.error;
    } catch {
      // ignore json parse failure
    }
    throw new Error(msg);
  }
  return (await res.json()) as T;
}

export function fetchMarketHealth() {
  return getJson<MarketHealth>("/api/market/health");
}

export function fetchMarketOverview(days = 20, date = "latest") {
  const p = new URLSearchParams({ days: String(days), date });
  return getJson<MarketOverviewResponse>(`/api/market/overview?${p}`);
}

export function fetchLossEffect(days = 20, topAkill = 20, empirical = true, date = "latest") {
  const p = new URLSearchParams({
    days: String(days),
    top_akill: String(topAkill),
    empirical: empirical ? "true" : "false",
    date
  });
  return getJson<LossEffectResponse>(`/api/market/loss-effect?${p}`);
}

export function fetchMarketBoards(boardType = "industry", state = "all", date = "latest", limit = 40) {
  const p = new URLSearchParams({ board_type: boardType, state, date, limit: String(limit) });
  return getJson<BoardsResponse>(`/api/market/boards?${p}`);
}

export function fetchMarketLeaders(role = "all", date = "latest", limit = 80) {
  const p = new URLSearchParams({ role, date, limit: String(limit) });
  return getJson<LeadersResponse>(`/api/market/leaders?${p}`);
}

export function fetchMarketStock(query: string, days = 60) {
  const p = new URLSearchParams({ days: String(days) });
  return getJson<StockDetailResponse>(`/api/market/stock/${encodeURIComponent(query)}?${p}`);
}

export function fetchMarketScan(opts: {
  board?: string;
  sort?: string;
  minAmount?: number;
  aboveMa20?: boolean;
  date?: string;
  limit?: number;
}) {
  const p = new URLSearchParams({
    board: opts.board ?? "all",
    sort: opts.sort ?? "ret_20d",
    min_amount: String(opts.minAmount ?? 0),
    above_ma20: opts.aboveMa20 ? "true" : "false",
    date: opts.date ?? "latest",
    limit: String(opts.limit ?? 50)
  });
  return getJson<ScanResponse>(`/api/market/scan?${p}`);
}

export type IntradayPoint = {
  time: string;
  price: number;
  avg_price: number;
  vwap_upper_1?: number;
  vwap_lower_1?: number;
  vwap_upper_2?: number;
  vwap_lower_2?: number;
  volume_lots: number;
  cum_volume_lots: number;
  cum_amount: number;
  cum_delta_lots?: number;
};

export type PriceVolBin = {
  price: number;
  vol_lots: number;
  pct_of_total: number;
  is_above_close: boolean;
};

export type SessionSlice = {
  name: string;
  range: string;
  ret_pct: number | null;
  vol_share_pct: number;
  end_vs_vwap_pct: number | null;
  net_delta_lots: number;
};

export type IntradayMarker = {
  index: number;
  time: string;
  price: number;
  kind: "BULL_TRAP_SPIKE" | "WASHOUT_DIP" | "SUSPECT_WASH_VOL";
  short_tag: string;
  detail: string;
  vol_mult: number;
};

export type IntradayPatternTag = {
  code: string;
  label: string;
  tone: "bad" | "warn" | "good" | "info";
  reason: string;
};

export type IntradayMicrostructure = {
  smart_money_q: number | null;
  smart_money_label: string;
  above_vwap_ratio_pct: number;
  close_vs_vwap_pct: number;
  max_up_dev_vwap_pct: number;
  pullback_from_high_pct: number;
  rebound_from_low_pct: number;
  up_down_vol_ratio: number | null;
  pv_corr: number | null;
  morning_ret_pct: number | null;
  afternoon_ret_pct: number | null;
  apm_diff_pct: number | null;
  avg_minute_vol_lots: number;
  suspect_wash_count: number;
  poc_price?: number;
  va70_low?: number;
  va70_high?: number;
  trapped_vol_ratio_pct?: number;
  volume_profile?: PriceVolBin[];
  sessions?: SessionSlice[];
  cvd_end_lots?: number;
  cvd_divergence?: string;
  rally_drop_slope_ratio?: number | null;
  pattern_tags: IntradayPatternTag[];
  markers: IntradayMarker[];
  boundary_note: string;
};

export type OrderLevel = {
  price: number;
  lots: number;
};

export type OrderBookSnapshot = {
  quote_time: string;
  bids: OrderLevel[];
  asks: OrderLevel[];
  bid_total_lots: number;
  ask_total_lots: number;
  order_imbalance_pct: number | null;
  outer_lots: number;
  inner_lots: number;
  outer_ratio_pct: number | null;
  limit_up_price: number | null;
  limit_down_price: number | null;
  seal_amount_yi: number | null;
  seal_to_amount_pct: number | null;
  turnover_pct: number | null;
  vol_ratio: number | null;
  float_mv_yi: number | null;
};

export type DailyContextLevels = {
  as_of_trade_date: number;
  prev_close: number;
  ma5: number | null;
  ma20: number | null;
  ma60: number | null;
  boll_upper: number | null;
  boll_lower: number | null;
  cyq_poc: number | null;
  cyq_upper_resistance: number | null;
  cyq_avg_cost: number | null;
  cyq_winner_pct: number | null;
};

export type StrategySignal = {
  index: number;
  time: string;
  price: number;
  strategy_id: string;
  strategy_name: string;
  direction: "LONG_WATCH" | "T0_BUY" | "T0_SELL" | "RISK_WATCH";
  short_tag: string;
  reason: string;
  invalidation_price: number | null;
  eval_30m_pct?: number;
  mfe_pct?: number;
  eval_to_close_pct: number;
  is_favorable_30m?: boolean;
  is_favorable_to_close: boolean;
};

export type StrategySummary = {
  orb_high: number | null;
  orb_low: number | null;
  orb_end_time: string;
  long_signal_count: number;
  short_signal_count: number;
  favorable_count: number;
  favorable_30m_count?: number;
  intraday_amp_pct: number;
  t0_cost_threshold_pct: number;
  t0_feasible: boolean;
  simulated_t0_gross_pct: number | null;
  simulated_t0_net_pct: number | null;
  simulated_t0_pair_desc: string | null;
  signals: StrategySignal[];
  causal_note: string;
};

export type RealtimeForecast = {
  intraday_regime: "STRONG_TREND_SURGE" | "HIGH_TIGHT_ACCUM" | "MEAN_REVERT_RANGE" | "DISTRIBUTION_FADE";
  intraday_regime_cn: string;
  microprice: number | null;
  microprice_bias_bps: number | null;
  weighted_book_imbalance_pct: number | null;
  prob_continue_up_pct: number;
  prob_limit_up_pct: number;
  prob_fade_risk_pct: number;
  drivers: string[];
  forecast_note: string;
};

export type IntradayResponse = {
  ok: boolean;
  source: string;
  ts_code: string;
  tc_code: string;
  name: string;
  trade_date: string;
  is_trading_session: boolean;
  price: number;
  prev_close: number;
  open: number | null;
  high: number | null;
  low: number | null;
  pct_chg: number;
  total_amount: number | null;
  points: IntradayPoint[];
  microstructure?: IntradayMicrostructure;
  order_book?: OrderBookSnapshot | null;
  daily_levels?: DailyContextLevels | null;
  strategy?: StrategySummary | null;
  forecast?: RealtimeForecast | null;
};

export type RadarAlert = {
  code: string;
  label: string;
  tone: "good" | "bad" | "warn" | "info";
  detail: string;
};

export type RadarStockItem = {
  ts_code: string;
  tc_code: string;
  symbol: string;
  name: string;
  board: string;
  related_board: string | null;
  prev_streak: number;
  leader_role: string | null;
  ret_5d: number | null;
  quote_time: string;
  price: number;
  prev_close: number;
  open: number;
  high: number;
  low: number;
  vwap: number;
  pct_chg: number;
  open_pct_chg: number;
  price_vs_vwap_pct: number;
  pullback_from_high_pct: number;
  rebound_from_low_pct: number;
  amplitude_pct: number;
  speed_3m_pct: number | null;
  amount_yi: number;
  turnover_pct: number | null;
  vol_ratio: number | null;
  outer_ratio_pct: number | null;
  order_imbalance_pct: number | null;
  limit_up_price: number | null;
  limit_down_price: number | null;
  is_limit_up: boolean;
  ever_limit_up: boolean;
  is_limit_down: boolean;
  seal_amount_yi: number | null;
  seal_to_amount_pct: number | null;
  float_mv_yi: number | null;
  priority_score: number;
  primary_alert: RadarAlert | null;
  alerts: RadarAlert[];
};

export type RadarAlertFeedItem = {
  ts_code: string;
  symbol: string;
  name: string;
  quote_time: string;
  price: number;
  pct_chg: number;
  amount_yi: number;
  prev_streak: number;
  alert: RadarAlert;
};

export type RadarPoolBreadth = {
  total: number;
  up_count: number;
  down_count: number;
  flat_count: number;
  limit_up_count: number;
  broken_limit_count: number;
  limit_down_count: number;
  above_vwap_count: number;
  avg_pct_chg: number;
  median_pct_chg: number;
  total_amount_yi: number;
};

export type RadarResponse = {
  ok: boolean;
  pool: string;
  pool_label: string;
  db_latest_date: number | null;
  is_trading_session: boolean;
  scanned_at_unix: number;
  elapsed_ms: number;
  breadth: RadarPoolBreadth;
  alert_counts: Record<string, number>;
  alert_feed: RadarAlertFeedItem[];
  items: RadarStockItem[];
  note: string;
};

export type SyncStatusResponse = {
  ok: boolean;
  running: boolean;
  started_at: string | null;
  finished_at: string | null;
  elapsed_secs: number | null;
  exit_code: number | null;
  step_num: number;
  step_total: number;
  current_step: string;
  script_path: string;
  logs: string[];
};

export function runMarketBacktest(opts: {
  strategy: string;
  start: number;
  holdDays: number;
  oosSplit: number;
  maxLossEffect?: number | null;
}) {
  const p = new URLSearchParams({
    strategy: opts.strategy,
    start: String(opts.start),
    hold_days: String(opts.holdDays),
    oos_split: String(opts.oosSplit),
    sweep: "true"
  });
  if (opts.maxLossEffect != null && Number.isFinite(opts.maxLossEffect)) {
    p.set("max_loss_effect", String(opts.maxLossEffect));
  }
  return getJson<BacktestResponse>(`/api/market/backtest?${p}`);
}

export function runMarketBacktestCompare(opts: {
  start: number;
  holdDays: number;
  oosSplit: number;
  maxLossEffect?: number | null;
}) {
  const p = new URLSearchParams({
    start: String(opts.start),
    hold_days: String(opts.holdDays),
    oos_split: String(opts.oosSplit)
  });
  if (opts.maxLossEffect != null && Number.isFinite(opts.maxLossEffect)) {
    p.set("max_loss_effect", String(opts.maxLossEffect));
  }
  return getJson<BacktestCompareResponse>(`/api/market/backtest/compare?${p}`);
}

export function fetchIntraday(query: string) {
  return getJson<IntradayResponse>(`/api/market/intraday/${encodeURIComponent(query)}`);
}

export type MarketMajorSignal = {
  code: string;
  category: "DIVERGENCE" | "MARGIN" | "LINKAGE" | "SENTIMENT" | "LIQUIDITY";
  severity: "critical" | "warn" | "good" | "info";
  title: string;
  metric_badge: string;
  detail: string;
};

export type MarginHistoryPoint = {
  trade_date: number;
  margin_balance_yi: number;
  margin_buy_yi: number;
  margin_buy_share_pct: number | null;
  avg_maintenance_ratio: number | null;
  margin_zscore_60d: number | null;
};

export type MarginMarketOverview = {
  as_of_date: number;
  margin_balance_yi: number;
  short_balance_yi: number;
  margin_buy_yi: number;
  margin_buy_share_pct: number | null;
  avg_maintenance_ratio: number | null;
  debt_investor_wan: number | null;
  margin_balance_chg_1d_yi: number | null;
  margin_balance_chg_5d_yi: number | null;
  margin_zscore_60d: number | null;
  margin_pct_rank_250d: number | null;
  leverage_regime: string;
  series: MarginHistoryPoint[];
};

export type MarginRiskStockRow = {
  ts_code: string;
  symbol: string;
  name: string;
  board: string;
  margin_date: number;
  close: number;
  ret_5d_pct: number;
  ret_20d_pct: number | null;
  margin_balance_yi: number;
  margin_buy_yi: number;
  margin_net_buy_5d_yi: number;
  margin_to_float_mv_pct: number | null;
  margin_buy_to_amount_pct: number | null;
  below_ma20: boolean;
  risk_tag: string;
};

export type RiskSignalsResponse = {
  ok: boolean;
  as_of_date: number;
  ar_current: number | null;
  ar_zscore: number | null;
  ar_regime: string | null;
  major_signals: MarketMajorSignal[];
  margin_market: MarginMarketOverview | null;
  margin_trap_stocks: MarginRiskStockRow[];
  margin_crowded_stocks: MarginRiskStockRow[];
  elapsed_ms: number;
  note: string;
};

export type AbsorptionPoint = {
  trade_date: number;
  absorption_ratio: number;
  avg_pairwise_corr: number;
};

export type BoardPairLink = {
  board_a_id: string;
  board_a_name: string;
  board_b_id: string;
  board_b_name: string;
  corr: number;
  relation: "RESONANCE" | "SEESAW";
};

export type MatrixBoardMeta = {
  board_id: string;
  name: string;
  ret_5d_pct: number;
  ret_20d_pct: number;
};

export type BoardCohesionRow = {
  board_id: string;
  name: string;
  board_type: string;
  member_count: number;
  cohesion_score: number;
  same_dir_ratio_pct: number;
  avg_member_corr: number;
  board_ret_5d_pct: number;
  pioneer_ts_code: string | null;
  pioneer_name: string | null;
  pioneer_lead_lag: number | null;
};

export type LinkageResponse = {
  ok: boolean;
  as_of_date: number;
  board_type: string;
  window_days: number;
  ar_current: number;
  ar_ma20: number;
  ar_zscore: number;
  avg_corr_current: number;
  ar_regime: string;
  ar_series: AbsorptionPoint[];
  matrix_boards: MatrixBoardMeta[];
  matrix_values: number[][];
  resonance_pairs: BoardPairLink[];
  seesaw_pairs: BoardPairLink[];
  cohesion_ranking: BoardCohesionRow[];
  elapsed_ms: number;
  note: string;
};

export function fetchMarketRadar(opts: {
  pool: "leaders" | "hot_boards" | "active_top" | "ultrashort" | "watchlist";
  symbols?: string[];
  limit?: number;
}) {
  const p = new URLSearchParams({
    pool: opts.pool,
    limit: String(opts.limit ?? 90)
  });
  if (opts.symbols && opts.symbols.length > 0) {
    p.set("symbols", opts.symbols.join(","));
  }
  return getJson<RadarResponse>(`/api/market/radar?${p}`);
}

export function fetchRiskSignals() {
  return getJson<RiskSignalsResponse>("/api/market/risk-signals");
}

export type Bar5m = {
  time_label: string;
  time_ts: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume_lots: number;
  ema20: number | null;
  ema60: number | null;
  boll_upper: number | null;
  boll_lower: number | null;
  macd_dif: number | null;
  macd_dea: number | null;
  macd_hist: number | null;
  rsi_12: number | null;
  vol_ma20: number | null;
};

export type SwingPoint = {
  index: number;
  time_ts: number;
  time_label: string;
  price: number;
  kind: "HIGH" | "LOW";
  label: "HH" | "LH" | "HL" | "LL" | "H" | "L";
  confirmed_at: number;
};

export type StructureEvent = {
  index: number;
  time_ts: number;
  time_label: string;
  price: number;
  code: string;
  short_tag: string;
  title: string;
  tone: "good" | "bad" | "warn" | "info";
  detail: string;
};

export type ChanHub = {
  start_time_ts: number;
  end_time_ts: number;
  start_label: string;
  end_label: string;
  zd: number;
  zg: number;
  mid: number;
  width_pct: number;
  is_latest: boolean;
};

export type FairValueGap = {
  index: number;
  time_ts: number;
  time_label: string;
  direction: "BULL" | "BEAR";
  low: number;
  high: number;
  gap_pct: number;
  mitigated: boolean;
};

export type Structure5mSummary = {
  trend_state: "UPTREND" | "DOWNTREND" | "RANGE";
  trend_label_cn: string;
  latest_price: number;
  period_ret_pct: number;
  poc_price: number;
  va70_low: number;
  va70_high: number;
  trapped_vol_ratio_pct: number;
  active_hub: ChanHub | null;
  unmitigated_bull_fvg_count: number;
  unmitigated_bear_fvg_count: number;
  bos_count: number;
  choch_count: number;
  sweep_count: number;
  div_count: number;
  diagnosis: string[];
};

export type Structure5mResponse = {
  ok: boolean;
  source: string;
  ts_code: string;
  tc_code: string;
  name: string;
  period: string;
  period_label: string;
  is_trading_session: boolean;
  bars: Bar5m[];
  swings: SwingPoint[];
  hubs: ChanHub[];
  fvgs: FairValueGap[];
  events: StructureEvent[];
  summary: Structure5mSummary;
  elapsed_ms: number;
  causal_note: string;
};

export function fetchSectorLinkage(boardType: "industry" | "concept" = "industry", window = 20) {
  const p = new URLSearchParams({ board_type: boardType, window: String(window) });
  return getJson<LinkageResponse>(`/api/market/linkage?${p}`);
}

export function fetchMarketStructure(
  query: string,
  period: "m5" | "m15" | "m30" | "m60" = "m5",
  count = 320
) {
  const p = new URLSearchParams({ period, count: String(count) });
  return getJson<Structure5mResponse>(`/api/market/structure/${encodeURIComponent(query)}?${p}`);
}

export type HorizonForecast = {
  horizon_days: number;
  sample_count: number;
  win_rate_pct: number;
  mean_ret_pct: number;
  median_ret_pct: number;
  p10_ret_pct: number;
  p25_ret_pct: number;
  p75_ret_pct: number;
  p90_ret_pct: number;
  big_gain_prob_pct: number;
  big_loss_prob_pct: number;
};

export type AnalogCaseRow = {
  ts_code: string;
  name: string;
  trade_date: number;
  similarity_pct: number;
  ret_1d_pct: number;
  ret_5d_pct: number;
  ret_20d_pct: number;
  fwd_1d_pct: number;
  fwd_3d_pct: number;
  fwd_5d_pct: number;
};

export type AnalogForecastResponse = {
  ok: boolean;
  ts_code: string;
  name: string;
  as_of_date: number;
  k_neighbors: number;
  corpus_size: number;
  avg_similarity_pct: number;
  horizons: HorizonForecast[];
  top_cases: AnalogCaseRow[];
  elapsed_ms: number;
  note: string;
};

export function fetchMarketAnalog(query: string, k = 50) {
  const p = new URLSearchParams({ k: String(k) });
  return getJson<AnalogForecastResponse>(`/api/market/analog/${encodeURIComponent(query)}?${p}`);
}

export type StageLaunchBenchmark = {
  stage_code: "CHINEXT_20CM" | "1B" | "2B" | "3B";
  stage_label: string;
  target_desc: string;
  total_count: number;
  big_dragon_count: number;
  base_dragon_rate_pct: number;
  base_promote_rate_pct: number;
  med_fwd5d_pct: number;
  true_med_price: number;
  fake_med_price: number;
  true_med_pos60_pct: number;
  fake_med_pos60_pct: number;
};

export type LaunchBenchmark = {
  true_dragon_count: number;
  fake_dragon_count: number;
  base_rate_pct: number;
  true_med_float_yi: number;
  fake_med_float_yi: number;
  true_med_turnover_pct: number;
  fake_med_turnover_pct: number;
  true_med_pos60_pct: number;
  fake_med_pos60_pct: number;
  true_med_max10d_pct: number;
  fake_med_max10d_pct: number;
  true_med_fwd5d_pct: number;
  fake_med_fwd5d_pct: number;
  by_stage: StageLaunchBenchmark[];
};

export type DivergenceBenchmark = {
  div_type: string;
  div_type_cn: string;
  sample_count: number;
  resume_consensus_pct: number;
  a_kill_pct: number;
  med_fwd1d_pct: number;
  med_f5_max_pct: number;
  med_f5_min_pct: number;
};

export type DragonPillars = {
  cycle_crossing_score: number;
  space_sector_score: number;
  chip_price_score: number;
  reg_headroom_boards: number;
  reg_warning: string | null;
};

export type LaunchAnalogMatch = {
  ts_code: string;
  name: string;
  launch_date: number;
  similarity_pct: number;
  launch_streak: number;
  became_true_dragon: boolean;
  max_future_streak: number;
  max_gain_10d_pct: number;
  fwd_5d_pct: number;
};

export type LaunchCandidateRow = {
  ts_code: string;
  symbol: string;
  name: string;
  board: string;
  related_board: string | null;
  stage_code: "CHINEXT_20CM" | "1B" | "2B" | "3B";
  stage_label: string;
  stage_base_rate_pct: number;
  close: number;
  ret_1d_pct: number;
  ret_10d_pct: number;
  ret_20d_pct: number;
  pre_ret_20d_pct: number;
  streak_limit_up: number;
  gap_to_mkt_height: number;
  is_board_leader: boolean;
  board_lu_count: number;
  amount_yi: number;
  turnover_rate: number;
  vol_ratio_5d: number;
  float_mv_yi: number;
  pos_60d_pct: number;
  dragon_gene_prob_pct: number;
  next_board_promote_prob_pct: number;
  lift_vs_base: number;
  expected_10d_peak_p50_pct: number;
  fwd_5d_win_rate_pct: number;
  fwd_5d_median_pct: number;
  avg_similarity_pct: number;
  pillars: DragonPillars;
  evidence_tags: string[];
  risk_tags: string[];
  event_verify_hints: string[];
  top_true_dragons: LaunchAnalogMatch[];
  top_analogs: LaunchAnalogMatch[];
};

export type DivAnalogMatch = {
  ts_code: string;
  name: string;
  div_date: number;
  div_type_cn: string;
  similarity_pct: number;
  peak_streak: number;
  resumed_consensus: boolean;
  a_kill_drop: boolean;
  fwd_1d_pct: number;
  f5_max_pct: number;
  f5_min_pct: number;
};

export type DivergenceCandidateRow = {
  ts_code: string;
  symbol: string;
  name: string;
  board: string;
  related_board: string | null;
  div_type: string;
  div_type_cn: string;
  verdict: "HEALTHY_DIVERGENCE" | "MIXED_GAME" | "DISTRIBUTION_TOP";
  verdict_cn: string;
  close: number;
  ret_1d_pct: number;
  ret_5d_pct: number;
  ret_10d_pct: number;
  peak_streak: number;
  gap_to_mkt_height: number;
  reg_headroom_boards: number;
  amount_yi: number;
  turnover_rate: number;
  vol_ratio_5d: number;
  consensus_resume_prob_pct: number;
  a_kill_top_prob_pct: number;
  fwd_1d_median_pct: number;
  f5_max_median_pct: number;
  f5_min_median_pct: number;
  avg_similarity_pct: number;
  next_day_watch_plan: string;
  evidence_tags: string[];
  risk_tags: string[];
  top_analogs: DivAnalogMatch[];
};

export type MarketEnvironmentSnap = {
  cycle_state: string;
  cycle_state_cn: string;
  market_max_streak: number;
  market_up_ratio_pct: number;
  market_loss_effect: number;
  market_lu_count: number;
  env_verdict: string;
};

export type DragonLifecycleResponse = {
  ok: boolean;
  engine_version: string;
  as_of_date: number;
  k_neighbors: number;
  market_loss_effect: number;
  market_env: MarketEnvironmentSnap;
  launch_benchmark: LaunchBenchmark;
  divergence_benchmarks: DivergenceBenchmark[];
  launch_candidates: LaunchCandidateRow[];
  divergence_candidates: DivergenceCandidateRow[];
  elapsed_ms: number;
  note: string;
};

export function fetchDragonLifecycle(date = "latest", k = 40, limit = 35) {
  const p = new URLSearchParams({ date, k: String(k), limit: String(limit) });
  return getJson<DragonLifecycleResponse>(`/api/market/dragon-radar?${p}`);
}

export function fetchSyncStatus() {
  return getJson<SyncStatusResponse>("/api/market/sync/status");
}

export async function startMarketSync(): Promise<SyncStatusResponse> {
  const res = await fetch("/api/market/sync/start", { method: "POST" });
  const body = (await res.json()) as SyncStatusResponse & { error?: string };
  if (!res.ok) {
    throw new Error(body.error || `触发更新失败 (${res.status})`);
  }
  return body;
}
