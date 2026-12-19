import { useCallback, useEffect, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Cpu,
  Database,
  Flame,
  HelpCircle,
  Layers,
  Play,
  Radio,
  RefreshCw,
  Search,
  ShieldAlert,
  TrendingDown,
  X
} from "lucide-react";
import {
  fetchIntraday,
  fetchLossEffect,
  fetchMarketAnalog,
  fetchMarketBoards,
  fetchMarketHealth,
  fetchMarketLeaders,
  fetchMarketOverview,
  fetchMarketScan,
  fetchMarketStock,
  fetchMarketStructure,
  fetchSyncStatus,
  runMarketBacktest,
  runMarketBacktestCompare,
  startMarketSync,
  type AnalogForecastResponse,
  type BacktestCompareResponse,
  type BacktestResponse,
  type BoardsResponse,
  type IntradayResponse,
  type LeadersResponse,
  type LossEffectResponse,
  type MarketHealth,
  type MarketOverviewResponse,
  type OverviewPoint,
  type ScanResponse,
  type StockDetailResponse,
  type Structure5mResponse,
  type SyncStatusResponse
} from "../marketApi";
import { AnalogForecastPanel } from "./AnalogForecastPanel";
import { DragonLifecyclePanel } from "./DragonLifecyclePanel";
import { HelpGlossaryPanel } from "./HelpGlossaryPanel";
import { IntradayChart } from "./IntradayChart";
import { LiveRadarTab } from "./LiveRadarTab";
import { RiskSignalsPanel } from "./RiskSignalsPanel";
import { SectorLinkagePanel } from "./SectorLinkagePanel";
import { StockKlinePro } from "./StockKlinePro";
import { StockStructure5m } from "./StockStructure5m";

type TabKey = "overview" | "radar" | "risk" | "boards" | "leaders" | "scan" | "backtest" | "help";

function fmtDate(d: number | null | undefined): string {
  if (!d) return "—";
  const s = String(d);
  return s.length === 8 ? `${s.slice(0, 4)}-${s.slice(4, 6)}-${s.slice(6, 8)}` : s;
}

function fmtPct(v: number | null | undefined, digits = 2, ratio = true): string {
  if (v == null || Number.isNaN(v)) return "—";
  const n = ratio ? v * 100 : v;
  return `${n > 0 ? "+" : ""}${n.toFixed(digits)}%`;
}

function fmtYi(amount: number | null | undefined): string {
  if (amount == null || Number.isNaN(amount)) return "—";
  if (amount >= 1e12) return `${(amount / 1e12).toFixed(2)} 万亿`;
  return `${(amount / 1e8).toFixed(2)} 亿`;
}

function pctClass(v: number | null | undefined): string {
  if (v == null) return "";
  if (v > 0) return "mk-up";
  if (v < 0) return "mk-down";
  return "";
}

function lossTone(idx: number | null | undefined): string {
  if (idx == null) return "neutral";
  if (idx >= 80) return "extreme";
  if (idx >= 65) return "severe";
  if (idx >= 45) return "warn";
  if (idx >= 25) return "mild";
  return "bull";
}

