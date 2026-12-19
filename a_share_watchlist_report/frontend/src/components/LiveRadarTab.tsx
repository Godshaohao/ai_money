import { useCallback, useEffect, useMemo, useState } from "react";
import { fetchMarketRadar, type RadarResponse } from "../marketApi";

const WATCHLIST_KEY = "ai_money_radar_watchlist_v1";
const DEFAULT_WATCHLIST = ["002685", "002642", "300750", "600519", "000001"];

const ALERT_FILTERS: Array<{ code: string; label: string }> = [
  { code: "ALL", label: "全部股票" },
  { code: "HAS_ALERT", label: "仅看异动" },
  { code: "CHINEXT_20CM_REBOUND_LIVE", label: "20cm恐慌反抽" },
  { code: "ZHABAN_W2S_LIVE", label: "炸板弱转强" },
  { code: "PANIC_REBOUND_LIVE", label: "多头/首阴反核" },
  { code: "ULTRASHORT_PREP", label: "明日竞价观察" },
  { code: "LIMIT_UP_BROKEN", label: "炸板预警" },
  { code: "LIMIT_UP_SEAL", label: "封板监控" },
  { code: "PRE_LIMIT_SURGE", label: "半路冲板" },
  { code: "WEAK_TO_STRONG_LIVE", label: "水下弱转强" },
  { code: "VWAP_PULLBACK_LIVE", label: "回踩均价" },
  { code: "BULL_TRAP_LIVE", label: "冲高回落" },
  { code: "TAIL_TRAP_WARN", label: "尾盘急拉警示" },
  { code: "DEEP_DROP_WARN", label: "深水/跌停" }
];

function loadWatchlist(): string[] {
  try {
    const raw = window.localStorage.getItem(WATCHLIST_KEY);
    if (!raw) return DEFAULT_WATCHLIST;
    const parsed = JSON.parse(raw);
    if (Array.isArray(parsed) && parsed.length > 0) {
      return parsed.map((x) => String(x).trim()).filter(Boolean);
    }
  } catch {
    // ignore storage error
  }
  return DEFAULT_WATCHLIST;
}

