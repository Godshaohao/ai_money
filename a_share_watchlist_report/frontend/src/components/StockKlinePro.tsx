import { useEffect, useMemo, useRef, useState } from "react";
import {
  CandlestickSeries,
  ColorType,
  HistogramSeries,
  LineSeries,
  createChart,
  createSeriesMarkers,
  type SeriesMarker,
  type Time
} from "lightweight-charts";
import type { CyqSummary, DailySignalEvent, EnrichedDailyBar } from "../marketApi";

type SubInd = "volume" | "macd" | "kdj" | "rsi";

function toIsoDate(d: number): string {
  const s = String(d);
  return `${s.slice(0, 4)}-${s.slice(4, 6)}-${s.slice(6, 8)}`;
}

function fmtYi(amount: number): string {
  return `${(amount / 1e8).toFixed(2)}亿`;
}

function CyqFlamePanel({ cyq, lastClose }: { cyq: CyqSummary; lastClose: number }) {
  const bins = cyq.bins;
  if (bins.length === 0) return null;
  const maxW = Math.max(0.1, ...bins.map((b) => b.weight_pct));
  const minP = bins[0].price;
  const maxP = bins[bins.length - 1].price;
  const span = Math.max(0.01, maxP - minP);
  const h = 280;
  const w = 132;
  const padT = 10;
  const padB = 10;
  const yAt = (p: number) => padT + ((maxP - p) / span) * (h - padT - padB);

  return (
    <div className="mk-cyq-side" title={`CYQ 日线筹码分布（近 ${cyq.lookback_bars} 交易日换手衰减）`}>
      <div className="mk-cyq-side__title">CYQ 筹码峰</div>
      <svg viewBox={`0 0 ${w} ${h}`} className="mk-cyq-svg" role="img" aria-label="日线CYQ筹码分布图">
        {bins.map((b, i) => {
          const bw = (b.weight_pct / maxW) * (w - 38);
          const y = yAt(b.price);
          const isPoc = Math.abs(b.price - cyq.poc_price) < 0.02;
          const fill = isPoc
            ? "#f0b949"
            : b.is_profit
              ? "rgba(229, 109, 103, 0.72)"
              : "rgba(96, 152, 186, 0.58)";
          return (
            <rect key={i} x={2} y={y - 2} width={Math.max(1.5, bw)} height={4} rx={1} fill={fill}>
              <title>{`价位 ${b.price.toFixed(2)} | 筹码占比 ${b.weight_pct.toFixed(2)}% (${b.is_profit ? "获利" : "套牢"})`}</title>
            </rect>
          );
        })}
        {/* Avg cost dashed line */}
        <line x1={0} x2={w} y1={yAt(cyq.avg_cost)} y2={yAt(cyq.avg_cost)} stroke="#f0b949" strokeDasharray="3 2" strokeWidth="1" />
        <text x={w - 2} y={Math.max(12, yAt(cyq.avg_cost) - 3)} textAnchor="end" fontSize="9" fill="#f0b949" className="mk-mono">
          均{cyq.avg_cost.toFixed(2)}
        </text>
        {/* Current close line */}
        <line x1={0} x2={w} y1={yAt(lastClose)} y2={yAt(lastClose)} stroke="#eef7f5" strokeWidth="1" />
        <text x={w - 2} y={Math.min(h - 4, yAt(lastClose) + 10)} textAnchor="end" fontSize="9" fill="#eef7f5" className="mk-mono">
          现{lastClose.toFixed(2)}
        </text>
      </svg>
      <div className="mk-cyq-side__foot mk-mono">
        <span className="mk-up">获利 {cyq.winner_ratio_pct.toFixed(1)}%</span>
        <span className="mk-muted">集90 {cyq.conc_90_pct.toFixed(1)}%</span>
      </div>
    </div>
  );
}