function LossTrendChart({ series }: { series: OverviewPoint[] }) {
  if (series.length === 0) return null;
  const w = 780;
  const h = 190;
  const padL = 38;
  const padR = 38;
  const padT = 16;
  const padB = 26;
  const innerW = w - padL - padR;
  const innerH = h - padT - padB;
  const maxAkill = Math.max(40, ...series.map((p) => p.a_kill_count ?? 0));
  const stepX = series.length > 1 ? innerW / (series.length - 1) : innerW;

  const linePts = series
    .map((p, i) => {
      const x = padL + i * stepX;
      const y = padT + innerH * (1 - Math.min(100, Math.max(0, p.loss_effect_index ?? 0)) / 100);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");

  return (
    <div className="mk-chart-wrap">
      <svg viewBox={`0 0 ${w} ${h}`} className="mk-svg-chart" role="img" aria-label="亏钱效应指数与A杀家数趋势图">
        {[25, 45, 65, 80].map((lvl) => {
          const y = padT + innerH * (1 - lvl / 100);
          return (
            <g key={lvl}>
              <line x1={padL} x2={w - padR} y1={y} y2={y} stroke="#263430" strokeDasharray="3 3" />
              <text x={6} y={y + 4} fontSize="10" fill="#82968d">
                {lvl}
              </text>
            </g>
          );
        })}

        {series.map((p, i) => {
          const x = padL + i * stepX;
          const ak = p.a_kill_count ?? 0;
          const barH = (ak / maxAkill) * innerH * 0.82;
          const barW = Math.max(6, Math.min(18, stepX * 0.45));
          return (
            <g key={p.trade_date}>
              <rect
                x={x - barW / 2}
                y={padT + innerH - barH}
                width={barW}
                height={barH}
                rx={2}
                fill="rgba(229, 109, 103, 0.28)"
              />
              {i % Math.max(1, Math.floor(series.length / 6)) === 0 || i === series.length - 1 ? (
                <text x={x} y={h - 6} fontSize="10" textAnchor="middle" fill="#8fa39b">
                  {String(p.trade_date).slice(4, 8)}
                </text>
              ) : null}
            </g>
          );
        })}

        <polyline fill="none" stroke="#e6af44" strokeWidth="2.4" points={linePts} />

        {series.map((p, i) => {
          const x = padL + i * stepX;
          const v = p.loss_effect_index ?? 0;
          const y = padT + innerH * (1 - Math.min(100, Math.max(0, v)) / 100);
          return (
            <circle key={p.trade_date} cx={x} cy={y} r={3.2} fill={v >= 65 ? "#e56d67" : "#e6af44"}>
              <title>
                {`${fmtDate(p.trade_date)} | 亏钱效应指数=${v.toFixed(1)} (${p.loss_regime_cn ?? ""}) | A杀=${p.a_kill_count ?? 0}家`}
              </title>
            </circle>
          );
        })}
      </svg>
      <div className="mk-chart-legend">
        <span><i className="dot dot--amber" /> 亏钱效应指数（左轴 0–100）</span>
        <span><i className="dot dot--coral" /> 当日 A 杀家数（柱高，峰值 {maxAkill} 家）</span>
      </div>
    </div>
  );
}

const CYCLE_CN: Record<string, string> = {
  ICE_POINT: "冰点",
  RECOVERY: "修复",
  FERMENTATION: "发酵",
  CLIMAX: "高潮",
  DIVERGENCE: "分歧",
  EBB: "退潮",
  UNKNOWN: "未知"
};

const LOSS_REGIME_CN: Record<string, string> = {
  BULL_DRAGON: "强正反馈 (<25)",
  MILD_ROTATION: "温和分歧 (25-45)",
  BEAR_PRESSURE: "高位承压 (45-65)",
  SEVERE_A_KILL: "重度亏钱效应 (65-80)",
  EXTREME_FREEZE: "极端冰点核按钮 (>=80)",
  UNKNOWN: "未知"
};

export function FullMarketWorkbench({ onSwitchLegacy }: { onSwitchLegacy?: () => void }) {
  const [tab, setTab] = useState<TabKey>("overview");
  const [health, setHealth] = useState<MarketHealth | null>(null);
  const [overview, setOverview] = useState<MarketOverviewResponse | null>(null);
  const [lossEffect, setLossEffect] = useState<LossEffectResponse | null>(null);
  const [boards, setBoards] = useState<BoardsResponse | null>(null);
  const [leaders, setLeaders] = useState<LeadersResponse | null>(null);
  const [scan, setScan] = useState<ScanResponse | null>(null);
  const [backtest, setBacktest] = useState<BacktestResponse | null>(null);
  const [btCompare, setBtCompare] = useState<BacktestCompareResponse | null>(null);
  const [btCompareBusy, setBtCompareBusy] = useState(false);
  const [btSortKey, setBtSortKey] = useState<"oos_mean" | "overall_pf" | "overall_win" | "overall_mean">("oos_mean");
  const [btCatFilter, setBtCatFilter] = useState<"ALL" | "超短战法" | "CLASSIC">("ALL");

  const [dateInput, setDateInput] = useState("latest");
  const [boardType, setBoardType] = useState("industry");
  const [boardState, setBoardState] = useState("all");
  const [leaderRole, setLeaderRole] = useState("all");
  const [scanBoard, setScanBoard] = useState("all");
  const [scanSort, setScanSort] = useState("ret_20d");
  const [scanMinAmtYi, setScanMinAmtYi] = useState("3");
  const [scanAboveMa20, setScanAboveMa20] = useState(true);

  const [btStrategy, setBtStrategy] = useState("pullback_low_absorb");
  const [btStart, setBtStart] = useState("20200101");
  const [btHold, setBtHold] = useState("3");
  const [btMaxLoss, setBtMaxLoss] = useState("");
  const [btBusy, setBtBusy] = useState(false);

  const [stockSearch, setStockSearch] = useState("");
  const [stockDetail, setStockDetail] = useState<StockDetailResponse | null>(null);
  const [stockDays, setStockDays] = useState(120);
  const [stockChartMode, setStockChartMode] = useState<"intraday" | "structure5m" | "kline">("intraday");
  const [stockIntraday, setStockIntraday] = useState<IntradayResponse | null>(null);
  const [stockIntradayErr, setStockIntradayErr] = useState("");
  const [stockStructure, setStockStructure] = useState<Structure5mResponse | null>(null);
  const [stockStructureErr, setStockStructureErr] = useState("");
  const [structPeriod, setStructPeriod] = useState<"m5" | "m15" | "m30" | "m60">("m5");
  const [structCount, setStructCount] = useState<number>(320);
  const [stockAnalog, setStockAnalog] = useState<AnalogForecastResponse | null>(null);
  const [stockAnalogLoading, setStockAnalogLoading] = useState(false);
  const [stockAnalogErr, setStockAnalogErr] = useState("");
  const [stockLoading, setStockLoading] = useState(false);

  const [indexCode, setIndexCode] = useState("sh000001");
  const [indexIntraday, setIndexIntraday] = useState<IntradayResponse | null>(null);
  const [indexIntradayErr, setIndexIntradayErr] = useState("");

  const [syncOpen, setSyncOpen] = useState(false);
  const [syncStatus, setSyncStatus] = useState<SyncStatusResponse | null>(null);
  const prevSyncRunningRef = useRef(false);

  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  const loadCore = useCallback(async (dt: string) => {
    setLoading(true);
    setError("");
    try {
      const [h, ov, le] = await Promise.all([
        fetchMarketHealth(),
        fetchMarketOverview(20, dt),
        fetchLossEffect(20, 20, true, dt)
      ]);
      setHealth(h);
      setOverview(ov);
      setLossEffect(le);
    } catch (e) {
      setError(e instanceof Error ? e.message : "连接 Rust 行情引擎失败");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadCore(dateInput);
  }, [loadCore, dateInput]);

  useEffect(() => {
    if (tab !== "boards") return;
    fetchMarketBoards(boardType, boardState, dateInput, 40)
      .then(setBoards)
      .catch((e) => setError(e instanceof Error ? e.message : "加载板块失败"));
  }, [tab, boardType, boardState, dateInput]);

  useEffect(() => {
    if (tab !== "leaders") return;
    fetchMarketLeaders(leaderRole, dateInput, 80)
      .then(setLeaders)
      .catch((e) => setError(e instanceof Error ? e.message : "加载龙头梯队失败"));
  }, [tab, leaderRole, dateInput]);

  useEffect(() => {
    if (tab !== "scan") return;
    const minAmount = Math.max(0, Number(scanMinAmtYi) || 0) * 1e8;
    fetchMarketScan({
      board: scanBoard,
      sort: scanSort,
      minAmount,
      aboveMa20: scanAboveMa20,
      date: dateInput,
      limit: 50
    })
      .then(setScan)
      .catch((e) => setError(e instanceof Error ? e.message : "全市场扫描失败"));
  }, [tab, scanBoard, scanSort, scanMinAmtYi, scanAboveMa20, dateInput]);

  const handleRunBacktest = useCallback(async (overrideStrategy?: string) => {
    const strat = overrideStrategy ?? btStrategy;
    if (overrideStrategy) setBtStrategy(overrideStrategy);
    setBtBusy(true);
    setError("");
    try {
      const maxL = btMaxLoss.trim() === "" ? null : Number(btMaxLoss);
      const res = await runMarketBacktest({
        strategy: strat,
        start: Number(btStart) || 20200101,
        holdDays: Math.max(1, Number(btHold) || 3),
        oosSplit: 20240101,
        maxLossEffect: maxL
      });
      setBacktest(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : "回测执行失败");
    } finally {
      setBtBusy(false);
    }
  }, [btStrategy, btStart, btHold, btMaxLoss]);

  const handleRunCompare = useCallback(async (overrideHold?: number) => {
    setBtCompareBusy(true);
    setError("");
    try {
      const maxL = btMaxLoss.trim() === "" ? null : Number(btMaxLoss);
      const effHold = overrideHold ?? (Math.max(1, Number(btHold) || 3));
      const res = await runMarketBacktestCompare({
        start: Number(btStart) || 20200101,
        holdDays: effHold,
        oosSplit: 20240101,
        maxLossEffect: maxL
      });
      setBtCompare(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : "多策略同屏对比失败");
    } finally {
      setBtCompareBusy(false);
    }
  }, [btStart, btHold, btMaxLoss]);

  useEffect(() => {
    if (tab === "backtest" && !btCompare && !btCompareBusy) {
      void handleRunCompare();
    }
    if (tab === "backtest" && !backtest && !btBusy) {
      void handleRunBacktest();
    }
  }, [tab, btCompare, btCompareBusy, handleRunCompare, backtest, btBusy, handleRunBacktest]);

  const openStock = useCallback(async (q: string, daysOverride?: number) => {
    const trimmed = q.trim();
    if (!trimmed) return;
    const targetDays = daysOverride ?? stockDays;
    setStockLoading(true);
    if (!daysOverride) {
      setStockIntraday(null);
      setStockIntradayErr("");
      setStockStructure(null);
      setStockStructureErr("");
      setStockAnalog(null);
      setStockAnalogErr("");
    }
    setError("");
    try {
      const detail = await fetchMarketStock(trimmed, targetDays);
      setStockDetail(detail);
      if (!daysOverride) {
        fetchIntraday(detail.stock.ts_code)
          .then((res) => {
            setStockIntraday(res);
            setStockIntradayErr("");
          })
          .catch((err) => {
            setStockIntraday(null);
            setStockIntradayErr(err instanceof Error ? err.message : "实时分时拉取失败");
          });
        setStockAnalogLoading(true);
        fetchMarketAnalog(detail.stock.ts_code, 50)
          .then((res) => {
            setStockAnalog(res);
            setStockAnalogErr("");
          })
          .catch((err) => {
            setStockAnalog(null);
            setStockAnalogErr(err instanceof Error ? err.message : "历史相似形态检索失败");
          })
          .finally(() => setStockAnalogLoading(false));
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : `查询 ${trimmed} 失败`);
    } finally {
      setStockLoading(false);
    }
  }, [stockDays]);

  // Load major index intraday on overview tab + auto-refresh every 12s during trading hours
  const loadIndexIntraday = useCallback((code: string) => {
    fetchIntraday(code)
      .then((res) => {
        setIndexIntraday(res);
        setIndexIntradayErr("");
      })
      .catch((err) => {
        setIndexIntradayErr(err instanceof Error ? err.message : "大盘分时拉取失败");
      });
  }, []);

  useEffect(() => {
    if (tab !== "overview") return;
    loadIndexIntraday(indexCode);
    const id = window.setInterval(() => {
      if (indexIntraday?.is_trading_session) {
        loadIndexIntraday(indexCode);
      }
    }, 12000);
    return () => window.clearInterval(id);
  }, [tab, indexCode, loadIndexIntraday, indexIntraday?.is_trading_session]);

  // Auto-refresh open stock intraday during trading session
  useEffect(() => {
    if (!stockDetail || stockChartMode !== "intraday" || !stockIntraday?.is_trading_session) return;
    const ts = stockDetail.stock.ts_code;
    const id = window.setInterval(() => {
      fetchIntraday(ts).then(setStockIntraday).catch(() => {});
    }, 10000);
    return () => window.clearInterval(id);
  }, [stockDetail, stockChartMode, stockIntraday?.is_trading_session]);

  // Load 5m/15m/30m/60m price structure whenever structure5m tab is active or timeframe changes
  const loadStockStructure = useCallback(
    (tsCode: string, period: "m5" | "m15" | "m30" | "m60", count: number) => {
      setStockStructureErr("");
      fetchMarketStructure(tsCode, period, count)
        .then((res) => {
          setStockStructure(res);
          setStockStructureErr("");
        })
        .catch((err) => {
          setStockStructure(null);
          setStockStructureErr(err instanceof Error ? err.message : "5分钟结构拉取失败");
        });
    },
    []
  );

  useEffect(() => {
    if (!stockDetail || stockChartMode !== "structure5m") return;
    loadStockStructure(stockDetail.stock.ts_code, structPeriod, structCount);
  }, [stockDetail, stockChartMode, structPeriod, structCount, loadStockStructure]);

  // Poll DB sync status when panel open or sync is running
  useEffect(() => {
    if (!syncOpen && !syncStatus?.running) return;
    let active = true;
    const poll = () => {
      fetchSyncStatus()
        .then((st) => {
          if (!active) return;
          setSyncStatus(st);
          if (prevSyncRunningRef.current && !st.running && st.exit_code === 0) {
            void loadCore(dateInput);
          }
          prevSyncRunningRef.current = st.running;
        })
        .catch(() => {});
    };
    poll();
    const id = window.setInterval(poll, 1500);
    return () => {
      active = false;
      window.clearInterval(id);
    };
  }, [syncOpen, syncStatus?.running, loadCore, dateInput]);

  const handleStartSync = useCallback(async () => {
    setError("");
    try {
      const st = await startMarketSync();
      setSyncStatus(st);
      prevSyncRunningRef.current = true;
    } catch (e) {
      setError(e instanceof Error ? e.message : "启动数据库更新失败");
    }
  }, []);

  const lat = overview?.latest ?? null;
  const tone = lossTone(lat?.loss_effect_index);

  const subScores = [
    { label: "A杀扩散占比", value: lat?.score_akill_spread ?? 0 },
    { label: "5日A杀深度", value: lat?.score_akill_depth ?? 0 },
    { label: "强势股核按钮", value: lat?.score_nuclear_ld ?? 0 },
    { label: "接力次日负溢价", value: lat?.score_relay_loss ?? 0 },
    { label: "高度与晋级压制", value: lat?.score_streak_freeze ?? 0 }
  ];

  return (
    <div className="mk-shell">
      <header className="mk-topbar">
        <div className="mk-brand">
          <Cpu size={20} className="mk-brand__icon" />
          <div>
            <strong>A-Share 全市场量化投研台</strong>
            <span>
              Rust Axum + DuckDB {health?.duckdb_version ?? "2.0"} 只读引擎 · 零 Python 后端 · 仅投研分析不构成买卖建议
            </span>
          </div>
        </div>

        <div className="mk-topbar__controls">
          <form
            className="mk-search"
            onSubmit={(e) => {
              e.preventDefault();
              void openStock(stockSearch);
            }}
          >
            <Search size={14} />
            <input
              value={stockSearch}
              onChange={(e) => setStockSearch(e.target.value)}
              placeholder="搜个股代码/名称，如 002685 华东重机"
            />
          </form>

          <label className="mk-date-picker">
            <span>交易日</span>
            <input
              value={dateInput}
              onChange={(e) => setDateInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") void loadCore(dateInput);
              }}
              placeholder="latest / YYYYMMDD"
            />
          </label>

          <button type="button" className="mk-btn" onClick={() => void loadCore(dateInput)} disabled={loading}>
            <RefreshCw size={14} />
            <span>刷新</span>
          </button>

          <button
            type="button"
            className={syncStatus?.running ? "mk-btn mk-btn--primary" : "mk-btn"}
            onClick={() => setSyncOpen(true)}
          >
            <Database size={14} />
            <span>{syncStatus?.running ? `更新中 ${syncStatus.step_num}/${syncStatus.step_total}` : "更新数据库"}</span>
          </button>

          <button
            type="button"
            className={tab === "help" ? "mk-btn mk-btn--primary" : "mk-btn"}
            onClick={() => setTab("help")}
            title="策略原理、名词与常用指标百科"
          >
            <HelpCircle size={14} />
            <span>帮助</span>
          </button>

          {onSwitchLegacy ? (
            <button type="button" className="mk-btn mk-btn--ghost" onClick={onSwitchLegacy}>
              旧版自选台
            </button>
          ) : null}
        </div>
      </header>

      <nav className="mk-tabs" aria-label="主功能导航">
        <button type="button" className={tab === "overview" ? "mk-tab mk-tab--active" : "mk-tab"} onClick={() => setTab("overview")}>
          <TrendingDown size={15} />
          <span>情绪与亏钱效应</span>
        </button>
        <button type="button" className={tab === "radar" ? "mk-tab mk-tab--active" : "mk-tab"} onClick={() => setTab("radar")}>
          <Radio size={15} />
          <span>盘中实时雷达</span>
        </button>
        <button type="button" className={tab === "risk" ? "mk-tab mk-tab--active" : "mk-tab"} onClick={() => setTab("risk")}>
          <ShieldAlert size={15} />
          <span>重大预警与两融</span>
        </button>
        <button type="button" className={tab === "boards" ? "mk-tab mk-tab--active" : "mk-tab"} onClick={() => setTab("boards")}>
          <Layers size={15} />
          <span>板块轮动与9大方向</span>
        </button>
        <button type="button" className={tab === "leaders" ? "mk-tab mk-tab--active" : "mk-tab"} onClick={() => setTab("leaders")}>
          <Flame size={15} />
          <span>龙头候选与连板梯队</span>
        </button>
        <button type="button" className={tab === "scan" ? "mk-tab mk-tab--active" : "mk-tab"} onClick={() => setTab("scan")}>
          <Activity size={15} />
          <span>全市场因子扫描</span>
        </button>
        <button type="button" className={tab === "backtest" ? "mk-tab mk-tab--active" : "mk-tab"} onClick={() => setTab("backtest")}>
          <BarChart3 size={15} />
          <span>Rust 约束回测实验室</span>
        </button>
        <button type="button" className={tab === "help" ? "mk-tab mk-tab--active" : "mk-tab"} onClick={() => setTab("help")}>
          <HelpCircle size={15} />
          <span>帮助与指标百科</span>
        </button>
        <div className="mk-tabs__meta">
          <span>数据截至 <strong>{fmtDate(overview?.as_of_date ?? health?.latest_trade_date)}</strong></span>
          <span>库表 <strong>{health?.tables_count ?? "—"}</strong></span>
        </div>
      </nav>

      {error ? (
        <div className="mk-banner mk-banner--error">
          <AlertTriangle size={16} />
          <span>{error}</span>
        </div>
      ) : null}

      {overview && overview.structure_warnings.length > 0 ? (
        <div className="mk-banner mk-banner--warn">
          <ShieldAlert size={16} />
          <div>
            {overview.structure_warnings.map((w) => (
              <div key={w}>{w}</div>
            ))}
          </div>
        </div>
      ) : null}

      <main className="mk-body">
        {tab === "radar" ? <LiveRadarTab onSelectStock={(q) => void openStock(q)} /> : null}
        {tab === "risk" ? <RiskSignalsPanel onSelectStock={(q) => void openStock(q)} /> : null}
        {tab === "help" ? <HelpGlossaryPanel /> : null}
        {tab === "overview" ? (
          <div className="mk-stack">
            <section className="mk-kpi-grid">
              <article className={`mk-kpi mk-kpi--${tone}`}>
                <span className="mk-kpi__label">亏钱效应指数 (0–100)</span>
                <strong className="mk-kpi__val">{lat?.loss_effect_index?.toFixed(2) ?? "—"}</strong>
                <span className="mk-kpi__sub">
                  {lat?.loss_regime_cn ?? "—"} · 赚钱效应 {lat?.profit_effect_index?.toFixed(1) ?? "—"}
                </span>
              </article>

              <article className="mk-kpi">
                <span className="mk-kpi__label">情绪周期</span>
                <strong className="mk-kpi__val">{lat?.cycle_label_cn ?? "—"}</strong>
                <span className="mk-kpi__sub">
                  最高 {lat?.max_streak ?? 0} 板 · 1→2 晋级 {fmtPct(lat?.first_to_second_rate, 1)}
                </span>
              </article>

              <article className="mk-kpi">
                <span className="mk-kpi__label">当日 A 杀家数 / 均 5 日 A 杀</span>
                <strong className="mk-kpi__val mk-down">
                  {lat?.a_kill_count ?? 0} 家 · {fmtPct(lat?.a_kill_avg_dd_5d, 2)}
                </strong>
                <span className="mk-kpi__sub">
                  最深 {fmtPct(lat?.a_kill_worst_dd_5d, 2)} ({lat?.worst_a_kill_name ?? "—"})
                </span>
              </article>

              <article className="mk-kpi">
                <span className="mk-kpi__label">全市场广度 / 涨跌停</span>
                <strong className="mk-kpi__val">
                  <span className="mk-up">{lat?.up_count ?? 0}</span> / <span className="mk-down">{lat?.down_count ?? 0}</span>
                </strong>
                <span className="mk-kpi__sub">
                  涨停 {lat?.limit_up_count ?? 0} · 跌停 {lat?.limit_down_count ?? 0} · 中位 {fmtPct(lat?.median_ret_1d, 2)}
                </span>
              </article>

              <article className="mk-kpi">
                <span className="mk-kpi__label">两市成交额 & 接力溢价</span>
                <strong className="mk-kpi__val">{fmtYi(lat?.total_amount)}</strong>
                <span className="mk-kpi__sub">
                  昨涨停今溢价 {fmtPct(lat?.prev_limit_up_next_ret, 2)} · 站上MA20 {fmtPct(lat?.above_ma20_ratio, 1)}
                </span>
              </article>
            </section>

            <section className="mk-card">
              <div className="mk-card__head">
                <h2>
                  <Radio size={14} className="mk-inline-icon" /> 大盘实时分时（腾讯直连 · 盘中自动每12秒刷新）
                </h2>
                <div className="mk-filters">
                  {[
                    { code: "sh000001", label: "上证指数" },
                    { code: "sz399001", label: "深证成指" },
                    { code: "sz399006", label: "创业板指" },
                    { code: "sh000300", label: "沪深300" }
                  ].map((idx) => (
                    <button
                      key={idx.code}
                      type="button"
                      className={indexCode === idx.code ? "mk-btn mk-btn--primary" : "mk-btn"}
                      onClick={() => setIndexCode(idx.code)}
                    >
                      {idx.label}
                    </button>
                  ))}
                  <button type="button" className="mk-btn" onClick={() => loadIndexIntraday(indexCode)}>
                    <RefreshCw size={13} />
                    <span>刷分时</span>
                  </button>
                </div>
              </div>
              {indexIntraday ? (
                <IntradayChart data={indexIntraday} height={245} compact />
              ) : (
                <p className="mk-muted">{indexIntradayErr || "正在拉取大盘分时数据..."}</p>
              )}
            </section>

            <section className="mk-two-col">
              <div className="mk-card">
                <div className="mk-card__head">
                  <h2>近 20 日亏钱效应指数与 A 杀扩散趋势</h2>
                  <span>悬停节点查看明细</span>
                </div>
                <LossTrendChart series={overview?.series ?? []} />
              </div>

              <div className="mk-card">
                <div className="mk-card__head">
                  <h2>亏钱效应指数 · 5 项透明分项（各 0–20 分）</h2>
                  <span>强势股跌停 {lat?.recent_strong_limit_down_count ?? 0}（一字 {lat?.recent_strong_one_word_ld_count ?? 0}）</span>
                </div>
                <div className="mk-subscores">
                  {subScores.map((s) => (
                    <div key={s.label} className="mk-bar-row">
                      <div className="mk-bar-row__meta">
                        <span>{s.label}</span>
                        <strong>{s.value.toFixed(2)} / 20</strong>
                      </div>
                      <div className="mk-bar-track">
                        <div className="mk-bar-fill" style={{ width: `${Math.min(100, (s.value / 20) * 100)}%` }} />
                      </div>
                    </div>
                  ))}
                </div>
                {lat?.rule_reason ? <p className="mk-note">周期判定依据：{lat.rule_reason}</p> : null}
              </div>
            </section>

            <section className="mk-card">
              <div className="mk-card__head">
                <h2>当日 A 杀幅度最深 Top {lossEffect?.top_a_kill_stocks.length ?? 0}（点击行查看 K 线与复盘）</h2>
                <span>口径：近20日曾连板(≥2)或涨≥30%的非ST强势股，后复权5/10/20日高点回撤</span>
              </div>
              <div className="mk-table-wrap">
                <table className="mk-table">
                  <thead>
                    <tr>
                      <th>代码</th>
                      <th>名称</th>
                      <th>板块</th>
                      <th>收盘</th>
                      <th>当日涨跌</th>
                      <th>5日A杀幅度</th>
                      <th>10日回撤</th>
                      <th>近5日跌停(一字)</th>
                      <th>20日最高连板</th>
                      <th>成交额</th>
                      <th>严重度</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(lossEffect?.top_a_kill_stocks ?? []).map((r) => (
                      <tr key={r.ts_code} className="mk-row-click" onClick={() => void openStock(r.ts_code)}>
                        <td className="mk-mono">{r.ts_code}</td>
                        <td><strong>{r.name ?? "—"}</strong></td>
                        <td>{r.board}</td>
                        <td className="mk-mono">{r.close.toFixed(2)}</td>
                        <td className={`mk-mono ${pctClass(r.ret_1d)}`}>{fmtPct(r.ret_1d)}</td>
                        <td className="mk-mono mk-down"><strong>{fmtPct(r.dd_from_5d_high)}</strong></td>
                        <td className="mk-mono mk-down">{fmtPct(r.dd_from_10d_high)}</td>
                        <td className="mk-mono">{r.limit_down_cnt_5d} ({r.one_word_ld_cnt_5d})</td>
                        <td className="mk-mono">{r.hist_max_streak_20d}板</td>
                        <td className="mk-mono">{fmtYi(r.amount)}</td>
                        <td>
                          <span className={`mk-pill mk-pill--${r.a_kill_severity === "EXTREME_A_KILL" ? "bad" : "warn"}`}>
                            {r.a_kill_severity === "EXTREME_A_KILL" ? "极端A杀" : r.a_kill_severity === "SEVERE_A_KILL" ? "重度A杀" : "中度A杀"}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            {lossEffect?.empirical_validation_2018_now ? (
              <section className="mk-card">
                <div className="mk-card__head">
                  <h2>2018–至今 · 五档亏钱效应历史实证统计</h2>
                  <span>验证各情绪档位次日真实接力溢价与未来5日沪深300表现</span>
                </div>
                <div className="mk-table-wrap">
                  <table className="mk-table">
                    <thead>
                      <tr>
                        <th>档位</th>
                        <th>天数</th>
                        <th>均亏钱效应</th>
                        <th>均A杀家数</th>
                        <th>均5日A杀</th>
                        <th>次日中位数</th>
                        <th>次日涨停溢价</th>
                        <th>次日1→2晋级</th>
                        <th>沪深300未来5日</th>
                      </tr>
                    </thead>
                    <tbody>
                      {lossEffect.empirical_validation_2018_now.map((r) => (
                        <tr key={r.regime}>
                          <td><strong>{r.regime_cn}</strong></td>
                          <td className="mk-mono">{r.days}</td>
                          <td className="mk-mono">{r.avg_loss_effect_idx?.toFixed(1) ?? "—"}</td>
                          <td className="mk-mono">{r.avg_akill_cnt?.toFixed(1) ?? "—"}</td>
                          <td className="mk-mono mk-down">{fmtPct(r.avg_akill_dd5d_pct, 2, false)}</td>
                          <td className={`mk-mono ${pctClass(r.next_day_median_ret_pct)}`}>{fmtPct(r.next_day_median_ret_pct, 3, false)}</td>
                          <td className={`mk-mono ${pctClass(r.next_day_lu_premium_pct)}`}>{fmtPct(r.next_day_lu_premium_pct, 3, false)}</td>
                          <td className="mk-mono">{r.next_day_1to2_rate_pct?.toFixed(2) ?? "—"}%</td>
                          <td className={`mk-mono ${pctClass(r.hs300_fwd_5d_pct)}`}>{fmtPct(r.hs300_fwd_5d_pct, 3, false)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            ) : null}
          </div>
        ) : null}

        {tab === "boards" ? (
          <div className="mk-stack">
            <section className="mk-card">
              <div className="mk-card__head">
                <h2>固定 9 大核心方向全景扫描（消费 / 农业 / 电池 / 科技 / 资源 / 金融 / 医药 / 军工 / 电力）</h2>
                <span>防漏项机制 · 各方向展示 5 日最强代表细分</span>
              </div>
              <div className="mk-domain-grid">
                {(boards?.fixed_nine_domains ?? []).map((d) => {
                  const b = d.lead_board;
                  return (
                    <article key={d.domain} className="mk-domain-card">
                      <div className="mk-domain-card__top">
                        <strong>{d.domain}</strong>
                        <span className="mk-pill">{b?.board_state_cn ?? "无数据"}</span>
                      </div>
                      <div className="mk-domain-card__name">{b?.board_name ?? "—"}</div>
                      <div className="mk-domain-card__nums">
                        <span className={pctClass(b?.ret_1d)}>1D {fmtPct(b?.ret_1d)}</span>
                        <span className={pctClass(b?.ret_5d)}>5D {fmtPct(b?.ret_5d)}</span>
                        <span className={pctClass(b?.ret_20d)}>20D {fmtPct(b?.ret_20d)}</span>
                      </div>
                      <div className="mk-domain-card__foot">
                        <span>涨停 {b?.limit_up_count ?? 0} · 涨占比 {fmtPct(b?.up_ratio, 0)}</span>
                        {b?.leader_ts_code ? (
                          <button type="button" className="mk-link" onClick={() => void openStock(b.leader_ts_code!)}>
                            {b.leader_name ?? b.leader_ts_code}
                          </button>
                        ) : null}
                      </div>
                    </article>
                  );
                })}
              </div>
            </section>

            <section className="mk-card">
              <div className="mk-card__head">
                <h2>五维板块轮动状态表</h2>
                <div className="mk-filters">
                  <select value={boardType} onChange={(e) => setBoardType(e.target.value)}>
                    <option value="industry">行业板块</option>
                    <option value="concept">概念板块</option>
                    <option value="sub_industry">细分行业</option>
                    <option value="style">风格板块</option>
                  </select>
                  <select value={boardState} onChange={(e) => setBoardState(e.target.value)}>
                    <option value="all">全部非中性状态</option>
                    <option value="MAIN_LINE">持续主线</option>
                    <option value="LAUNCH">启动加速</option>
                    <option value="REFLOW">分歧回流</option>
                    <option value="FADING">高位退潮</option>
                    <option value="NEUTRAL">中性观察</option>
                  </select>
                </div>
              </div>
              <div className="mk-table-wrap">
                <table className="mk-table">
                  <thead>
                    <tr>
                      <th>板块</th>
                      <th>状态</th>
                      <th>1日</th>
                      <th>5日</th>
                      <th>20日</th>
                      <th>5日超额</th>
                      <th>量能比</th>
                      <th>排名变化</th>
                      <th>上涨占比</th>
                      <th>涨停数</th>
                      <th>领涨股</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(boards?.items ?? []).map((b) => (
                      <tr key={b.board_id}>
                        <td><strong>{b.board_name}</strong> <span className="mk-muted">{b.board_id}</span></td>
                        <td><span className="mk-pill">{b.board_state_cn}</span></td>
                        <td className={`mk-mono ${pctClass(b.ret_1d)}`}>{fmtPct(b.ret_1d)}</td>
                        <td className={`mk-mono ${pctClass(b.ret_5d)}`}>{fmtPct(b.ret_5d)}</td>
                        <td className={`mk-mono ${pctClass(b.ret_20d)}`}>{fmtPct(b.ret_20d)}</td>
                        <td className={`mk-mono ${pctClass(b.rs_vs_hs300_5d)}`}>{fmtPct(b.rs_vs_hs300_5d)}</td>
                        <td className="mk-mono">{b.amount_ratio_5d?.toFixed(2) ?? "—"}x</td>
                        <td className="mk-mono">{b.rank_change_5d != null ? `${b.rank_change_5d > 0 ? "+" : ""}${b.rank_change_5d}` : "—"}</td>
                        <td className="mk-mono">{fmtPct(b.up_ratio, 0)}</td>
                        <td className="mk-mono">{b.limit_up_count ?? "—"}</td>
                        <td>
                          {b.leader_ts_code ? (
                            <button type="button" className="mk-link" onClick={() => void openStock(b.leader_ts_code!)}>
                              {b.leader_name ?? b.leader_ts_code}
                            </button>
                          ) : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
            <SectorLinkagePanel onSelectStock={(q) => void openStock(q)} />
          </div>
        ) : null}

        {tab === "leaders" ? (
          <div className="mk-stack">
            <DragonLifecyclePanel dateInput={dateInput} onSelectStock={(q) => void openStock(q)} />
            <section className="mk-card">
              <div className="mk-card__head">
                <h2>六类客观龙头候选（仅复盘观察与风险标注）</h2>
                <div className="mk-filters">
                  <select value={leaderRole} onChange={(e) => setLeaderRole(e.target.value)}>
                    <option value="all">全部六类角色</option>
                    <option value="HEIGHT_LEADER">高度龙头</option>
                    <option value="BOARD_LEADER">板块龙头</option>
                    <option value="CAPACITY_LEADER">容量龙头</option>
                    <option value="TREND_LEADER">趋势龙头</option>
                    <option value="PIONEER_LEADER">先锋龙头</option>
                    <option value="CATCHUP_LEADER">补涨龙头</option>
                  </select>
                </div>
              </div>
              <div className="mk-table-wrap">
                <table className="mk-table">
                  <thead>
                    <tr>
                      <th>角色</th>
                      <th>代码/名称</th>
                      <th>连板</th>
                      <th>当日</th>
                      <th>5日</th>
                      <th>20日</th>
                      <th>成交额</th>
                      <th>5日换手</th>
                      <th>所属板块</th>
                      <th>风险标签</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(leaders?.candidates ?? []).map((c) => (
                      <tr key={`${c.leader_role}-${c.ts_code}`} className="mk-row-click" onClick={() => void openStock(c.ts_code)}>
                        <td><span className="mk-pill">{c.role_label_cn} #{c.role_rank}</span></td>
                        <td><strong>{c.name ?? "—"}</strong> <span className="mk-muted">{c.ts_code}</span></td>
                        <td className="mk-mono">{c.streak_limit_up}板</td>
                        <td className={`mk-mono ${pctClass(c.ret_1d)}`}>{fmtPct(c.ret_1d)}</td>
                        <td className={`mk-mono ${pctClass(c.ret_5d)}`}>{fmtPct(c.ret_5d)}</td>
                        <td className={`mk-mono ${pctClass(c.ret_20d)}`}>{fmtPct(c.ret_20d)}</td>
                        <td className="mk-mono">{fmtYi(c.amount)}</td>
                        <td className="mk-mono">{c.turnover_sum_5d != null ? `${c.turnover_sum_5d.toFixed(1)}%` : "—"}</td>
                        <td>{c.related_board_name ?? "—"}</td>
                        <td className="mk-muted">{c.risk_flags || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            <section className="mk-card">
              <div className="mk-card__head">
                <h2>当日非 ST 涨停连板梯队（Top {leaders?.ladder.length ?? 0}）</h2>
                <span>含官方涨停池首封时间、炸板次数与封单额</span>
              </div>
              <div className="mk-table-wrap">
                <table className="mk-table">
                  <thead>
                    <tr>
                      <th>连板</th>
                      <th>代码/名称</th>
                      <th>板块</th>
                      <th>收盘</th>
                      <th>涨幅</th>
                      <th>成交额</th>
                      <th>换手率</th>
                      <th>首封时间</th>
                      <th>炸板</th>
                      <th>封单额</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(leaders?.ladder ?? []).map((l) => (
                      <tr key={l.ts_code} className="mk-row-click" onClick={() => void openStock(l.ts_code)}>
                        <td><span className="mk-pill mk-pill--up">{l.streak_count}连板</span></td>
                        <td><strong>{l.name ?? "—"}</strong> <span className="mk-muted">{l.ts_code}</span></td>
                        <td>{l.board}</td>
                        <td className="mk-mono">{l.close.toFixed(2)}</td>
                        <td className="mk-mono mk-up">{fmtPct(l.pct_chg, 2, false)}</td>
                        <td className="mk-mono">{fmtYi(l.amount)}</td>
                        <td className="mk-mono">{l.turnover_rate != null ? `${l.turnover_rate.toFixed(1)}%` : "—"}</td>
                        <td className="mk-mono">{l.first_limit_time ?? "—"}</td>
                        <td className="mk-mono">{l.break_count ?? "—"}</td>
                        <td className="mk-mono">{l.seal_amount != null ? fmtYi(l.seal_amount) : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </div>
        ) : null}

        {tab === "scan" ? (
          <section className="mk-card">
            <div className="mk-card__head">
              <h2>全市场量化因子扫描（Rust + DuckDB 毫秒级查询）</h2>
              <div className="mk-filters">
                <select value={scanBoard} onChange={(e) => setScanBoard(e.target.value)}>
                  <option value="all">全市场 (主板+创业板)</option>
                  <option value="SH_MAIN">沪市主板</option>
                  <option value="SZ_MAIN">深市主板</option>
                  <option value="CHINEXT">创业板 20cm</option>
                </select>
                <select value={scanSort} onChange={(e) => setScanSort(e.target.value)}>
                  <option value="ret_20d">按 20 日涨幅</option>
                  <option value="ret_5d">按 5 日涨幅</option>
                  <option value="ret_1d">按当日涨幅</option>
                  <option value="amount">按成交额</option>
                  <option value="vol_ratio_5d">按 5 日量比</option>
                  <option value="turnover_rate">按换手率</option>
                  <option value="streak">按连板高度</option>
                </select>
                <label className="mk-inline-input">
                  <span>成交额≥(亿)</span>
                  <input value={scanMinAmtYi} onChange={(e) => setScanMinAmtYi(e.target.value)} />
                </label>
                <label className="mk-check">
                  <input type="checkbox" checked={scanAboveMa20} onChange={(e) => setScanAboveMa20(e.target.checked)} />
                  <span>站上 MA20</span>
                </label>
              </div>
            </div>
            <div className="mk-table-wrap">
              <table className="mk-table">
                <thead>
                  <tr>
                    <th>代码/名称</th>
                    <th>板块</th>
                    <th>收盘</th>
                    <th>当日</th>
                    <th>5日</th>
                    <th>20日</th>
                    <th>20日百分位</th>
                    <th>成交额</th>
                    <th>量比</th>
                    <th>换手</th>
                    <th>距20日高回撤</th>
                    <th>连板</th>
                  </tr>
                </thead>
                <tbody>
                  {(scan?.items ?? []).map((s) => (
                    <tr key={s.ts_code} className="mk-row-click" onClick={() => void openStock(s.ts_code)}>
                      <td><strong>{s.name ?? "—"}</strong> <span className="mk-muted">{s.ts_code}</span></td>
                      <td>{s.board}</td>
                      <td className="mk-mono">{s.close.toFixed(2)}</td>
                      <td className={`mk-mono ${pctClass(s.ret_1d)}`}>{fmtPct(s.ret_1d)}</td>
                      <td className={`mk-mono ${pctClass(s.ret_5d)}`}>{fmtPct(s.ret_5d)}</td>
                      <td className={`mk-mono ${pctClass(s.ret_20d)}`}>{fmtPct(s.ret_20d)}</td>
                      <td className="mk-mono">{s.ret_20d_pct_rank != null ? `${(s.ret_20d_pct_rank * 100).toFixed(1)}%` : "—"}</td>
                      <td className="mk-mono">{fmtYi(s.amount)}</td>
                      <td className="mk-mono">{s.vol_ratio_5d?.toFixed(2) ?? "—"}</td>
                      <td className="mk-mono">{s.turnover_rate != null ? `${s.turnover_rate.toFixed(1)}%` : "—"}</td>
                      <td className="mk-mono mk-down">{fmtPct(s.drawdown_from_20d_high)}</td>
                      <td className="mk-mono">{s.streak_limit_up > 0 ? `${s.streak_limit_up}板` : "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        ) : null}

        {tab === "backtest" ? (
          <div className="mk-stack">
            <section className="mk-card">
              <div className="mk-card__head">
                <h2>Rust + Rayon A 股真实约束回测实验室（15 大策略 · 含 5 大实证超短战法）</h2>
                <span>强制 T+1 · 严格因果 9:25 竞价触发 · 一字涨停拦截 · 跌停顺延 · 保留退市股 · 显式双边摩擦</span>
              </div>
              <div className="mk-bt-controls">
                <label>
                  <span>单策略深钻</span>
                  <select value={btStrategy} onChange={(e) => setBtStrategy(e.target.value)}>
                    <option value="chinext_20cm_panic_rebound">[超短] 20cm 创业板强势股恐慌低开反抽 (H=1)</option>
                    <option value="bull_crash_open_rebound">[超短] 多头趋势急杀隔夜错杀反抽 (H=1)</option>
                    <option value="ice_point_anti_nuclear">[超短] 情绪冰点强势股反核低吸 (H=1)</option>
                    <option value="zhaban_weak_to_strong">[超短] 炸板次日竞价弱转强 (H=1)</option>
                    <option value="leader_first_yin_open">[超短] 真·连板龙头首阴反核承接 (H=1)</option>
                    <option value="rsrs_timing">[择时] 光大金工 RSRS 修正斜率择时</option>
                    <option value="board_momentum_rotation">[轮动] 行业板块 R² 加权斜率轮动</option>
                    <option value="pocket_pivot_rps">[启动] 陶博士 RPS + 口袋支点</option>
                    <option value="vcp_breakout">[突破] Minervini VCP 波动收缩突破</option>
                    <option value="limit_up_pullback">[短线] 涨停回马枪 / 龙头首阴低吸</option>
                    <option value="short_term_reversal">[反转] 5日超跌缩量反转</option>
                    <option value="pullback_low_absorb">[低吸] 强势趋势低吸回踩</option>
                    <option value="breakout_momentum">[突破] 放量20日新高突破</option>
                    <option value="first_to_second">[接力] 首板接力 (一进二)</option>
                    <option value="second_to_third">[接力] 二板接力 (二进三)</option>
                  </select>
                </label>
                <label>
                  <span>起始日期</span>
                  <input value={btStart} onChange={(e) => setBtStart(e.target.value)} />
                </label>
                <label>
                  <span>持有交易日 (≥1)</span>
                  <input value={btHold} onChange={(e) => setBtHold(e.target.value)} />
                </label>
                <label>
                  <span>亏钱效应过滤上限 (留空不过滤)</span>
                  <input value={btMaxLoss} onChange={(e) => setBtMaxLoss(e.target.value)} placeholder="如 45 或 65" />
                </label>
                <button
                  type="button"
                  className="mk-btn"
                  onClick={() => {
                    setBtHold("1");
                    setBtCatFilter("超短战法");
                    void handleRunCompare(1);
                  }}
                  disabled={btCompareBusy}
                >
                  <span>一键超短对比 (H=1)</span>
                </button>
                <button type="button" className="mk-btn mk-btn--primary" onClick={() => void handleRunCompare()} disabled={btCompareBusy}>
                  <Play size={14} />
                  <span>{btCompareBusy ? "15策略并行回测中..." : "15 策略同屏对比排行"}</span>
                </button>
                <button type="button" className="mk-btn" onClick={() => void handleRunBacktest()} disabled={btBusy}>
                  <span>{btBusy ? "计算中..." : "单策略深钻"}</span>
                </button>
              </div>
              {btCompare ? (
                <p className="mk-note">
                  同屏对比区间：<strong>{fmtDate(btCompare.start_date)} ~ {fmtDate(btCompare.end_date)}</strong>（样本外分界 {btCompare.oos_split_date}，持有 T+{btCompare.hold_days}，
                  {btCompare.max_loss_effect != null ? `亏钱效应 ≤ ${btCompare.max_loss_effect}` : "无亏钱效应过滤"}）·
                  Rust Rayon 并行总耗时 <strong>{btCompare.total_elapsed_ms} ms</strong> · 点击任意策略行立即展开下方多周期扫参 & 分层剖析
                </p>
              ) : null}
            </section>

            {btCompare ? (
              <section className="mk-card">
                <div className="mk-card__head">
                  <h2>15 大开源经典 & 超短战法 · 同屏真实约束排行榜</h2>
                  <div className="mk-filters">
                    <select
                      value={btCatFilter}
                      onChange={(e) => setBtCatFilter(e.target.value as "ALL" | "超短战法" | "CLASSIC")}
                    >
                      <option value="ALL">全部 15 大策略</option>
                      <option value="超短战法">仅看 5 大超短战法</option>
                      <option value="CLASSIC">仅看 10 大经典波段/轮动/接力</option>
                    </select>
                    <select
                      value={btSortKey}
                      onChange={(e) => setBtSortKey(e.target.value as "oos_mean" | "overall_pf" | "overall_win" | "overall_mean")}
                    >
                      <option value="oos_mean">按样本外(≥2024)均收益排序</option>
                      <option value="overall_pf">按全样本盈亏比排序</option>
                      <option value="overall_mean">按全样本均净收益排序</option>
                      <option value="overall_win">按全样本胜率排序</option>
                    </select>
                  </div>
                </div>
                <div className="mk-table-wrap">
                  <table className="mk-table">
                    <thead>
                      <tr>
                        <th>#</th>
                        <th>策略名称</th>
                        <th>流派</th>
                        <th>成交笔数(成交率)</th>
                        <th>摩擦</th>
                        <th>全样本胜率</th>
                        <th>全样本均净收益</th>
                        <th>盈亏比</th>
                        <th>样本内(&lt;2024)</th>
                        <th>样本外(≥2024)</th>
                        <th>样本外胜率</th>
                        <th>耗时</th>
                      </tr>
                    </thead>
                    <tbody>
                      {[...btCompare.strategies]
                        .filter((r) => {
                          if (btCatFilter === "超短战法") return r.category === "超短战法";
                          if (btCatFilter === "CLASSIC") return r.category !== "超短战法";
                          return true;
                        })
                        .sort((a, b) => {
                          if (btSortKey === "overall_pf") return (b.overall.profit_factor ?? -1) - (a.overall.profit_factor ?? -1);
                          if (btSortKey === "overall_win") return (b.overall.win_rate_pct ?? -1) - (a.overall.win_rate_pct ?? -1);
                          if (btSortKey === "overall_mean") return (b.overall.mean_net_ret_pct ?? -999) - (a.overall.mean_net_ret_pct ?? -999);
                          return (b.out_of_sample.mean_net_ret_pct ?? -999) - (a.out_of_sample.mean_net_ret_pct ?? -999);
                        })
                        .map((row, idx) => (
                          <tr
                            key={row.strategy}
                            className={`mk-row-click ${btStrategy === row.strategy ? "mk-row-active" : ""}`}
                            onClick={() => void handleRunBacktest(row.strategy)}
                          >
                            <td className="mk-mono"><strong>{idx + 1}</strong></td>
                            <td>
                              <strong>{row.strategy_name}</strong>
                              {row.extra_note ? <div className="mk-muted">{row.extra_note}</div> : null}
                            </td>
                            <td><span className="mk-pill">{row.category}</span></td>
                            <td className="mk-mono">{row.filled_trades.toLocaleString()} ({row.fill_rate_pct}%)</td>
                            <td className="mk-mono">{row.round_trip_cost_pct}%</td>
                            <td className="mk-mono">{row.overall.win_rate_pct ?? "—"}%</td>
                            <td className={`mk-mono ${pctClass(row.overall.mean_net_ret_pct)}`}>
                              <strong>{fmtPct(row.overall.mean_net_ret_pct, 3, false)}</strong>
                            </td>
                            <td className="mk-mono">{row.overall.profit_factor ?? "—"}</td>
                            <td className={`mk-mono ${pctClass(row.in_sample.mean_net_ret_pct)}`}>
                              {fmtPct(row.in_sample.mean_net_ret_pct, 3, false)}
                            </td>
                            <td className={`mk-mono ${pctClass(row.out_of_sample.mean_net_ret_pct)}`}>
                              <strong>{fmtPct(row.out_of_sample.mean_net_ret_pct, 3, false)}</strong>
                            </td>
                            <td className="mk-mono">{row.out_of_sample.win_rate_pct ?? "—"}%</td>
                            <td className="mk-mono mk-muted">{row.elapsed_ms} ms</td>
                          </tr>
                        ))}
                    </tbody>
                  </table>
                </div>
              </section>
            ) : null}

            {backtest ? (
              <>
                <section className="mk-card">
                  <div className="mk-card__head">
                    <h2>单策略深钻：{backtest.strategy_name} [{backtest.category}]</h2>
                    <span>{backtest.description}</span>
                  </div>
                  {backtest.extra_note ? <p className="mk-note" style={{ marginTop: 0, borderTop: "none", paddingTop: 0 }}><strong>{backtest.extra_note}</strong></p> : null}
                  <p className="mk-note">
                    引擎：<strong>{backtest.engine}</strong> · 耗时 <strong>{backtest.elapsed_ms} ms</strong>（含 5 组持有期并行扫参）·
                    双边摩擦 {backtest.costs.round_trip_cost_pct}% ·
                    总信号 {backtest.execution_audit.total_signals} · 成交 {backtest.execution_audit.filled_trades}（成交率 {backtest.execution_audit.fill_rate_pct}%）·
                    一字涨停拦截 {backtest.execution_audit.blocked_limit_up_open} · 停牌拦截 {backtest.execution_audit.blocked_suspended} ·
                    一字跌停顺延卖出 {backtest.execution_audit.delayed_limit_down_exits}
                  </p>
                </section>
                <section className="mk-kpi-grid">
                  {[
                    { title: "全样本净收益", s: backtest.overall },
                    { title: `样本内 (<${backtest.oos_split_date})`, s: backtest.in_sample },
                    { title: `样本外 (≥${backtest.oos_split_date})`, s: backtest.out_of_sample }
                  ].map((blk) => (
                    <article key={blk.title} className="mk-kpi">
                      <span className="mk-kpi__label">{blk.title} ({blk.s.trades} 笔)</span>
                      <strong className={`mk-kpi__val ${pctClass(blk.s.mean_net_ret_pct)}`}>
                        {fmtPct(blk.s.mean_net_ret_pct, 3, false)}
                      </strong>
                      <span className="mk-kpi__sub">
                        胜率 {blk.s.win_rate_pct ?? "—"}% · 盈亏比 {blk.s.profit_factor ?? "—"} · 中位 {fmtPct(blk.s.median_net_ret_pct, 3, false)}
                      </span>
                    </article>
                  ))}
                </section>

                <section className="mk-two-col">
                  <div className="mk-card">
                    <div className="mk-card__head">
                      <h2>Rayon 并行多持有期扫参（1 / 2 / 3 / 5 / 10 日）</h2>
                    </div>
                    <table className="mk-table">
                      <thead>
                        <tr>
                          <th>持有期</th>
                          <th>成交笔数</th>
                          <th>胜率</th>
                          <th>均净收益</th>
                          <th>中位收益</th>
                          <th>盈亏比</th>
                        </tr>
                      </thead>
                      <tbody>
                        {backtest.horizon_sweep.map((h) => (
                          <tr key={h.hold_days}>
                            <td className="mk-mono"><strong>T+{h.hold_days}</strong></td>
                            <td className="mk-mono">{h.filled_trades}</td>
                            <td className="mk-mono">{h.win_rate_pct ?? "—"}%</td>
                            <td className={`mk-mono ${pctClass(h.mean_net_ret_pct)}`}>{fmtPct(h.mean_net_ret_pct, 3, false)}</td>
                            <td className={`mk-mono ${pctClass(h.median_net_ret_pct)}`}>{fmtPct(h.median_net_ret_pct, 3, false)}</td>
                            <td className="mk-mono">{h.profit_factor ?? "—"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  <div className="mk-card">
                    <div className="mk-card__head">
                      <h2>按「亏钱效应指数」档位分层表现</h2>
                    </div>
                    <table className="mk-table">
                      <thead>
                        <tr>
                          <th>信号日亏钱效应档位</th>
                          <th>笔数</th>
                          <th>胜率</th>
                          <th>均净收益</th>
                          <th>盈亏比</th>
                        </tr>
                      </thead>
                      <tbody>
                        {Object.entries(backtest.by_loss_regime).map(([k, s]) => (
                          <tr key={k}>
                            <td><strong>{LOSS_REGIME_CN[k] ?? k}</strong></td>
                            <td className="mk-mono">{s.trades}</td>
                            <td className="mk-mono">{s.win_rate_pct ?? "—"}%</td>
                            <td className={`mk-mono ${pctClass(s.mean_net_ret_pct)}`}>{fmtPct(s.mean_net_ret_pct, 3, false)}</td>
                            <td className="mk-mono">{s.profit_factor ?? "—"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </section>

                <section className="mk-card">
                  <div className="mk-card__head">
                    <h2>按市场情绪周期分层表现</h2>
                  </div>
                  <table className="mk-table">
                    <thead>
                      <tr>
                        <th>情绪周期</th>
                        <th>成交笔数</th>
                        <th>胜率</th>
                        <th>均净收益</th>
                        <th>中位收益</th>
                        <th>盈亏比</th>
                        <th>单笔最大亏损</th>
                      </tr>
                    </thead>
                    <tbody>
                      {Object.entries(backtest.by_market_cycle).map(([k, s]) => (
                        <tr key={k}>
                          <td><strong>{CYCLE_CN[k] ?? k}</strong> <span className="mk-muted">{k}</span></td>
                          <td className="mk-mono">{s.trades}</td>
                          <td className="mk-mono">{s.win_rate_pct ?? "—"}%</td>
                          <td className={`mk-mono ${pctClass(s.mean_net_ret_pct)}`}>{fmtPct(s.mean_net_ret_pct, 3, false)}</td>
                          <td className={`mk-mono ${pctClass(s.median_net_ret_pct)}`}>{fmtPct(s.median_net_ret_pct, 3, false)}</td>
                          <td className="mk-mono">{s.profit_factor ?? "—"}</td>
                          <td className="mk-mono mk-down">{fmtPct(s.max_loss_pct, 2, false)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </section>
              </>
            ) : null}
          </div>
        ) : null}
      </main>

      {stockDetail || stockLoading ? (
        <aside className="mk-drawer" aria-label="个股复盘抽屉">
          <div className="mk-drawer__head">
            <div>
              <h3>
                {stockDetail
                  ? `${stockDetail.stock.name ?? ""} (${stockDetail.stock.ts_code})`
                  : "正在加载个股数据..."}
              </h3>
              {stockDetail ? (
                <span>
                  {stockDetail.stock.board} · {stockDetail.stock.is_st ? "ST" : "非ST"} · 状态 {stockDetail.stock.list_status}
                </span>
              ) : null}
            </div>
            <button type="button" className="mk-icon-btn" onClick={() => setStockDetail(null)} aria-label="关闭">
              <X size={18} />
            </button>
          </div>

          {stockDetail ? (
            <div className="mk-drawer__body">
              <div className="mk-chart-switch">
                <div className="mk-filters">
                  <button
                    type="button"
                    className={stockChartMode === "intraday" ? "mk-btn mk-btn--primary" : "mk-btn"}
                    onClick={() => setStockChartMode("intraday")}
                  >
                    实时分时图
                  </button>
                  <button
                    type="button"
                    className={stockChartMode === "structure5m" ? "mk-btn mk-btn--primary" : "mk-btn"}
                    onClick={() => setStockChartMode("structure5m")}
                  >
                    5分钟结构 (SMC/中枢)
                  </button>
                  <button
                    type="button"
                    className={stockChartMode === "kline" ? "mk-btn mk-btn--primary" : "mk-btn"}
                    onClick={() => setStockChartMode("kline")}
                  >
                    日线 K 线 · CYQ 筹码 ({stockDays}日)
                  </button>
                </div>
                {stockChartMode === "intraday" ? (
                  <button
                    type="button"
                    className="mk-btn"
                    onClick={() => {
                      fetchIntraday(stockDetail.stock.ts_code)
                        .then((r) => {
                          setStockIntraday(r);
                          setStockIntradayErr("");
                        })
                        .catch((err) => setStockIntradayErr(err instanceof Error ? err.message : "刷新失败"));
                    }}
                  >
                    <RefreshCw size={13} />
                    <span>刷新分时</span>
                  </button>
                ) : null}
              </div>

              {stockChartMode === "intraday" ? (
                stockIntraday ? (
                  <IntradayChart
                    data={stockIntraday}
                    height={310}
                    onRefresh={() => {
                      fetchIntraday(stockDetail.stock.ts_code)
                        .then((res) => {
                          setStockIntraday(res);
                          setStockIntradayErr("");
                        })
                        .catch((err) => {
                          setStockIntradayErr(err instanceof Error ? err.message : "实时分时刷新失败");
                        });
                    }}
                  />
                ) : (
                  <div className="mk-intraday-empty">{stockIntradayErr || "正在拉取个股实时分时..."}</div>
                )
              ) : stockChartMode === "structure5m" ? (
                stockStructure ? (
                  <StockStructure5m
                    data={stockStructure}
                    period={structPeriod}
                    count={structCount}
                    onChangeConfig={(np, nc) => {
                      setStructPeriod(np);
                      setStructCount(nc);
                    }}
                    onRefresh={() => loadStockStructure(stockDetail.stock.ts_code, structPeriod, structCount)}
                  />
                ) : (
                  <div className="mk-intraday-empty">{stockStructureErr || "正在拉取 5 分钟价格结构与缠论中枢..."}</div>
                )
              ) : (
                <StockKlinePro
                  bars={stockDetail.bars}
                  cyq={stockDetail.cyq}
                  majorSignals={stockDetail.major_signals}
                  days={stockDays}
                  onChangeDays={(d) => {
                    setStockDays(d);
                    void openStock(stockDetail.stock.ts_code, d);
                  }}
                />
              )}

              {/* Historical Analog K-NN Empirical Forecast (Pure Rust + Rayon) */}
              <AnalogForecastPanel
                data={stockAnalog}
                loading={stockAnalogLoading}
                error={stockAnalogErr}
                onSelectStock={(code) => void openStock(code)}
              />

              {/* CAPM Alpha / Beta Risk Attribution & Board Lead-Lag */}
              {(stockDetail.alpha_beta_market || stockDetail.alpha_beta_board) ? (
                <div className="mk-drawer-sec">
                  <h4>CAPM 阿尔法 / 贝塔归因与板块联动（滚动 OLS）</h4>
                  <div className="mk-ab-grid">
                    {[stockDetail.alpha_beta_market, stockDetail.alpha_beta_board]
                      .filter((x): x is NonNullable<typeof x> => x != null)
                      .map((ab) => (
                        <div key={`${ab.benchmark_code}-${ab.window_days}`} className="mk-ab-card">
                          <div className="mk-ab-card__head">
                            <strong>vs {ab.benchmark_name} ({ab.window_days}日)</strong>
                            <span className="mk-pill mk-pill--info">{ab.style_label}</span>
                          </div>
                          <div className="mk-ab-nums mk-mono">
                            <div>
                              <span className="mk-muted">年化Alpha</span>
                              <strong className={ab.alpha_ann_pct >= 0 ? "mk-up" : "mk-down"}>
                                {ab.alpha_ann_pct >= 0 ? "+" : ""}
                                {ab.alpha_ann_pct.toFixed(1)}%
                              </strong>
                            </div>
                            <div>
                              <span className="mk-muted">Beta (β)</span>
                              <strong>{ab.beta.toFixed(2)}</strong>
                            </div>
                            <div>
                              <span className="mk-muted">上行β⁺ / 下行β⁻</span>
                              <strong>
                                <span className="mk-up">{ab.upside_beta?.toFixed(2) ?? "—"}</span> /{" "}
                                <span className="mk-down">{ab.downside_beta?.toFixed(2) ?? "—"}</span>
                              </strong>
                            </div>
                            <div>
                              <span className="mk-muted">特质波动 IVol</span>
                              <strong>{ab.ivol_ann_pct.toFixed(1)}%</strong>
                            </div>
                            <div>
                              <span className="mk-muted">信息比 IR / R²</span>
                              <strong>
                                {ab.info_ratio?.toFixed(2) ?? "—"} · {(ab.r_squared * 100).toFixed(0)}%
                              </strong>
                            </div>
                            <div>
                              <span className="mk-muted">相关 / Lead-Lag</span>
                              <strong>
                                {ab.corr.toFixed(2)} ·{" "}
                                <span className={(ab.lead_lag_score ?? 0) > 0.05 ? "mk-up" : "mk-muted"}>
                                  {ab.lead_lag_score != null ? `${ab.lead_lag_score >= 0 ? "+" : ""}${ab.lead_lag_score.toFixed(2)}` : "—"}
                                </span>
                              </strong>
                            </div>
                          </div>
                        </div>
                      ))}
                  </div>
                </div>
              ) : null}

              {/* Individual Stock Margin Financing Telemetry */}
              {stockDetail.margin ? (
                <div className="mk-drawer-sec">
                  <h4>
                    个股融资盘与杠杆风险（截至 {fmtDate(stockDetail.margin.as_of_date)}）{" "}
                    <span className={`mk-pill ${stockDetail.margin.trap_warning ? "mk-pill--bad" : "mk-pill--info"}`}>
                      {stockDetail.margin.crowding_label}
                    </span>
                  </h4>
                  {stockDetail.margin.trap_warning ? (
                    <div className="mk-error" style={{ marginBottom: 8 }}>
                      ⚠ {stockDetail.margin.trap_warning}
                    </div>
                  ) : null}
                  <div className="mk-micro-grid mk-micro-grid--4col">
                    <div className="mk-micro-cell">
                      <span>融资余额</span>
                      <strong className="mk-mono">{stockDetail.margin.margin_balance_yi.toFixed(2)}亿</strong>
                      <small>
                        1日 {stockDetail.margin.margin_net_buy_1d_yi != null ? `${stockDetail.margin.margin_net_buy_1d_yi >= 0 ? "+" : ""}${stockDetail.margin.margin_net_buy_1d_yi.toFixed(2)}亿` : "—"}
                      </small>
                    </div>
                    <div className="mk-micro-cell">
                      <span>5日融资净变动</span>
                      <strong className={`mk-mono ${(stockDetail.margin.margin_net_buy_5d_yi ?? 0) >= 0 ? "mk-up" : "mk-down"}`}>
                        {stockDetail.margin.margin_net_buy_5d_yi != null
                          ? `${stockDetail.margin.margin_net_buy_5d_yi >= 0 ? "+" : ""}${stockDetail.margin.margin_net_buy_5d_yi.toFixed(2)}亿`
                          : "—"}
                      </strong>
                      <small>当日买入 {stockDetail.margin.margin_buy_yi.toFixed(2)}亿</small>
                    </div>
                    <div className="mk-micro-cell">
                      <span>融资占流通市值</span>
                      <strong className={`mk-mono ${(stockDetail.margin.margin_to_float_mv_pct ?? 0) >= 8 ? "mk-gold" : ""}`}>
                        {stockDetail.margin.margin_to_float_mv_pct != null ? `${stockDetail.margin.margin_to_float_mv_pct.toFixed(2)}%` : "—"}
                      </strong>
                      <small>高于5%偏高 · 高于8%极度拥挤</small>
                    </div>
                    <div className="mk-micro-cell">
                      <span>融资买入占成交额</span>
                      <strong className="mk-mono">
                        {stockDetail.margin.margin_buy_to_amount_pct != null ? `${stockDetail.margin.margin_buy_to_amount_pct.toFixed(1)}%` : "—"}
                      </strong>
                      <small>融券余额 {stockDetail.margin.short_balance_yi?.toFixed(3) ?? "0"}亿</small>
                    </div>
                  </div>
                </div>
              ) : null}

              {/* Daily Non-Repainting Divergences & Major Structural Signals */}
              {stockDetail.major_signals && stockDetail.major_signals.length > 0 ? (
                <div className="mk-drawer-sec">
                  <h4>日线重大信号与无未来函数背离（右窗冻结确认）</h4>
                  <div className="mk-sig-timeline">
                    {[...stockDetail.major_signals].reverse().map((sig, idx) => (
                      <div key={`${sig.code}-${sig.trade_date}-${idx}`} className={`mk-dsig-row mk-dsig-row--${sig.severity}`}>
                        <span className="mk-dsig-tag">{sig.short_tag}</span>
                        <span className="mk-mono mk-muted">{fmtDate(sig.trade_date)}</span>
                        <strong>{sig.title}</strong>
                        <span className="mk-dsig-detail">{sig.detail}</span>
                      </div>
                    ))}
                  </div>
                </div>
              ) : null}

              {stockDetail.boards.length > 0 ? (
                <div className="mk-tag-list">
                  {stockDetail.boards.slice(0, 14).map((b) => (
                    <span key={b.board_id} className="mk-pill">
                      {b.name ?? b.board_id}
                    </span>
                  ))}
                </div>
              ) : null}

              {stockDetail.recent_a_kill_events.length > 0 ? (
                <div className="mk-drawer-sec">
                  <h4>近期 A 杀记录</h4>
                  <table className="mk-table">
                    <thead>
                      <tr>
                        <th>日期</th>
                        <th>收盘</th>
                        <th>当日</th>
                        <th>5日A杀</th>
                        <th>跌停(一字)</th>
                      </tr>
                    </thead>
                    <tbody>
                      {stockDetail.recent_a_kill_events.map((ev) => (
                        <tr key={ev.trade_date}>
                          <td className="mk-mono">{fmtDate(ev.trade_date)}</td>
                          <td className="mk-mono">{ev.close.toFixed(2)}</td>
                          <td className={`mk-mono ${pctClass(ev.ret_1d)}`}>{fmtPct(ev.ret_1d)}</td>
                          <td className="mk-mono mk-down"><strong>{fmtPct(ev.dd_from_5d_high)}</strong></td>
                          <td className="mk-mono">{ev.limit_down_cnt_5d} ({ev.one_word_ld_cnt_5d})</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : null}

              <div className="mk-drawer-sec">
                <h4>近 15 个交易日行情与因子</h4>
                <table className="mk-table">
                  <thead>
                    <tr>
                      <th>日期</th>
                      <th>收盘</th>
                      <th>涨幅</th>
                      <th>成交额</th>
                      <th>换手</th>
                      <th>20日回撤</th>
                    </tr>
                  </thead>
                  <tbody>
                    {[...stockDetail.bars].reverse().slice(0, 15).map((b) => (
                      <tr key={b.trade_date}>
                        <td className="mk-mono">{fmtDate(b.trade_date)}</td>
                        <td className="mk-mono">{b.close.toFixed(2)}</td>
                        <td className={`mk-mono ${pctClass(b.ret_1d)}`}>{fmtPct(b.ret_1d)}</td>
                        <td className="mk-mono">{fmtYi(b.amount)}</td>
                        <td className="mk-mono">{b.turnover_rate != null ? `${b.turnover_rate.toFixed(1)}%` : "—"}</td>
                        <td className="mk-mono mk-down">{fmtPct(b.drawdown_from_20d_high)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}
        </aside>
      ) : null}

      {syncOpen ? (
        <div className="mk-modal-backdrop" role="dialog" aria-label="数据库增量更新控制台">
          <div className="mk-modal">
            <div className="mk-drawer__head">
              <div>
                <h3>本地全市场数据库增量更新（L0 → L1 → L2 → L3）</h3>
                <span>调用 scripts/sync_tdx_market.sh，无锁平滑刷新 data/market.duckdb</span>
              </div>
              <button type="button" className="mk-icon-btn" onClick={() => setSyncOpen(false)} aria-label="关闭更新窗口">
                <X size={18} />
              </button>
            </div>
            <div className="mk-modal__body">
              <div className="mk-sync-bar">
                <div>
                  <strong>{syncStatus?.current_step ?? "就绪（点击下方按钮开始增量更新）"}</strong>
                  <div className="mk-muted">
                    {syncStatus?.started_at ? `开始 ${syncStatus.started_at}` : "尚未触发"}
                    {syncStatus?.elapsed_secs != null ? ` · 耗时 ${syncStatus.elapsed_secs}s` : ""}
                    {syncStatus?.exit_code != null ? ` · exit=${syncStatus.exit_code}` : ""}
                  </div>
                </div>
                <button
                  type="button"
                  className="mk-btn mk-btn--primary"
                  onClick={() => void handleStartSync()}
                  disabled={Boolean(syncStatus?.running)}
                >
                  <Play size={14} />
                  <span>{syncStatus?.running ? "同步执行中..." : "立即执行增量更新"}</span>
                </button>
              </div>
              <div className="mk-bar-track">
                <div
                  className="mk-bar-fill"
                  style={{
                    width: `${Math.min(100, ((syncStatus?.step_num ?? 0) / (syncStatus?.step_total ?? 7)) * 100)}%`
                  }}
                />
              </div>
              <pre className="mk-sync-log">
                {(syncStatus?.logs && syncStatus.logs.length > 0)
                  ? syncStatus.logs.join("\n")
                  : "提示：点击「立即执行增量更新」将依次执行：\n1/7 通达信离线归档增量下载\n2/7 Rust 8核并行解析 .day 与除权股本\n3/7 写入 DuckDB L0 原始行情\n4/7 同步 L1 名称/板块/成分快照/涨停池\n5/7 增量更新 L2 量化因子\n6/7 增量更新 L3 情绪周期/板块轮动/亏钱效应与A杀\n7/7 全库完整性只读审计\n完成后页面将自动刷新数据。"}
              </pre>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