export function LiveRadarTab({ onSelectStock }: { onSelectStock: (query: string) => void }) {
  const [pool, setPool] = useState<"leaders" | "ultrashort" | "hot_boards" | "active_top" | "watchlist">("leaders");
  const [watchlist, setWatchlist] = useState<string[]>(() => loadWatchlist());
  const [addInput, setAddInput] = useState("");
  const [alertFilter, setAlertFilter] = useState<string>("ALL");
  const [data, setData] = useState<RadarResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [autoPoll, setAutoPoll] = useState(false);

  const runScan = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchMarketRadar({
        pool,
        symbols: pool === "watchlist" ? watchlist : undefined,
        limit: pool === "watchlist" ? Math.max(20, watchlist.length) : 90
      });
      setData(res);
      if (res.is_trading_session) {
        setAutoPoll(true);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, [pool, watchlist]);

  useEffect(() => {
    void runScan();
  }, [runScan]);

  useEffect(() => {
    if (!autoPoll) return;
    const id = window.setInterval(() => {
      void runScan();
    }, 5000);
    return () => window.clearInterval(id);
  }, [autoPoll, runScan]);

  const handleAddWatch = (e: React.FormEvent) => {
    e.preventDefault();
    const tokens = addInput
      .split(/[\s,，;；]+/)
      .map((s) => s.trim())
      .filter(Boolean);
    if (tokens.length === 0) return;
    const next = Array.from(new Set([...watchlist, ...tokens]));
    setWatchlist(next);
    setAddInput("");
    try {
      window.localStorage.setItem(WATCHLIST_KEY, JSON.stringify(next));
    } catch {
      // ignore
    }
  };

  const handleRemoveWatch = (sym: string) => {
    const next = watchlist.filter((x) => x !== sym);
    setWatchlist(next);
    try {
      window.localStorage.setItem(WATCHLIST_KEY, JSON.stringify(next));
    } catch {
      // ignore
    }
  };

  const filteredItems = useMemo(() => {
    if (!data) return [];
    if (alertFilter === "ALL") return data.items;
    if (alertFilter === "HAS_ALERT") return data.items.filter((it) => it.alerts.length > 0);
    return data.items.filter((it) => it.alerts.some((a) => a.code === alertFilter));
  }, [data, alertFilter]);

  const filteredFeed = useMemo(() => {
    if (!data) return [];
    if (alertFilter === "ALL" || alertFilter === "HAS_ALERT") return data.alert_feed;
    return data.alert_feed.filter((f) => f.alert.code === alertFilter);
  }, [data, alertFilter]);

  return (
    <div className="mk-stack">
      {/* Control Header */}
      <section className="mk-panel">
        <div className="mk-panel__head">
          <div>
            <h2>盘中实时策略雷达（Rust 批量快照 + 本地 DuckDB 语境）</h2>
            <p className="mk-muted">
              3 秒级批量拉取腾讯五档盘口/内外盘/实时均价，叠加昨日连板与活跃池，自动捕捉封板、炸板、半路加速、回踩均价、水下弱转强与钓鱼线冲高回落。
            </p>
          </div>
          <div className="mk-radar-actions">
            <button
              type="button"
              className={autoPoll ? "mk-btn mk-btn--live" : "mk-btn"}
              onClick={() => setAutoPoll((v) => !v)}
            >
              {autoPoll ? "● 5s 自动雷达运行中" : "开启 5s 自动雷达"}
            </button>
            <button type="button" className="mk-btn mk-btn--primary" onClick={() => void runScan()} disabled={loading}>
              {loading ? "扫描中..." : "立即扫描"}
            </button>
          </div>
        </div>

        {/* Pool Selector */}
        <div className="mk-radar-pools">
          {(
            [
              ["leaders", "昨日涨停与核心龙头池"],
              ["ultrashort", "超短战法池 (炸板/20cm/反核)"],
              ["hot_boards", "强势龙头与热点前排"],
              ["active_top", "全市场高成交活跃Top90"],
              ["watchlist", `自选盯盘池 (${watchlist.length})`]
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              className={pool === id ? "mk-tab mk-tab--active" : "mk-tab"}
              onClick={() => setPool(id)}
            >
              {label}
            </button>
          ))}
          {data ? (
            <span className="mk-radar-meta mk-mono mk-muted">
              {data.is_trading_session ? "盘中交易时段" : "非交易时段·收盘复盘态"} · 耗时 {data.elapsed_ms}ms · 共 {data.breadth.total} 只
            </span>
          ) : null}
        </div>

        {/* Custom Watchlist Manager */}
        {pool === "watchlist" ? (
          <div className="mk-watch-bar">
            <form className="mk-watch-form" onSubmit={handleAddWatch}>
              <input
                type="text"
                value={addInput}
                onChange={(e) => setAddInput(e.target.value)}
                placeholder="输入代码或名称加入盯盘（支持逗号批量，如 002685, 300750, 华东重机）"
              />
              <button type="submit" className="mk-btn mk-btn--primary">
                加入自选
              </button>
            </form>
            <div className="mk-watch-chips">
              {watchlist.map((sym) => (
                <span key={sym} className="mk-watch-chip mk-mono">
                  <button type="button" onClick={() => onSelectStock(sym)}>
                    {sym}
                  </button>
                  <button
                    type="button"
                    className="mk-watch-chip__del"
                    aria-label={`移除 ${sym}`}
                    onClick={() => handleRemoveWatch(sym)}
                  >
                    ×
                  </button>
                </span>
              ))}
            </div>
          </div>
        ) : null}

        {error ? <div className="mk-error">{error}</div> : null}

        {/* Breadth Strip */}
        {data ? (
          <div className="mk-kpi-grid">
            <div className="mk-kpi">
              <span>涨跌比（监控池）</span>
              <strong className="mk-mono">
                <span className="mk-up">{data.breadth.up_count}</span> /{" "}
                <span className="mk-down">{data.breadth.down_count}</span>
              </strong>
              <small>均价上方 {data.breadth.above_vwap_count} 只</small>
            </div>
            <div className="mk-kpi">
              <span>涨停 / 炸板 / 跌停</span>
              <strong className="mk-mono">
                <span className="mk-up">{data.breadth.limit_up_count}</span> /{" "}
                <span className="mk-gold">{data.breadth.broken_limit_count}</span> /{" "}
                <span className="mk-down">{data.breadth.limit_down_count}</span>
              </strong>
              <small>实时封板健康度</small>
            </div>
            <div className="mk-kpi">
              <span>池内平均 / 中位涨幅</span>
              <strong className={`mk-mono ${data.breadth.avg_pct_chg >= 0 ? "mk-up" : "mk-down"}`}>
                {data.breadth.avg_pct_chg >= 0 ? "+" : ""}
                {data.breadth.avg_pct_chg.toFixed(2)}%
              </strong>
              <small>
                中位数 {data.breadth.median_pct_chg >= 0 ? "+" : ""}
                {data.breadth.median_pct_chg.toFixed(2)}%
              </small>
            </div>
            <div className="mk-kpi">
              <span>池内总成交额</span>
              <strong className="mk-mono">{data.breadth.total_amount_yi.toFixed(1)}亿</strong>
              <small>基准库日期 {data.db_latest_date ?? "—"}</small>
            </div>
          </div>
        ) : null}

        {/* Alert Category Filters */}
        {data ? (
          <div className="mk-alert-filters">
            {ALERT_FILTERS.map((f) => {
              const cnt =
                f.code === "ALL"
                  ? data.items.length
                  : f.code === "HAS_ALERT"
                    ? data.items.filter((x) => x.alerts.length > 0).length
                    : data.alert_counts[f.code] ?? 0;
              return (
                <button
                  key={f.code}
                  type="button"
                  className={alertFilter === f.code ? "mk-chip mk-chip--on" : "mk-chip"}
                  onClick={() => setAlertFilter(f.code)}
                >
                  {f.label} <strong className="mk-mono">({cnt})</strong>
                </button>
              );
            })}
          </div>
        ) : null}
      </section>

      {/* Priority Live Alert Feed */}
      {data && filteredFeed.length > 0 ? (
        <section className="mk-panel">
          <div className="mk-panel__head">
            <h3>实时策略异动报警流（点击直达分时 V3 + 日线 CYQ 诊断）</h3>
            <span className="mk-muted mk-mono">共 {filteredFeed.length} 条触发</span>
          </div>
          <div className="mk-radar-feed">
            {filteredFeed.slice(0, 24).map((f, idx) => (
              <button
                key={`${f.ts_code}-${f.alert.code}-${idx}`}
                type="button"
                className={`mk-feed-card mk-feed-card--${f.alert.tone}`}
                onClick={() => onSelectStock(f.ts_code)}
              >
                <div className="mk-feed-card__top">
                  <strong>
                    {f.name} <span className="mk-mono mk-muted">{f.symbol}</span>
                  </strong>
                  <span className={`mk-pill mk-pill--${f.alert.tone}`}>{f.alert.label}</span>
                </div>
                <div className="mk-feed-card__nums mk-mono">
                  <span className={f.pct_chg >= 0 ? "mk-up" : "mk-down"}>
                    {f.price.toFixed(2)} ({f.pct_chg >= 0 ? "+" : ""}
                    {f.pct_chg.toFixed(2)}%)
                  </span>
                  <span className="mk-muted">额 {f.amount_yi.toFixed(2)}亿</span>
                  {f.prev_streak > 0 ? <span className="mk-gold">昨{f.prev_streak}板</span> : null}
                  <span className="mk-muted">{f.quote_time}</span>
                </div>
                <p className="mk-feed-card__detail">{f.alert.detail}</p>
              </button>
            ))}
          </div>
        </section>
      ) : null}

      {/* Full Radar Matrix Table */}
      {data ? (
        <section className="mk-panel">
          <div className="mk-panel__head">
            <h3>{data.pool_label} · 实时全量监控表</h3>
            <span className="mk-muted mk-mono">展示 {filteredItems.length} 只（按异动优先级排序）</span>
          </div>
          <div className="mk-table-wrap">
            <table className="mk-table">
              <thead>
                <tr>
                  <th>股票</th>
                  <th>现价 / 涨幅</th>
                  <th>开盘</th>
                  <th>偏均价VWAP</th>
                  <th>高点回撤 / 低点反弹</th>
                  <th>成交额 / 换手</th>
                  <th>外盘比 / 委比</th>
                  <th>封单 / 量比</th>
                  <th>实时异动标签</th>
                </tr>
              </thead>
              <tbody>
                {filteredItems.map((it) => (
                  <tr key={it.ts_code} className="mk-row-click" onClick={() => onSelectStock(it.ts_code)}>
                    <td>
                      <div className="mk-stock-cell">
                        <strong>{it.name}</strong>
                        <span className="mk-mono mk-muted">
                          {it.symbol}
                          {it.prev_streak > 0 ? ` · 昨${it.prev_streak}板` : ""}
                          {it.related_board ? ` · ${it.related_board}` : ""}
                        </span>
                      </div>
                    </td>
                    <td className="mk-mono">
                      <strong className={it.pct_chg >= 0 ? "mk-up" : "mk-down"}>{it.price.toFixed(2)}</strong>
                      <div className={it.pct_chg >= 0 ? "mk-up" : "mk-down"}>
                        {it.pct_chg >= 0 ? "+" : ""}
                        {it.pct_chg.toFixed(2)}%
                      </div>
                    </td>
                    <td className={`mk-mono ${it.open_pct_chg >= 0 ? "mk-up" : "mk-down"}`}>
                      {it.open_pct_chg >= 0 ? "+" : ""}
                      {it.open_pct_chg.toFixed(2)}%
                    </td>
                    <td className={`mk-mono ${it.price_vs_vwap_pct >= 0 ? "mk-up" : "mk-down"}`}>
                      {it.price_vs_vwap_pct >= 0 ? "+" : ""}
                      {it.price_vs_vwap_pct.toFixed(2)}%
                    </td>
                    <td className="mk-mono">
                      <span className="mk-down">{it.pullback_from_high_pct.toFixed(1)}%</span> /{" "}
                      <span className="mk-up">+{it.rebound_from_low_pct.toFixed(1)}%</span>
                    </td>
                    <td className="mk-mono">
                      <div>{it.amount_yi.toFixed(2)}亿</div>
                      <small className="mk-muted">
                        换 {it.turnover_pct != null ? `${it.turnover_pct.toFixed(1)}%` : "—"}
                      </small>
                    </td>
                    <td className="mk-mono">
                      <span className={(it.outer_ratio_pct ?? 50) >= 50 ? "mk-up" : "mk-down"}>
                        外 {it.outer_ratio_pct != null ? `${it.outer_ratio_pct.toFixed(0)}%` : "—"}
                      </span>
                      <div className="mk-muted">
                        委 {it.order_imbalance_pct != null ? `${it.order_imbalance_pct >= 0 ? "+" : ""}${it.order_imbalance_pct.toFixed(0)}%` : "—"}
                      </div>
                    </td>
                    <td className="mk-mono">
                      {it.seal_amount_yi != null ? (
                        <strong className={it.seal_amount_yi >= 0 ? "mk-up" : "mk-down"}>
                          封 {Math.abs(it.seal_amount_yi).toFixed(2)}亿
                        </strong>
                      ) : (
                        <span className="mk-muted">量比 {it.vol_ratio != null ? it.vol_ratio.toFixed(2) : "—"}</span>
                      )}
                    </td>
                    <td>
                      <div className="mk-alert-pills">
                        {it.alerts.length > 0 ? (
                          it.alerts.map((a) => (
                            <span key={a.code} className={`mk-pill mk-pill--${a.tone}`} title={a.detail}>
                              {a.label}
                            </span>
                          ))
                        ) : (
                          <span className="mk-muted">平稳</span>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mk-micro-foot">{data.note}</div>
        </section>
      ) : null}
    </div>
  );
}
