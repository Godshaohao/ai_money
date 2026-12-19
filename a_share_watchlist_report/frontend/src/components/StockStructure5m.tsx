import { useEffect, useMemo, useRef, useState } from "react";
import {
  CandlestickSeries,
  ColorType,
  HistogramSeries,
  LineSeries,
  createChart,
  createSeriesMarkers,
  type SeriesMarker,
  type Time,
  type UTCTimestamp
} from "lightweight-charts";
import type { Bar5m, Structure5mResponse } from "../marketApi";

type SubInd = "volume" | "macd" | "rsi";

export function StockStructure5m({
  data,
  period,
  count,
  onChangeConfig,
  onRefresh
}: {
  data: Structure5mResponse;
  period: "m5" | "m15" | "m30" | "m60";
  count: number;
  onChangeConfig: (nextPeriod: "m5" | "m15" | "m30" | "m60", nextCount: number) => void;
  onRefresh?: () => void;
}) {
  const mainRef = useRef<HTMLDivElement | null>(null);
  const subRef = useRef<HTMLDivElement | null>(null);

  const [showEma, setShowEma] = useState(true);
  const [showHub, setShowHub] = useState(true);
  const [showEvents, setShowEvents] = useState(true);
  const [showSwings, setShowSwings] = useState(false);
  const [showFvgPoc, setShowFvgPoc] = useState(true);
  const [subInd, setSubInd] = useState<SubInd>("macd");
  const [hoverBar, setHoverBar] = useState<Bar5m | null>(null);

  const bars = data.bars;
  const barByTs = useMemo(() => {
    const m = new Map<number, Bar5m>();
    for (const b of bars) m.set(b.time_ts, b);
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
        vertLines: { color: "#192623" },
        horzLines: { color: "#192623" }
      },
      rightPriceScale: {
        borderColor: "#243530",
        scaleMargins: { top: 0.1, bottom: 0.1 }
      },
      timeScale: {
        borderColor: "#243530",
        timeVisible: true,
        secondsVisible: false,
        rightOffset: 4
      },
      crosshair: { mode: 0 }
    };

    const mainChart = createChart(mainEl, {
      ...commonOpts,
      width: mainEl.clientWidth || 640,
      height: 280
    });

    const subChart = createChart(subEl, {
      ...commonOpts,
      width: subEl.clientWidth || 640,
      height: 112,
      rightPriceScale: { borderColor: "#243530", scaleMargins: { top: 0.12, bottom: 0.08 } }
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
        time: b.time_ts as UTCTimestamp,
        open: b.open,
        high: b.high,
        low: b.low,
        close: b.close
      }))
    );

    if (showEma) {
      const ema20Pts = bars
        .filter((b) => b.ema20 != null)
        .map((b) => ({ time: b.time_ts as UTCTimestamp, value: b.ema20 as number }));
      if (ema20Pts.length > 0) {
        const s20 = mainChart.addSeries(LineSeries, {
          color: "#f0b949",
          lineWidth: 1,
          priceLineVisible: false,
          lastValueVisible: false
        });
        s20.setData(ema20Pts);
      }
      const ema60Pts = bars
        .filter((b) => b.ema60 != null)
        .map((b) => ({ time: b.time_ts as UTCTimestamp, value: b.ema60 as number }));
      if (ema60Pts.length > 0) {
        const s60 = mainChart.addSeries(LineSeries, {
          color: "#43bfc1",
          lineWidth: 1,
          priceLineVisible: false,
          lastValueVisible: false
        });
        s60.setData(ema60Pts);
      }
    }

    // Active Chan Hub [ZD, ZG] reference lines
    if (showHub && data.summary.active_hub) {
      const hub = data.summary.active_hub;
      candle.createPriceLine({
        price: hub.zg,
        color: "rgba(248, 113, 113, 0.85)",
        lineWidth: 1,
        lineStyle: 2,
        axisLabelVisible: true,
        title: `中枢ZG ${hub.zg.toFixed(2)}`
      });
      candle.createPriceLine({
        price: hub.zd,
        color: "rgba(56, 189, 248, 0.85)",
        lineWidth: 1,
        lineStyle: 2,
        axisLabelVisible: true,
        title: `中枢ZD ${hub.zd.toFixed(2)}`
      });
    }

    // Multi-Day 5m Volume Profile POC + Nearest Unmitigated FVG lines
    if (showFvgPoc) {
      if (data.summary.poc_price > 0) {
        candle.createPriceLine({
          price: data.summary.poc_price,
          color: "rgba(250, 204, 21, 0.72)",
          lineWidth: 1,
          lineStyle: 3,
          axisLabelVisible: true,
          title: `5m筹码峰POC ${data.summary.poc_price.toFixed(2)}`
        });
      }
      const lastBullFvg = [...data.fvgs].reverse().find((f) => f.direction === "BULL" && !f.mitigated);
      if (lastBullFvg) {
        candle.createPriceLine({
          price: (lastBullFvg.low + lastBullFvg.high) * 0.5,
          color: "rgba(84, 191, 136, 0.65)",
          lineWidth: 1,
          lineStyle: 1,
          axisLabelVisible: true,
          title: `买FVG ${lastBullFvg.low.toFixed(2)}~${lastBullFvg.high.toFixed(2)}`
        });
      }
      const lastBearFvg = [...data.fvgs].reverse().find((f) => f.direction === "BEAR" && !f.mitigated);
      if (lastBearFvg) {
        candle.createPriceLine({
          price: (lastBearFvg.low + lastBearFvg.high) * 0.5,
          color: "rgba(192, 132, 252, 0.65)",
          lineWidth: 1,
          lineStyle: 1,
          axisLabelVisible: true,
          title: `卖FVG ${lastBearFvg.low.toFixed(2)}~${lastBearFvg.high.toFixed(2)}`
        });
      }
    }

    // Strict Causal Markers (BOS / CHoCH / 3-Buy / 3-Sell / Sweep / 5m Divergence / optional Swings)
    const markers: SeriesMarker<Time>[] = [];
    if (showSwings) {
      for (const sw of data.swings) {
        markers.push({
          time: sw.time_ts as UTCTimestamp,
          position: sw.kind === "HIGH" ? "aboveBar" : "belowBar",
          color: sw.label === "HH" || sw.label === "HL" ? "#93c5fd" : "#94a3b8",
          shape: "circle",
          text: sw.label
        });
      }
    }
    if (showEvents) {
      for (const ev of data.events) {
        const isBull = ev.tone === "good";
        const color =
          ev.code.startsWith("CHOCH_")
            ? "#c084fc"
            : ev.code.startsWith("DIV_")
              ? "#f59e0b"
              : isBull
                ? "#fb7185"
                : ev.tone === "bad"
                  ? "#54bf88"
                  : "#f0b949";
        markers.push({
          time: ev.time_ts as UTCTimestamp,
          position: isBull ? "belowBar" : "aboveBar",
          color,
          shape: isBull ? "arrowUp" : "arrowDown",
          text: ev.short_tag
        });
      }
    }
    if (markers.length > 0) {
      markers.sort((a, b) => Number(a.time) - Number(b.time));
      createSeriesMarkers(candle, markers);
    }

    // Lower Sub-Pane
    if (subInd === "volume") {
      const vh = subChart.addSeries(HistogramSeries, {
        priceFormat: { type: "volume" },
        priceLineVisible: false
      });
      vh.setData(
        bars.map((b) => ({
          time: b.time_ts as UTCTimestamp,
          value: b.volume_lots,
          color: b.close >= b.open ? "rgba(229, 109, 103, 0.78)" : "rgba(84, 191, 136, 0.78)"
        }))
      );
      const vm20 = subChart.addSeries(LineSeries, {
        color: "#f0b949",
        lineWidth: 1,
        priceLineVisible: false,
        lastValueVisible: false
      });
      vm20.setData(
        bars
          .filter((b) => b.vol_ma20 != null)
          .map((b) => ({ time: b.time_ts as UTCTimestamp, value: b.vol_ma20 as number }))
      );
    } else if (subInd === "macd") {
      const mh = subChart.addSeries(HistogramSeries, { priceLineVisible: false });
      mh.setData(
        bars
          .filter((b) => b.macd_hist != null)
          .map((b) => ({
            time: b.time_ts as UTCTimestamp,
            value: b.macd_hist as number,
            color: (b.macd_hist as number) >= 0 ? "rgba(229, 109, 103, 0.78)" : "rgba(84, 191, 136, 0.78)"
          }))
      );
      const dif = subChart.addSeries(LineSeries, { color: "#eef7f5", lineWidth: 1, priceLineVisible: false, lastValueVisible: false });
      dif.setData(bars.filter((b) => b.macd_dif != null).map((b) => ({ time: b.time_ts as UTCTimestamp, value: b.macd_dif as number })));
      const dea = subChart.addSeries(LineSeries, { color: "#f0b949", lineWidth: 1, priceLineVisible: false, lastValueVisible: false });
      dea.setData(bars.filter((b) => b.macd_dea != null).map((b) => ({ time: b.time_ts as UTCTimestamp, value: b.macd_dea as number })));
    } else {
      const r12 = subChart.addSeries(LineSeries, { color: "#f0b949", lineWidth: 1, priceLineVisible: false });
      r12.setData(bars.filter((b) => b.rsi_12 != null).map((b) => ({ time: b.time_ts as UTCTimestamp, value: b.rsi_12 as number })));
      r12.createPriceLine({ price: 70, color: "rgba(229,109,103,0.45)", lineStyle: 2, lineWidth: 1, axisLabelVisible: false, title: "" });
      r12.createPriceLine({ price: 30, color: "rgba(84,191,136,0.45)", lineStyle: 2, lineWidth: 1, axisLabelVisible: false, title: "" });
    }

    // Sync time scales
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
      if (param.time != null) {
        const hit = barByTs.get(Number(param.time)) ?? null;
        setHoverBar(hit);
      } else {
        setHoverBar(null);
      }
    });

    // Show recent ~140 bars by default so 5m structure is crystal clear and zoomable
    const total = bars.length;
    if (total > 140) {
      mainChart.timeScale().setVisibleLogicalRange({ from: total - 140, to: total + 4 });
    } else {
      mainChart.timeScale().fitContent();
    }

    const ro = new ResizeObserver(() => {
      if (mainRef.current && subRef.current) {
        const w = mainRef.current.clientWidth;
        if (w > 100) {
          mainChart.applyOptions({ width: w });
          subChart.applyOptions({ width: w });
        }
      }
    });
    ro.observe(mainEl);

    return () => {
      ro.disconnect();
      mainChart.remove();
      subChart.remove();
    };
  }, [bars, data.swings, data.events, data.fvgs, data.summary, showEma, showHub, showEvents, showSwings, showFvgPoc, subInd, barByTs]);

  const sum = data.summary;

  return (
    <div className="mk-kline-pro">
      {/* Top Controls */}
      <div className="mk-kline-pro__bar">
        <div className="mk-mini-toggles">
          {(
            [
              ["m5", 320, "5m·6日"],
              ["m5", 640, "5m·13日"],
              ["m15", 320, "15m·20日"],
              ["m30", 240, "30m"],
              ["m60", 240, "60m"]
            ] as const
          ).map(([p, c, lbl]) => (
            <button
              key={`${p}-${c}`}
              type="button"
              className={period === p && count === c ? "mk-chip mk-chip--on" : "mk-chip"}
              onClick={() => onChangeConfig(p, c)}
            >
              {lbl}
            </button>
          ))}
        </div>

        <div className="mk-mini-toggles">
          <button type="button" className={showEma ? "mk-chip mk-chip--on" : "mk-chip"} onClick={() => setShowEma((v) => !v)}>
            EMA20/60
          </button>
          <button type="button" className={showHub ? "mk-chip mk-chip--on" : "mk-chip"} onClick={() => setShowHub((v) => !v)}>
            中枢[ZD,ZG]
          </button>
          <button type="button" className={showEvents ? "mk-chip mk-chip--on" : "mk-chip"} onClick={() => setShowEvents((v) => !v)}>
            BOS/CHoCH
          </button>
          <button type="button" className={showSwings ? "mk-chip mk-chip--on" : "mk-chip"} onClick={() => setShowSwings((v) => !v)}>
            HH/HL
          </button>
          <button type="button" className={showFvgPoc ? "mk-chip mk-chip--on" : "mk-chip"} onClick={() => setShowFvgPoc((v) => !v)}>
            FVG/POC
          </button>
          {onRefresh ? (
            <button type="button" className="mk-chip" onClick={onRefresh}>
              刷新
            </button>
          ) : null}
        </div>
      </div>

      {/* Hover Telemetry HUD */}
      {activeBar ? (
        <div className="mk-kline-hud mk-mono">
          <span>{activeBar.time_label}</span>
          <span>开 {activeBar.open.toFixed(2)}</span>
          <span className="mk-up">高 {activeBar.high.toFixed(2)}</span>
          <span className="mk-down">低 {activeBar.low.toFixed(2)}</span>
          <strong className={activeBar.close >= activeBar.open ? "mk-up" : "mk-down"}>
            收 {activeBar.close.toFixed(2)}
          </strong>
          <span className="mk-gold">EMA20 {activeBar.ema20?.toFixed(2) ?? "—"}</span>
          <span style={{ color: "#43bfc1" }}>EMA60 {activeBar.ema60?.toFixed(2) ?? "—"}</span>
          <span className="mk-muted">量 {Math.round(activeBar.volume_lots).toLocaleString()}手</span>
        </div>
      ) : null}

      {/* Dual-Pane Charts */}
      <div className="mk-kline-pro__charts">
        <div ref={mainRef} className="mk-kline-main" />
        <div className="mk-sub-bar">
          <div className="mk-mini-toggles">
            {(
              [
                ["macd", "MACD(12,26,9)"],
                ["volume", "成交量"],
                ["rsi", "RSI(12)"]
              ] as const
            ).map(([k, lbl]) => (
              <button
                key={k}
                type="button"
                className={subInd === k ? "mk-chip mk-chip--on" : "mk-chip"}
                onClick={() => setSubInd(k)}
              >
                {lbl}
              </button>
            ))}
          </div>
          <span className="mk-mono mk-muted" style={{ fontSize: 11 }}>
            {data.period_label} · 共 {bars.length} 根 · 耗时 {data.elapsed_ms}ms
          </span>
        </div>
        <div ref={subRef} className="mk-kline-sub" />
      </div>

      {/* Structure Diagnostic Dashboard */}
      <div className="mk-strat-panel">
        <div className="mk-strat-head">
          <div className="mk-strat-head__title">
            <strong>{data.period_label}价格结构诊断（SMC + 缠论中枢）</strong>
            <span
              className={`mk-pill ${
                sum.trend_state === "UPTREND"
                  ? "mk-pill--good"
                  : sum.trend_state === "DOWNTREND"
                    ? "mk-pill--bad"
                    : "mk-pill--info"
              }`}
            >
              {sum.trend_label_cn}
            </span>
          </div>
          <div className="mk-strat-head__stats mk-mono">
            <span>区间涨跌 {sum.period_ret_pct >= 0 ? "+" : ""}{sum.period_ret_pct.toFixed(2)}%</span>
            <span>BOS {sum.bos_count} · CHoCH {sum.choch_count} · 扫损 {sum.sweep_count} · 背离 {sum.div_count}</span>
          </div>
        </div>

        <div className="mk-micro-grid mk-micro-grid--4col">
          <div className="mk-micro-cell">
            <span>最近活跃缠论中枢 [ZD, ZG]</span>
            <strong className="mk-mono mk-gold">
              {sum.active_hub ? `${sum.active_hub.zd.toFixed(2)} ~ ${sum.active_hub.zg.toFixed(2)}` : "暂未成形"}
            </strong>
            <small>{sum.active_hub ? `箱体振幅 ${sum.active_hub.width_pct.toFixed(1)}% · 中轴 ${sum.active_hub.mid.toFixed(2)}` : "需连续重叠波段"}</small>
          </div>
          <div className="mk-micro-cell">
            <span>多日 {data.period.toUpperCase()} 筹码峰 POC</span>
            <strong className="mk-mono">{sum.poc_price.toFixed(2)}</strong>
            <small>VA70 {sum.va70_low.toFixed(2)} ~ {sum.va70_high.toFixed(2)}</small>
          </div>
          <div className="mk-micro-cell">
            <span>区间套牢量占比</span>
            <strong className={`mk-mono ${sum.trapped_vol_ratio_pct >= 65 ? "mk-down" : "mk-up"}`}>
              {sum.trapped_vol_ratio_pct.toFixed(1)}%
            </strong>
            <small>成交重心高于现价比例</small>
          </div>
          <div className="mk-micro-cell">
            <span>未回补缺口 (FVG)</span>
            <strong className="mk-mono">
              <span className="mk-up">买 {sum.unmitigated_bull_fvg_count}</span> /{" "}
              <span className="mk-down">卖 {sum.unmitigated_bear_fvg_count}</span>
            </strong>
            <small>失衡真空支撑/阻力带</small>
          </div>
        </div>

        {sum.diagnosis.length > 0 ? (
          <ul className="mk-cyq-diag" style={{ margin: "2px 0" }}>
            {sum.diagnosis.map((line, i) => (
              <li key={i}>{line}</li>
            ))}
          </ul>
        ) : null}

        {data.events.length > 0 ? (
          <div className="mk-sig-timeline">
            {[...data.events].reverse().slice(0, 12).map((ev, idx) => (
              <div
                key={`${ev.code}-${ev.index}-${idx}`}
                className={`mk-dsig-row mk-dsig-row--${
                  ev.code.startsWith("CHOCH_") ? "critical" : ev.tone === "good" ? "good" : ev.tone === "bad" ? "critical" : "warn"
                }`}
              >
                <span className="mk-dsig-tag">{ev.short_tag}</span>
                <span className="mk-mono mk-muted">{ev.time_label.slice(5)}</span>
                <strong>{ev.title}</strong>
                <span className="mk-dsig-detail">{ev.detail}</span>
              </div>
            ))}
          </div>
        ) : (
          <div className="mk-strat-empty">当前窗口内未检测到显著结构突破事件。</div>
        )}

        <div className="mk-micro-foot">{data.causal_note}</div>
      </div>
    </div>
  );
}