export function StockKlinePro({
  bars,
  cyq,
  majorSignals,
  days,
  onChangeDays
}: {
  bars: EnrichedDailyBar[];
  cyq?: CyqSummary | null;
  majorSignals?: DailySignalEvent[];
  days: number;
  onChangeDays?: (nextDays: number) => void;
}) {
  const mainRef = useRef<HTMLDivElement | null>(null);
  const subRef = useRef<HTMLDivElement | null>(null);

  const [showMa, setShowMa] = useState(true);
  const [showBoll, setShowBoll] = useState(false);
  const [showMarkers, setShowMarkers] = useState(true);
  const [showCyq, setShowCyq] = useState(true);
  const [subInd, setSubInd] = useState<SubInd>("volume");
  const [hoverBar, setHoverBar] = useState<EnrichedDailyBar | null>(null);

  const barByIso = useMemo(() => {
    const m = new Map<string, EnrichedDailyBar>();
    for (const b of bars) m.set(toIsoDate(b.trade_date), b);
    return m;
  }, [bars]);

  const activeBar = hoverBar ?? bars[bars.length - 1] ?? null;

  useEffect(() => {
    const mainEl = mainRef.current;
    const subEl = subRef.current;
    if (!mainEl || !subEl || bars.length === 0) return;

    const commonOpts = {
      layout: {
        background: { type: ColorType.Solid, color: "#0f1615" },
        textColor: "#9eb3aa",
        fontSize: 11
      },
      grid: {
        vertLines: { color: "#1a2623" },
        horzLines: { color: "#1a2623" }
      },
      rightPriceScale: { borderColor: "#24342f" },
      timeScale: { borderColor: "#24342f", timeVisible: false }
    };

    const mainChart = createChart(mainEl, {
      ...commonOpts,
      width: mainEl.clientWidth || 500,
      height: 280
    });

    const subChart = createChart(subEl, {
      ...commonOpts,
      width: subEl.clientWidth || 500,
      height: 130
    });

    const candle = mainChart.addSeries(CandlestickSeries, {
      upColor: "#e56d67",
      downColor: "#54bf88",
      borderUpColor: "#e56d67",
      borderDownColor: "#54bf88",
      wickUpColor: "#e56d67",
      wickDownColor: "#54bf88"
    });
    candle.setData(
      bars.map((b) => ({
        time: toIsoDate(b.trade_date) as Time,
        open: b.open,
        high: b.high,
        low: b.low,
        close: b.close
      }))
    );

    if (showMa) {
      const maDefs: Array<{ key: keyof EnrichedDailyBar; color: string }> = [
        { key: "ma5", color: "#eef7f5" },
        { key: "ma10", color: "#f0b949" },
        { key: "ma20", color: "#d577e0" },
        { key: "ma60", color: "#43bfc1" }
      ];
      for (const def of maDefs) {
        const pts = bars
          .filter((b) => b[def.key] != null)
          .map((b) => ({ time: toIsoDate(b.trade_date) as Time, value: b[def.key] as number }));
        if (pts.length > 0) {
          const s = mainChart.addSeries(LineSeries, {
            color: def.color,
            lineWidth: 1,
            priceLineVisible: false,
            lastValueVisible: false
          });
          s.setData(pts);
        }
      }
    }

    if (showBoll) {
      const bollDefs: Array<{ key: keyof EnrichedDailyBar; color: string }> = [
        { key: "boll_upper", color: "rgba(229, 109, 103, 0.75)" },
        { key: "boll_mid", color: "rgba(240, 185, 73, 0.75)" },
        { key: "boll_lower", color: "rgba(84, 191, 136, 0.75)" }
      ];
      for (const def of bollDefs) {
        const pts = bars
          .filter((b) => b[def.key] != null)
          .map((b) => ({ time: toIsoDate(b.trade_date) as Time, value: b[def.key] as number }));
        if (pts.length > 0) {
          const s = mainChart.addSeries(LineSeries, {
            color: def.color,
            lineWidth: 1,
            lineStyle: 2,
            priceLineVisible: false,
            lastValueVisible: false
          });
          s.setData(pts);
        }
      }
    }

    if (showMarkers) {
      const markers: SeriesMarker<Time>[] = [];
      for (const b of bars) {
        const t = toIsoDate(b.trade_date) as Time;
        if (b.is_one_word_ld) {
          markers.push({ time: t, position: "aboveBar", color: "#54bf88", shape: "arrowDown", text: "核" });
        } else if (b.is_limit_down) {
          markers.push({ time: t, position: "aboveBar", color: "#54bf88", shape: "arrowDown", text: "跌" });
        } else if (b.is_limit_up) {
          markers.push({
            time: t,
            position: "belowBar",
            color: "#e56d67",
            shape: "arrowUp",
            text: b.streak_limit_up >= 2 ? `${b.streak_limit_up}板` : "涨"
          });
        } else if ((b.turnover_rate ?? 0) >= 30) {
          markers.push({ time: t, position: "aboveBar", color: "#f0b949", shape: "circle", text: "巨" });
        } else if (b.breakout_20d && (b.vol_ratio_5d ?? 0) >= 1.5) {
          markers.push({ time: t, position: "belowBar", color: "#43bfc1", shape: "arrowUp", text: "突" });
        }
      }
      if (majorSignals && majorSignals.length > 0) {
        const validDates = new Set(bars.map((b) => b.trade_date));
        for (const sig of majorSignals) {
          if (!validDates.has(sig.trade_date)) continue;
          const t = toIsoDate(sig.trade_date) as Time;
          const isGood = sig.severity === "good";
          const color =
            sig.severity === "critical"
              ? "#c084fc"
              : sig.severity === "warn"
                ? "#f59e0b"
                : "#38bdf8";
          markers.push({
            time: t,
            position: isGood ? "belowBar" : "aboveBar",
            color,
            shape: isGood ? "arrowUp" : "arrowDown",
            text: sig.short_tag
          });
        }
      }
      if (markers.length > 0) {
        markers.sort((a, b) => String(a.time).localeCompare(String(b.time)));
        createSeriesMarkers(candle, markers);
      }
    }

    // Populate Lower Sub-Pane
    if (subInd === "volume") {
      const vHist = subChart.addSeries(HistogramSeries, {
        priceFormat: { type: "volume" },
        priceLineVisible: false
      });
      vHist.setData(
        bars.map((b) => ({
          time: toIsoDate(b.trade_date) as Time,
          value: b.volume / 100,
          color: b.close >= b.open ? "rgba(229, 109, 103, 0.78)" : "rgba(84, 191, 136, 0.78)"
        }))
      );
      const vma5 = subChart.addSeries(LineSeries, { color: "#f0b949", lineWidth: 1, priceLineVisible: false, lastValueVisible: false });
      vma5.setData(
        bars.filter((b) => b.vol_ma5 != null).map((b) => ({ time: toIsoDate(b.trade_date) as Time, value: (b.vol_ma5 as number) / 100 }))
      );
      const vma20 = subChart.addSeries(LineSeries, { color: "#43bfc1", lineWidth: 1, priceLineVisible: false, lastValueVisible: false });
      vma20.setData(
        bars.filter((b) => b.vol_ma20 != null).map((b) => ({ time: toIsoDate(b.trade_date) as Time, value: (b.vol_ma20 as number) / 100 }))
      );
    } else if (subInd === "macd") {
      const hist = subChart.addSeries(HistogramSeries, { priceLineVisible: false });
      hist.setData(
        bars
          .filter((b) => b.macd_hist != null)
          .map((b) => ({
            time: toIsoDate(b.trade_date) as Time,
            value: b.macd_hist as number,
            color: (b.macd_hist as number) >= 0 ? "rgba(229, 109, 103, 0.8)" : "rgba(84, 191, 136, 0.8)"
          }))
      );
      const dif = subChart.addSeries(LineSeries, { color: "#eef7f5", lineWidth: 1, priceLineVisible: false });
      dif.setData(bars.filter((b) => b.macd_dif != null).map((b) => ({ time: toIsoDate(b.trade_date) as Time, value: b.macd_dif as number })));
      const dea = subChart.addSeries(LineSeries, { color: "#f0b949", lineWidth: 1, priceLineVisible: false });
      dea.setData(bars.filter((b) => b.macd_dea != null).map((b) => ({ time: toIsoDate(b.trade_date) as Time, value: b.macd_dea as number })));
    } else if (subInd === "kdj") {
      const ks = subChart.addSeries(LineSeries, { color: "#eef7f5", lineWidth: 1, priceLineVisible: false });
      ks.setData(bars.filter((b) => b.kdj_k != null).map((b) => ({ time: toIsoDate(b.trade_date) as Time, value: b.kdj_k as number })));
      const ds = subChart.addSeries(LineSeries, { color: "#f0b949", lineWidth: 1, priceLineVisible: false });
      ds.setData(bars.filter((b) => b.kdj_d != null).map((b) => ({ time: toIsoDate(b.trade_date) as Time, value: b.kdj_d as number })));
      const js = subChart.addSeries(LineSeries, { color: "#d577e0", lineWidth: 1, priceLineVisible: false });
      js.setData(bars.filter((b) => b.kdj_j != null).map((b) => ({ time: toIsoDate(b.trade_date) as Time, value: b.kdj_j as number })));
    } else {
      const r6 = subChart.addSeries(LineSeries, { color: "#eef7f5", lineWidth: 1, priceLineVisible: false });
      r6.setData(bars.filter((b) => b.rsi_6 != null).map((b) => ({ time: toIsoDate(b.trade_date) as Time, value: b.rsi_6 as number })));
      const r12 = subChart.addSeries(LineSeries, { color: "#f0b949", lineWidth: 1, priceLineVisible: false });
      r12.setData(bars.filter((b) => b.rsi_12 != null).map((b) => ({ time: toIsoDate(b.trade_date) as Time, value: b.rsi_12 as number })));
      const r24 = subChart.addSeries(LineSeries, { color: "#43bfc1", lineWidth: 1, priceLineVisible: false });
      r24.setData(bars.filter((b) => b.rsi_24 != null).map((b) => ({ time: toIsoDate(b.trade_date) as Time, value: b.rsi_24 as number })));
    }

    mainChart.timeScale().fitContent();
    subChart.timeScale().fitContent();

    // Two-way zoom/scroll sync
    let syncing = false;
    mainChart.timeScale().subscribeVisibleLogicalRangeChange((range) => {
      if (syncing || !range) return;
      syncing = true;
      subChart.timeScale().setVisibleLogicalRange(range);
      syncing = false;
    });
    subChart.timeScale().subscribeVisibleLogicalRangeChange((range) => {
      if (syncing || !range) return;
      syncing = true;
      mainChart.timeScale().setVisibleLogicalRange(range);
      syncing = false;
    });

    mainChart.subscribeCrosshairMove((param) => {
      if (!param.time) {
        setHoverBar(null);
        return;
      }
      const key = String(param.time);
      setHoverBar(barByIso.get(key) ?? null);
    });

    const onResize = () => {
      if (mainRef.current) mainChart.applyOptions({ width: mainRef.current.clientWidth || 480 });
      if (subRef.current) subChart.applyOptions({ width: subRef.current.clientWidth || 480 });
    };
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      mainChart.remove();
      subChart.remove();
    };
  }, [bars, showMa, showBoll, showMarkers, subInd, barByIso, majorSignals]);

  return (
    <div className="mk-kline-pro">
      {/* Daily Controls Toolbar */}
      <div className="mk-intraday__toolbar">
        <div className="mk-mini-toggles">
          {[60, 120, 240].map((d) => (
            <button
              key={d}
              type="button"
              className={days === d ? "mk-chip mk-chip--on" : "mk-chip"}
              onClick={() => onChangeDays?.(d)}
            >
              {d}日
            </button>
          ))}
          <span className="mk-sep" />
          <button type="button" className={showMa ? "mk-chip mk-chip--on" : "mk-chip"} onClick={() => setShowMa((v) => !v)}>
            MA5/10/20/60
          </button>
          <button type="button" className={showBoll ? "mk-chip mk-chip--on" : "mk-chip"} onClick={() => setShowBoll((v) => !v)}>
            BOLL
          </button>
          <button type="button" className={showMarkers ? "mk-chip mk-chip--on" : "mk-chip"} onClick={() => setShowMarkers((v) => !v)}>
            涨跌停/巨量标
          </button>
          <button type="button" className={showCyq ? "mk-chip mk-chip--on" : "mk-chip"} onClick={() => setShowCyq((v) => !v)}>
            CYQ筹码峰
          </button>
        </div>
        <div className="mk-mini-toggles">
          {(
            [
              ["volume", "成交量"],
              ["macd", "MACD"],
              ["kdj", "KDJ"],
              ["rsi", "RSI"]
            ] as Array<[SubInd, string]>
          ).map(([k, lbl]) => (
            <button key={k} type="button" className={subInd === k ? "mk-chip mk-chip--on" : "mk-chip"} onClick={() => setSubInd(k)}>
              {lbl}
            </button>
          ))}
        </div>
      </div>

      {/* Live Crosshair OHLCV + MA + Indicator Readout */}
      {activeBar ? (
        <div className="mk-kline-hud mk-mono">
          <span><strong>{toIsoDate(activeBar.trade_date)}</strong></span>
          <span>开 {activeBar.open.toFixed(2)}</span>
          <span className="mk-up">高 {activeBar.high.toFixed(2)}</span>
          <span className="mk-down">低 {activeBar.low.toFixed(2)}</span>
          <span className={(activeBar.ret_1d ?? 0) >= 0 ? "mk-up" : "mk-down"}>
            收 <strong>{activeBar.close.toFixed(2)}</strong> ({activeBar.ret_1d != null ? `${activeBar.ret_1d >= 0 ? "+" : ""}${(activeBar.ret_1d * 100).toFixed(2)}%` : "—"})
          </span>
          <span className="mk-muted">额 {fmtYi(activeBar.amount)} · 换 {activeBar.turnover_rate != null ? `${activeBar.turnover_rate.toFixed(1)}%` : "—"}</span>
          {showMa ? (
            <span className="mk-muted">
              MA5:{activeBar.ma5?.toFixed(2) ?? "—"} MA10:{activeBar.ma10?.toFixed(2) ?? "—"} MA20:{activeBar.ma20?.toFixed(2) ?? "—"} MA60:{activeBar.ma60?.toFixed(2) ?? "—"}
            </span>
          ) : null}
          {subInd === "macd" && activeBar.macd_dif != null ? (
            <span className="mk-gold">DIF:{activeBar.macd_dif.toFixed(3)} DEA:{activeBar.macd_dea?.toFixed(3)} 柱:{activeBar.macd_hist?.toFixed(3)}</span>
          ) : null}
          {subInd === "kdj" && activeBar.kdj_k != null ? (
            <span className="mk-gold">K:{activeBar.kdj_k.toFixed(1)} D:{activeBar.kdj_d?.toFixed(1)} J:{activeBar.kdj_j?.toFixed(1)}</span>
          ) : null}
          {subInd === "rsi" && activeBar.rsi_6 != null ? (
            <span className="mk-gold">RSI6:{activeBar.rsi_6.toFixed(1)} RSI12:{activeBar.rsi_12?.toFixed(1)} RSI24:{activeBar.rsi_24?.toFixed(1)}</span>
          ) : null}
        </div>
      ) : null}

      {/* Main Chart + Right CYQ Fire-Chart */}
      <div className={showCyq && cyq ? "mk-kline-stage mk-kline-stage--with-cyq" : "mk-kline-stage"}>
        <div className="mk-kline-charts">
          <div ref={mainRef} className="mk-kline-box" />
          <div ref={subRef} className="mk-kline-sub" />
        </div>
        {showCyq && cyq && bars.length > 0 ? <CyqFlamePanel cyq={cyq} lastClose={bars[bars.length - 1].close} /> : null}
      </div>

      {/* Daily CYQ & Technical Diagnosis Panel */}
      {cyq ? (
        <div className="mk-micro-panel">
          <div className="mk-micro-grid mk-micro-grid--4col">
            <div className="mk-micro-cell">
              <span>日线获利盘比例</span>
              <strong className={`mk-mono ${cyq.winner_ratio_pct <= 15 ? "mk-down" : cyq.winner_ratio_pct >= 75 ? "mk-up" : ""}`}>
                {cyq.winner_ratio_pct.toFixed(1)}%
              </strong>
              <small>近 {cyq.lookback_bars} 日换手衰减 CYQ</small>
            </div>
            <div className="mk-micro-cell">
              <span>市场平均持仓成本</span>
              <strong className="mk-mono mk-gold">{cyq.avg_cost.toFixed(2)}</strong>
              <small>现价偏离 {cyq.price_vs_avg_cost_pct >= 0 ? "+" : ""}{cyq.price_vs_avg_cost_pct.toFixed(1)}%</small>
            </div>
            <div className="mk-micro-cell">
              <span>主筹码峰 / 上方压力峰</span>
              <strong className="mk-mono">
                {cyq.poc_price.toFixed(2)} / {cyq.upper_resistance_peak != null ? cyq.upper_resistance_peak.toFixed(2) : "无明显"}
              </strong>
              <small>70%区 {cyq.cost_70_low.toFixed(2)}~{cyq.cost_70_high.toFixed(2)}</small>
            </div>
            <div className="mk-micro-cell">
              <span>90% / 70% 筹码集中度</span>
              <strong className="mk-mono">{cyq.conc_90_pct.toFixed(1)}% / {cyq.conc_70_pct.toFixed(1)}%</strong>
              <small>90%区 {cyq.cost_90_low.toFixed(2)}~{cyq.cost_90_high.toFixed(2)}</small>
            </div>
          </div>
          {cyq.diagnosis.length > 0 ? (
            <ul className="mk-diag-list">
              {cyq.diagnosis.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
