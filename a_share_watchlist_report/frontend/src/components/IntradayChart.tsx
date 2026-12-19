import { useEffect, useId, useState } from "react";
import type { IntradayResponse } from "../marketApi";

const FULL_DAY_SLOTS = 241;

function fmtYiShort(amount: number | null | undefined): string {
  if (amount == null || Number.isNaN(amount) || amount <= 0) return "—";
  if (amount >= 1e12) return `${(amount / 1e12).toFixed(2)}万亿`;
  return `${(amount / 1e8).toFixed(2)}亿`;
}

function fmtSignedLots(lots: number): string {
  const abs = Math.abs(lots);
  const sign = lots > 0 ? "+" : lots < 0 ? "-" : "";
  if (abs >= 10000) return `${sign}${(abs / 10000).toFixed(1)}万手`;
  return `${sign}${abs.toLocaleString()}手`;
}

export function IntradayChart({
  data,
  height = 300,
  compact = false,
  onRefresh
}: {
  data: IntradayResponse;
  height?: number;
  compact?: boolean;
  onRefresh?: () => void;
}) {
  const uid = useId().replace(/:/g, "");
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);
  const [pinnedIdx, setPinnedIdx] = useState<number | null>(null);
  const [showBands, setShowBands] = useState(true);
  const [showVp, setShowVp] = useState(true);
  const [showSignals, setShowSignals] = useState(true);
  const [showRefLines, setShowRefLines] = useState(true);
  const [subPane, setSubPane] = useState<"volume" | "cvd">("volume");
  const [autoPoll, setAutoPoll] = useState(data.is_trading_session);

  useEffect(() => {
    setAutoPoll(data.is_trading_session);
  }, [data.ts_code, data.is_trading_session]);

  useEffect(() => {
    if (!autoPoll || !onRefresh) return;
    const id = window.setInterval(() => {
      onRefresh();
    }, 8000);
    return () => window.clearInterval(id);
  }, [autoPoll, onRefresh]);

  const pts = data.points;
  const ms = data.microstructure;
  const strat = data.strategy ?? null;
  const ob = data.order_book ?? null;
  const dl = data.daily_levels ?? null;
  const prev = data.prev_close > 0 ? data.prev_close : pts[0]?.price ?? 1;

  if (pts.length === 0) {
    return <div className="mk-intraday-empty">暂无分时分钟数据（{data.name}）</div>;
  }

  const w = 680;
  const priceH = Math.round(height * 0.65);
  const volTop = priceH + 16;
  const volH = Math.max(54, height - volTop - 22);
  const padL = 56;
  const padR = 54;
  const padT = 14;
  const innerW = w - padL - padR;

  let maxDev = 0.004 * prev;
  for (const p of pts) {
    maxDev = Math.max(maxDev, Math.abs(p.price - prev), Math.abs(p.avg_price - prev));
    if (showBands && p.vwap_upper_2 != null && p.vwap_lower_2 != null) {
      maxDev = Math.max(
        maxDev,
        Math.min(prev * 0.11, Math.abs(p.vwap_upper_2 - prev)),
        Math.min(prev * 0.11, Math.abs(p.vwap_lower_2 - prev))
      );
    }
  }
  maxDev *= 1.12;
  const yMax = prev + maxDev;
  const yMin = prev - maxDev;
  const maxPct = (maxDev / prev) * 100;

  const xAt = (i: number) => padL + (i / Math.max(1, FULL_DAY_SLOTS - 1)) * innerW;
  const yAt = (v: number) => {
    const clamped = Math.max(yMin, Math.min(yMax, v));
    return padT + ((yMax - clamped) / (yMax - yMin)) * (priceH - padT - 4);
  };
  const midY = yAt(prev);
  const midOffsetPct = (((midY - padT) / Math.max(1, priceH - padT - 4)) * 100).toFixed(1);

  const maxVol = Math.max(1, ...pts.map((p) => p.volume_lots));
  const avgVol = ms?.avg_minute_vol_lots ?? maxVol * 0.2;

  const cvdVals = pts.map((p) => p.cum_delta_lots ?? 0);
  const cvdMaxAbs = Math.max(1, ...cvdVals.map((v) => Math.abs(v)));
  const cvdZeroY = volTop + volH * 0.5;
  const cvdYAt = (v: number) => cvdZeroY - (v / cvdMaxAbs) * (volH * 0.44);

  const washIdxSet = new Set(
    (ms?.markers ?? []).filter((m) => m.kind === "SUSPECT_WASH_VOL").map((m) => m.index)
  );

  const priceLine = pts.map((p, i) => `${xAt(i).toFixed(1)},${yAt(p.price).toFixed(1)}`).join(" ");
  const avgLine = pts.map((p, i) => `${xAt(i).toFixed(1)},${yAt(p.avg_price).toFixed(1)}`).join(" ");
  const up1Line = pts.map((p, i) => `${xAt(i).toFixed(1)},${yAt(p.vwap_upper_1 ?? p.avg_price).toFixed(1)}`).join(" ");
  const lo1Line = pts.map((p, i) => `${xAt(i).toFixed(1)},${yAt(p.vwap_lower_1 ?? p.avg_price).toFixed(1)}`).join(" ");
  const up2Line = pts.map((p, i) => `${xAt(i).toFixed(1)},${yAt(p.vwap_upper_2 ?? p.avg_price).toFixed(1)}`).join(" ");
  const lo2Line = pts.map((p, i) => `${xAt(i).toFixed(1)},${yAt(p.vwap_lower_2 ?? p.avg_price).toFixed(1)}`).join(" ");
  const cvdLine = pts.map((p, i) => `${xAt(i).toFixed(1)},${cvdYAt(p.cum_delta_lots ?? 0).toFixed(1)}`).join(" ");

  const areaPath =
    `M ${xAt(0).toFixed(1)} ${midY.toFixed(1)} ` +
    pts.map((p, i) => `L ${xAt(i).toFixed(1)} ${yAt(p.price).toFixed(1)}`).join(" ") +
    ` L ${xAt(pts.length - 1).toFixed(1)} ${midY.toFixed(1)} Z`;

  const vpBins = ms?.volume_profile ?? [];
  const vpMaxVol = Math.max(1, ...vpBins.map((b) => b.vol_lots));
  const vpMaxBarW = innerW * 0.16;

  const focusIdx = hoverIdx ?? pinnedIdx;
  const activeIdx = focusIdx != null && focusIdx < pts.length ? focusIdx : pts.length - 1;
  const active = pts[activeIdx];
  const activePct = prev > 0 ? (active.price / prev - 1) * 100 : 0;
  const activeVwapDev = active.avg_price > 0 ? (active.price / active.avg_price - 1) * 100 : 0;
  const activeVolMult = avgVol > 0 ? active.volume_lots / avgVol : 0;

  const quoteDelta = data.price - prev;
  const quoteUp = quoteDelta >= 0;

  const timeTicks = [
    { idx: 0, label: "09:30" },
    { idx: 60, label: "10:30" },
    { idx: 120, label: "11:30/13:00" },
    { idx: 180, label: "14:00" },
    { idx: 240, label: "15:00" }
  ];

  const yLevels = [
    { val: yMax, pct: maxPct, tone: "#e56d67" },
    { val: prev + maxDev * 0.5, pct: maxPct * 0.5, tone: "#b87975" },
    { val: prev, pct: 0, tone: "#9eb2aa" },
    { val: prev - maxDev * 0.5, pct: -maxPct * 0.5, tone: "#6aa888" },
    { val: yMin, pct: -maxPct, tone: "#54bf88" }
  ];

  const handleMouseMove = (e: React.MouseEvent<SVGSVGElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const relX = ((e.clientX - rect.left) / rect.width) * w;
    const ratio = (relX - padL) / innerW;
    const idx = Math.round(ratio * (FULL_DAY_SLOTS - 1));
    if (idx >= 0 && idx < pts.length) {
      setHoverIdx(idx);
    } else {
      setHoverIdx(null);
    }
  };

  return (
    <div className="mk-intraday-pro">
      {/* Quote Header Strip */}
      <div className="mk-quote-strip">
        <div className="mk-quote-strip__main">
          <span className="mk-quote-strip__name">{data.name}</span>
          <span className="mk-muted mk-mono">{data.ts_code}</span>
          <strong className={`mk-quote-strip__price mk-mono ${quoteUp ? "mk-up" : "mk-down"}`}>
            {data.price.toFixed(2)}
          </strong>
          <span className={`mk-quote-strip__chg mk-mono ${quoteUp ? "mk-up" : "mk-down"}`}>
            {quoteUp ? "+" : ""}{quoteDelta.toFixed(2)} ({quoteUp ? "+" : ""}{data.pct_chg.toFixed(2)}%)
          </span>
        </div>
        <div className="mk-quote-strip__meta">
          <span>昨收 <strong className="mk-mono">{prev.toFixed(2)}</strong></span>
          {data.open != null ? <span>开 <strong className="mk-mono">{data.open.toFixed(2)}</strong></span> : null}
          {data.high != null ? <span>高 <strong className="mk-mono mk-up">{data.high.toFixed(2)}</strong></span> : null}
          {data.low != null ? <span>低 <strong className="mk-mono mk-down">{data.low.toFixed(2)}</strong></span> : null}
          {data.total_amount ? <span>额 <strong className="mk-mono">{fmtYiShort(data.total_amount)}</strong></span> : null}
          <span className={`mk-live-pill ${data.is_trading_session ? "mk-live-pill--on" : ""}`}>
            <i />
            {data.trade_date} {data.is_trading_session ? "盘中实时" : "最新收盘"}
          </span>
        </div>
      </div>

      {/* Controls + Hover Telemetry Bar */}
      <div className="mk-intraday__toolbar">
        <div className="mk-intraday__hud">
          <span className="mk-mono">时间 <strong>{active.time}</strong></span>
          <span className={`mk-mono ${activePct >= 0 ? "mk-up" : "mk-down"}`}>
            现价 <strong>{active.price.toFixed(2)}</strong> ({activePct >= 0 ? "+" : ""}{activePct.toFixed(2)}%)
          </span>
          <span className="mk-mono mk-gold">
            均价 <strong>{active.avg_price.toFixed(2)}</strong> ({activeVwapDev >= 0 ? "+" : ""}{activeVwapDev.toFixed(2)}%)
          </span>
          <span className="mk-mono mk-muted">
            量 <strong>{active.volume_lots.toLocaleString()}</strong>手 ({activeVolMult.toFixed(1)}x)
          </span>
        </div>
        <div className="mk-mini-toggles">
          <button type="button" className={showSignals ? "mk-chip mk-chip--on" : "mk-chip"} onClick={() => setShowSignals((v) => !v)}>
            策略标记
          </button>
          <button type="button" className={showRefLines ? "mk-chip mk-chip--on" : "mk-chip"} onClick={() => setShowRefLines((v) => !v)}>
            ORB/CYQ线
          </button>
          <button type="button" className={showBands ? "mk-chip mk-chip--on" : "mk-chip"} onClick={() => setShowBands((v) => !v)}>
            VWAP±2σ
          </button>
          <button type="button" className={showVp ? "mk-chip mk-chip--on" : "mk-chip"} onClick={() => setShowVp((v) => !v)}>
            筹码峰
          </button>
          <button
            type="button"
            className={subPane === "volume" ? "mk-chip mk-chip--on" : "mk-chip"}
            onClick={() => setSubPane("volume")}
          >
            成交量
          </button>
          <button
            type="button"
            className={subPane === "cvd" ? "mk-chip mk-chip--on" : "mk-chip"}
            onClick={() => setSubPane("cvd")}
          >
            净量CVD
          </button>
          {onRefresh ? (
            <>
              <button
                type="button"
                className={autoPoll ? "mk-chip mk-chip--live" : "mk-chip"}
                onClick={() => setAutoPoll((v) => !v)}
                title="每8秒自动拉取实时分时与五档盘口"
              >
                {autoPoll ? "● 8s实时" : "自动刷新"}
              </button>
              <button type="button" className="mk-chip" onClick={onRefresh} title="立即刷新分时与盘口">
                刷新
              </button>
            </>
          ) : null}
        </div>
      </div>

      {/* Main Chart + Optional 5-Level Order Book Split */}
      <div className={ob && !compact ? "mk-intraday-split" : ""}>
      {/* Dual-Pane SVG Chart with Volume Profile & VWAP Bands */}
      <svg
        viewBox={`0 0 ${w} ${height}`}
        className="mk-intraday__svg"
        onMouseMove={handleMouseMove}
        onMouseLeave={() => setHoverIdx(null)}
        role="img"
        aria-label={`${data.name} 实时分时与日内筹码分布图`}
      >
        <defs>
          <linearGradient id={`splitFill-${uid}`} x1="0" x2="0" y1="0" y2="1">
            <stop offset="0%" stopColor="rgba(229, 109, 103, 0.24)" />
            <stop offset={`${midOffsetPct}%`} stopColor="rgba(229, 109, 103, 0.02)" />
            <stop offset={`${midOffsetPct}%`} stopColor="rgba(84, 191, 136, 0.02)" />
            <stop offset="100%" stopColor="rgba(84, 191, 136, 0.22)" />
          </linearGradient>
        </defs>

        <rect x={padL} y={padT} width={innerW} height={priceH - padT - 4} fill="#0f1615" stroke="#22322d" rx={3} />

        {/* VA70 Shaded Value Area & POC Dashed Line */}
        {showVp && ms?.va70_low != null && ms?.va70_high != null ? (
          <rect
            x={padL + 1}
            y={yAt(ms.va70_high)}
            width={innerW - 2}
            height={Math.max(2, yAt(ms.va70_low) - yAt(ms.va70_high))}
            fill="rgba(67, 191, 193, 0.06)"
          />
        ) : null}

        {/* Right-Aligned Embedded Intraday Volume Profile Histogram */}
        {showVp && vpBins.length > 0 ? (
          <g>
            {vpBins.map((b, idx) => {
              const barW = (b.vol_lots / vpMaxVol) * vpMaxBarW;
              const y = yAt(b.price);
              const isPoc = ms?.poc_price != null && Math.abs(b.price - ms.poc_price) < 0.015;
              const fill = isPoc
                ? "rgba(240, 185, 73, 0.55)"
                : b.is_above_close
                  ? "rgba(229, 109, 103, 0.28)"
                  : "rgba(67, 191, 193, 0.28)";
              return (
                <rect
                  key={idx}
                  x={w - padR - barW - 1}
                  y={y - 2.6}
                  width={Math.max(1, barW)}
                  height={5.2}
                  rx={1}
                  fill={fill}
                >
                  <title>{`价位 ${b.price.toFixed(2)} | 成交 ${b.vol_lots.toLocaleString()}手 (${b.pct_of_total}%)`}</title>
                </rect>
              );
            })}
            {ms?.poc_price != null ? (
              <line
                x1={padL}
                x2={w - padR}
                y1={yAt(ms.poc_price)}
                y2={yAt(ms.poc_price)}
                stroke="rgba(240, 185, 73, 0.52)"
                strokeDasharray="6 3"
                strokeWidth="1"
              />
            ) : null}
          </g>
        ) : null}

        {/* Horizontal Grid + Y-axis labels */}
        {yLevels.map((lvl, idx) => {
          const y = yAt(lvl.val);
          const isMid = idx === 2;
          return (
            <g key={idx}>
              {idx > 0 && idx < 4 ? (
                <line
                  x1={padL}
                  x2={w - padR}
                  y1={y}
                  y2={y}
                  stroke={isMid ? "#567067" : "#1c2825"}
                  strokeDasharray={isMid ? "5 3" : "2 3"}
                  strokeWidth={isMid ? 1.1 : 0.8}
                />
              ) : null}
              <text x={padL - 6} y={y + 3.5} textAnchor="end" fontSize="10" fill={lvl.tone} className="mk-mono">
                {lvl.val.toFixed(2)}
              </text>
              <text x={w - padR + 6} y={y + 3.5} textAnchor="start" fontSize="10" fill={lvl.tone} className="mk-mono">
                {lvl.pct > 0 ? "+" : ""}{lvl.pct.toFixed(2)}%
              </text>
            </g>
          );
        })}

        {/* Vertical Time Guides */}
        {timeTicks.map((t) => {
          const x = xAt(t.idx);
          return (
            <g key={t.idx}>
              {t.idx > 0 && t.idx < 240 ? (
                <line x1={x} x2={x} y1={padT} y2={priceH - 4} stroke="#1a2623" strokeWidth="0.9" />
              ) : null}
              <text x={x} y={volTop + volH + 14} textAnchor="middle" fontSize="10" fill="#829890" className="mk-mono">
                {t.label}
              </text>
            </g>
          );
        })}

        {/* Cross-Timeframe Daily CYQ / MA20 & ORB Reference Lines */}
        {showRefLines ? (
          <g>
            {[
              strat?.orb_high != null
                ? { val: strat.orb_high, label: `ORB高 ${strat.orb_high.toFixed(2)}`, color: "rgba(96, 165, 250, 0.55)", dash: "4 3" }
                : null,
              strat?.orb_low != null
                ? { val: strat.orb_low, label: `ORB低 ${strat.orb_low.toFixed(2)}`, color: "rgba(96, 165, 250, 0.45)", dash: "4 3" }
                : null,
              dl?.cyq_upper_resistance != null
                ? { val: dl.cyq_upper_resistance, label: `CYQ套牢峰 ${dl.cyq_upper_resistance.toFixed(2)}`, color: "rgba(248, 113, 113, 0.72)", dash: "6 2" }
                : null,
              dl?.cyq_poc != null
                ? { val: dl.cyq_poc, label: `日CYQ峰 ${dl.cyq_poc.toFixed(2)}`, color: "rgba(250, 204, 21, 0.55)", dash: "5 3" }
                : null,
              dl?.boll_lower != null
                ? { val: dl.boll_lower, label: `日BOLL下 ${dl.boll_lower.toFixed(2)}`, color: "rgba(52, 211, 153, 0.60)", dash: "3 3" }
                : null
            ]
              .filter((x): x is { val: number; label: string; color: string; dash: string } => x != null && x.val >= yMin && x.val <= yMax)
              .map((ref) => {
                const ry = yAt(ref.val);
                return (
                  <g key={ref.label}>
                    <line x1={padL} x2={w - padR} y1={ry} y2={ry} stroke={ref.color} strokeDasharray={ref.dash} strokeWidth="0.95" />
                    <text x={padL + 4} y={ry - 2.5} fontSize="8.5" fill={ref.color} className="mk-mono">
                      {ref.label}
                    </text>
                  </g>
                );
              })}
          </g>
        ) : null}

        {/* VWAP ±1σ / ±2σ Dynamic Bands */}
        {showBands ? (
          <g>
            <polyline fill="none" stroke="rgba(229, 109, 103, 0.38)" strokeDasharray="3 3" strokeWidth="0.9" points={up2Line} />
            <polyline fill="none" stroke="rgba(240, 185, 73, 0.28)" strokeDasharray="2 3" strokeWidth="0.8" points={up1Line} />
            <polyline fill="none" stroke="rgba(67, 191, 193, 0.28)" strokeDasharray="2 3" strokeWidth="0.8" points={lo1Line} />
            <polyline fill="none" stroke="rgba(84, 191, 136, 0.38)" strokeDasharray="3 3" strokeWidth="0.9" points={lo2Line} />
          </g>
        ) : null}

        {/* Split Area Fill + Gold VWAP + White Price Line */}
        <path d={areaPath} fill={`url(#splitFill-${uid})`} />
        <polyline fill="none" stroke="#f0b949" strokeWidth="1.4" strokeOpacity="0.95" points={avgLine} />
        <polyline fill="none" stroke="#eef7f5" strokeWidth="1.75" points={priceLine} />

        {/* Latest Price Dot */}
        <circle
          cx={xAt(pts.length - 1)}
          cy={yAt(pts[pts.length - 1].price)}
          r={3}
          fill={pts[pts.length - 1].price >= prev ? "#e56d67" : "#54bf88"}
          stroke="#0f1615"
          strokeWidth="1.2"
        />

        {/* Event Markers (Microstructure Anomalies) */}
        {(ms?.markers ?? []).map((m) => {
          if (m.index >= pts.length) return null;
          const mx = xAt(m.index);
          const my = yAt(m.price);
          const bg =
            m.kind === "BULL_TRAP_SPIKE"
              ? "#e56d67"
              : m.kind === "WASHOUT_DIP"
                ? "#54bf88"
                : "#f0b949";
          const yOff = m.kind === "WASHOUT_DIP" ? 13 : -13;
          return (
            <g key={`${m.kind}-${m.index}`} onMouseEnter={() => setHoverIdx(m.index)} style={{ cursor: "pointer" }}>
              <line x1={mx} x2={mx} y1={my} y2={my + yOff * 0.55} stroke={bg} strokeWidth="1.1" />
              <circle cx={mx} cy={my + yOff} r={7.2} fill={bg} stroke="#0f1615" strokeWidth="1.2" />
              <text x={mx} y={my + yOff + 3.2} textAnchor="middle" fontSize="8.5" fontWeight="700" fill="#0d1213">
                {m.short_tag}
              </text>
              <title>{m.detail}</title>
            </g>
          );
        })}

        {/* Strict Causal Strategy Signal Markers (Zero Repainting) */}
        {showSignals && strat?.signals
          ? strat.signals.map((sig) => {
              if (sig.index >= pts.length) return null;
              const sx = xAt(sig.index);
              const sy = yAt(sig.price);
              const isLong = sig.direction === "LONG_WATCH" || sig.direction === "T0_BUY";
              const isCyq = sig.strategy_id.startsWith("CYQ_");
              const fill = isCyq
                ? "#c084fc"
                : isLong
                  ? "#fb7185"
                  : sig.direction === "T0_SELL"
                    ? "#38bdf8"
                    : "#f59e0b";
              const dy = isLong ? 22 : -22;
              const badgeY = Math.max(padT + 10, Math.min(priceH - 14, sy + dy));
              const arrowPts = isLong
                ? `${sx},${sy + 4} ${sx - 4},${sy + 11} ${sx + 4},${sy + 11}`
                : `${sx},${sy - 4} ${sx - 4},${sy - 11} ${sx + 4},${sy - 11}`;
              return (
                <g
                  key={`${sig.strategy_id}-${sig.index}`}
                  onMouseEnter={() => setHoverIdx(sig.index)}
                  onClick={() => setPinnedIdx((p) => (p === sig.index ? null : sig.index))}
                  style={{ cursor: "pointer" }}
                >
                  <polygon points={arrowPts} fill={fill} stroke="#0d1213" strokeWidth="0.9" />
                  <rect
                    x={sx - 10}
                    y={badgeY - 7.5}
                    width={20}
                    height={15}
                    rx={3}
                    fill={fill}
                    stroke="#0d1213"
                    strokeWidth="1"
                  />
                  <text x={sx} y={badgeY + 3} textAnchor="middle" fontSize="8.5" fontWeight="800" fill="#0b1111">
                    {sig.short_tag}
                  </text>
                  <title>{`${sig.time} [${sig.strategy_name}] @${sig.price.toFixed(2)} | ${sig.reason}`}</title>
                </g>
              );
            })
          : null}

        {/* Lower Pane: Volume Bars OR Cumulative Delta (CVD Proxy) */}
        <rect x={padL} y={volTop} width={innerW} height={volH} fill="#0e1413" stroke="#22322d" rx={3} />
        {subPane === "volume" ? (
          <>
            {avgVol > 0 ? (
              <line
                x1={padL}
                x2={w - padR}
                y1={volTop + volH - Math.min(volH - 4, (avgVol / maxVol) * (volH - 4)) - 1}
                y2={volTop + volH - Math.min(volH - 4, (avgVol / maxVol) * (volH - 4)) - 1}
                stroke="#3a524b"
                strokeDasharray="3 3"
                strokeWidth="0.8"
              />
            ) : null}
            {pts.map((p, i) => {
              const x = xAt(i);
              const bh = Math.max(1.2, (p.volume_lots / maxVol) * (volH - 4));
              const prevP = i > 0 ? pts[i - 1].price : prev;
              const up = p.price >= prevP;
              const isWash = washIdxSet.has(i);
              const fill = isWash
                ? "#f0b949"
                : up
                  ? "rgba(229, 109, 103, 0.78)"
                  : "rgba(84, 191, 136, 0.78)";
              return (
                <rect
                  key={p.time}
                  x={x - (isWash ? 1.2 : 0.85)}
                  y={volTop + volH - bh - 1}
                  width={isWash ? 2.4 : 1.7}
                  height={bh}
                  fill={fill}
                />
              );
            })}
          </>
        ) : (
          <>
            <line x1={padL} x2={w - padR} y1={cvdZeroY} y2={cvdZeroY} stroke="#3c524b" strokeDasharray="3 3" strokeWidth="0.9" />
            <text x={padL - 5} y={cvdZeroY + 3} textAnchor="end" fontSize="9.5" fill="#829890" className="mk-mono">
              CVD 0
            </text>
            <polyline
              fill="none"
              stroke={(pts[pts.length - 1].cum_delta_lots ?? 0) >= 0 ? "#e56d67" : "#54bf88"}
              strokeWidth="1.6"
              points={cvdLine}
            />
          </>
        )}

        {/* Dual Crosshair */}
        {focusIdx != null && focusIdx < pts.length ? (
          <g pointerEvents="none">
            <line x1={xAt(focusIdx)} x2={xAt(focusIdx)} y1={padT} y2={volTop + volH} stroke="#7ea69d" strokeDasharray="3 2" strokeWidth="0.9" />
            <line x1={padL} x2={w - padR} y1={yAt(pts[focusIdx].price)} y2={yAt(pts[focusIdx].price)} stroke="#7ea69d" strokeDasharray="3 2" strokeWidth="0.9" />
            <circle cx={xAt(focusIdx)} cy={yAt(pts[focusIdx].price)} r={3.8} fill="#53d6d8" stroke="#0d1213" strokeWidth="1.4" />
            <rect x={2} y={yAt(pts[focusIdx].price) - 8} width={50} height={16} rx={3} fill="#253a35" />
            <text x={27} y={yAt(pts[focusIdx].price) + 3.5} textAnchor="middle" fontSize="9.5" fill="#edf4ef" className="mk-mono">
              {pts[focusIdx].price.toFixed(2)}
            </text>
            <rect x={w - padR + 2} y={yAt(pts[focusIdx].price) - 8} width={50} height={16} rx={3} fill="#253a35" />
            <text
              x={w - padR + 27}
              y={yAt(pts[focusIdx].price) + 3.5}
              textAnchor="middle"
              fontSize="9.5"
              fill={activePct >= 0 ? "#ff9f9a" : "#7ee0ab"}
              className="mk-mono"
            >
              {activePct >= 0 ? "+" : ""}{activePct.toFixed(2)}%
            </text>
          </g>
        ) : null}
      </svg>

      {/* Right-Side 5-Level Live Order Book + Outer/Inner Tape */}
      {ob && !compact ? (() => {
        const maxBookLot = Math.max(
          1,
          ...ob.asks.map((a) => a.lots),
          ...ob.bids.map((b) => b.lots)
        );
        const asksRev = [...ob.asks].map((lv, i) => ({ ...lv, idx: i + 1 })).reverse();
        const outerPct = ob.outer_ratio_pct ?? 50;
        return (
          <aside className="mk-orderbook" aria-label="实时五档盘口">
            <div className="mk-orderbook__head">
              <strong>五档盘口</strong>
              <span className="mk-mono mk-muted">{ob.quote_time}</span>
            </div>
            {ob.seal_amount_yi != null ? (
              <div className={`mk-orderbook__seal mk-mono ${ob.seal_amount_yi >= 0 ? "mk-up" : "mk-down"}`}>
                {ob.seal_amount_yi >= 0 ? "封单" : "跌停封单"} {Math.abs(ob.seal_amount_yi).toFixed(2)}亿
                {ob.seal_to_amount_pct != null ? ` (${ob.seal_to_amount_pct.toFixed(1)}%)` : ""}
              </div>
            ) : null}
            <div className="mk-orderbook__side">
              {asksRev.map((lv) => (
                <div key={`ask-${lv.idx}`} className="mk-ob-row mk-mono">
                  <span className="mk-ob-bar mk-ob-bar--ask" style={{ width: `${(lv.lots / maxBookLot) * 100}%` }} />
                  <span className="mk-muted">卖{lv.idx}</span>
                  <span className={lv.price >= prev ? "mk-up" : lv.price > 0 ? "mk-down" : "mk-muted"}>
                    {lv.price > 0 ? lv.price.toFixed(2) : "—"}
                  </span>
                  <span>{lv.lots > 0 ? lv.lots.toLocaleString() : "—"}</span>
                </div>
              ))}
            </div>
            <div className="mk-orderbook__mid mk-mono">
              <span className={quoteUp ? "mk-up" : "mk-down"}>{data.price.toFixed(2)}</span>
              <span className="mk-muted">
                委比 {ob.order_imbalance_pct != null ? `${ob.order_imbalance_pct >= 0 ? "+" : ""}${ob.order_imbalance_pct.toFixed(1)}%` : "—"}
              </span>
            </div>
            <div className="mk-orderbook__side">
              {ob.bids.map((lv, i) => (
                <div key={`bid-${i}`} className="mk-ob-row mk-mono">
                  <span className="mk-ob-bar mk-ob-bar--bid" style={{ width: `${(lv.lots / maxBookLot) * 100}%` }} />
                  <span className="mk-muted">买{i + 1}</span>
                  <span className={lv.price >= prev ? "mk-up" : lv.price > 0 ? "mk-down" : "mk-muted"}>
                    {lv.price > 0 ? lv.price.toFixed(2) : "—"}
                  </span>
                  <span>{lv.lots > 0 ? lv.lots.toLocaleString() : "—"}</span>
                </div>
              ))}
            </div>
            <div className="mk-orderbook__tape">
              <div className="mk-tape-bar">
                <div className="mk-tape-bar__out" style={{ width: `${outerPct}%` }} />
              </div>
              <div className="mk-tape-nums mk-mono">
                <span className="mk-up">外 {(ob.outer_lots / 10000).toFixed(1)}万</span>
                <span className="mk-down">内 {(ob.inner_lots / 10000).toFixed(1)}万</span>
              </div>
              <div className="mk-tape-meta mk-mono mk-muted">
                <span>换 {ob.turnover_pct != null ? `${ob.turnover_pct.toFixed(1)}%` : "—"}</span>
                <span>量比 {ob.vol_ratio != null ? ob.vol_ratio.toFixed(2) : "—"}</span>
              </div>
            </div>
          </aside>
        );
      })() : null}
      </div>

      {/* Legend */}
      <div className="mk-chart-legend">
        <span><i className="dot dot--white" /> 分时价</span>
        <span><i className="dot dot--amber" /> VWAP均价 / POC线</span>
        <span><i className="dot dot--coral" /> 承/突/强/蓄/吸/封:多头观察点 · 冲:急拉</span>
        <span><i className="dot dot--blue" /> 抛/阻/破/弱/炸:高抛与风险观察点</span>
      </div>

      {/* Real-Time Microstructure Probability Forecast (V3.5) */}
      {data.forecast && !compact ? (() => {
        const fc = data.forecast;
        const regimeTone =
          fc.intraday_regime === "STRONG_TREND_SURGE" || fc.intraday_regime === "HIGH_TIGHT_ACCUM"
            ? "good"
            : fc.intraday_regime === "DISTRIBUTION_FADE"
              ? "bad"
              : "info";
        return (
          <div className="mk-forecast-panel">
            <div className="mk-forecast-head">
              <div className="mk-strat-head__title">
                <strong>实时概率预测与盘口微结构</strong>
                <span className={`mk-pill mk-pill--${regimeTone}`}>{fc.intraday_regime_cn}</span>
                <span className="mk-badge mk-badge--cyan">在线因果·条件概率</span>
              </div>
              <div className="mk-forecast-micro mk-mono">
                {fc.microprice != null ? (
                  <span>
                    Stoikov微价 <strong>{fc.microprice.toFixed(3)}</strong>
                    {fc.microprice_bias_bps != null ? (
                      <em className={fc.microprice_bias_bps >= 0 ? "mk-up" : "mk-down"}>
                        {" "}({fc.microprice_bias_bps >= 0 ? "+" : ""}{fc.microprice_bias_bps.toFixed(1)}bp)
                      </em>
                    ) : null}
                  </span>
                ) : null}
                {fc.weighted_book_imbalance_pct != null ? (
                  <span>
                    五档加权委比{" "}
                    <strong className={fc.weighted_book_imbalance_pct >= 0 ? "mk-up" : "mk-down"}>
                      {fc.weighted_book_imbalance_pct >= 0 ? "+" : ""}
                      {fc.weighted_book_imbalance_pct.toFixed(1)}%
                    </strong>
                  </span>
                ) : null}
              </div>
            </div>

            <div className="mk-forecast-gauges">
              <div className="mk-gauge">
                <div className="mk-gauge__top">
                  <span>未来30m~收盘延续走强 P(Up)</span>
                  <strong className="mk-mono mk-up">{fc.prob_continue_up_pct.toFixed(1)}%</strong>
                </div>
                <div className="mk-gauge__track">
                  <div className="mk-gauge__fill mk-gauge__fill--up" style={{ width: `${Math.min(100, Math.max(0, fc.prob_continue_up_pct))}%` }} />
                </div>
              </div>

              <div className="mk-gauge">
                <div className="mk-gauge__top">
                  <span>盘中冲板/封板条件概率 P(LimitUp)</span>
                  <strong className="mk-mono mk-gold">{fc.prob_limit_up_pct.toFixed(1)}%</strong>
                </div>
                <div className="mk-gauge__track">
                  <div className="mk-gauge__fill mk-gauge__fill--gold" style={{ width: `${Math.min(100, Math.max(0, fc.prob_limit_up_pct))}%` }} />
                </div>
              </div>

              <div className="mk-gauge">
                <div className="mk-gauge__top">
                  <span>冲高回落/派发风险 P(Fade)</span>
                  <strong className="mk-mono mk-down">{fc.prob_fade_risk_pct.toFixed(1)}%</strong>
                </div>
                <div className="mk-gauge__track">
                  <div className="mk-gauge__fill mk-gauge__fill--down" style={{ width: `${Math.min(100, Math.max(0, fc.prob_fade_risk_pct))}%` }} />
                </div>
              </div>
            </div>

            {fc.drivers.length > 0 ? (
              <div className="mk-forecast-drivers">
                {fc.drivers.map((d, idx) => (
                  <span key={idx} className="mk-driver-chip">{d}</span>
                ))}
              </div>
            ) : null}

            <div className="mk-micro-foot">{fc.forecast_note}</div>
          </div>
        );
      })() : null}

      {/* Pro V2 Microstructure Diagnostic Panel */}
      {ms ? (
        <div className="mk-micro-panel">
          <div className="mk-micro-tags">
            {ms.pattern_tags.map((t) => (
              <span key={t.code} className={`mk-pill mk-pill--${t.tone}`} title={t.reason}>
                {t.label}
              </span>
            ))}
          </div>

          <div className={`mk-micro-grid ${compact ? "mk-micro-grid--compact" : "mk-micro-grid--4col"}`}>
            <div className="mk-micro-cell">
              <span>日内筹码峰 POC / VA70</span>
              <strong className="mk-mono mk-gold">{ms.poc_price != null ? ms.poc_price.toFixed(2) : "—"}</strong>
              <small>70%区 {ms.va70_low?.toFixed(2) ?? "—"}~{ms.va70_high?.toFixed(2) ?? "—"}</small>
            </div>

            <div className="mk-micro-cell">
              <span>当日套牢盘占比</span>
              <strong className={`mk-mono ${(ms.trapped_vol_ratio_pct ?? 0) >= 65 ? "mk-down" : "mk-up"}`}>
                {ms.trapped_vol_ratio_pct != null ? `${ms.trapped_vol_ratio_pct.toFixed(1)}%` : "—"}
              </strong>
              <small>成交成本高于收盘价比例</small>
            </div>

            <div className="mk-micro-cell">
              <span>聪明钱比值 Q</span>
              <strong
                className={`mk-mono ${
                  ms.smart_money_q != null && ms.smart_money_q <= 0.996
                    ? "mk-up"
                    : ms.smart_money_q != null && ms.smart_money_q >= 1.004
                      ? "mk-down"
                      : ""
                }`}
              >
                {ms.smart_money_q != null ? ms.smart_money_q.toFixed(4) : "—"}
              </strong>
              <small>{ms.smart_money_label}</small>
            </div>

            <div className="mk-micro-cell">
              <span>均价线上方占比</span>
              <strong className="mk-mono">{ms.above_vwap_ratio_pct.toFixed(1)}%</strong>
              <small>收盘偏均价 {ms.close_vs_vwap_pct >= 0 ? "+" : ""}{ms.close_vs_vwap_pct.toFixed(2)}%</small>
            </div>

            <div className="mk-micro-cell">
              <span>距高回撤 / 距低反弹</span>
              <strong className="mk-mono">
                <span className="mk-down">{ms.pullback_from_high_pct.toFixed(2)}%</span> /{" "}
                <span className="mk-up">+{ms.rebound_from_low_pct.toFixed(2)}%</span>
              </strong>
              <small>最大上乖离 +{ms.max_up_dev_vwap_pct.toFixed(2)}%</small>
            </div>

            <div className="mk-micro-cell">
              <span>量比剪刀差 / 拉砸斜率</span>
              <strong className="mk-mono">
                {ms.up_down_vol_ratio != null ? `${ms.up_down_vol_ratio.toFixed(2)}x` : "—"} ·{" "}
                {ms.rally_drop_slope_ratio != null ? `${ms.rally_drop_slope_ratio.toFixed(2)}x` : "—"}
              </strong>
              <small>价量相关 {ms.pv_corr != null ? ms.pv_corr.toFixed(3) : "—"}</small>
            </div>

            <div className="mk-micro-cell">
              <span>累积净量能 CVD</span>
              <strong className={`mk-mono ${(ms.cvd_end_lots ?? 0) >= 0 ? "mk-up" : "mk-down"}`}>
                {fmtSignedLots(ms.cvd_end_lots ?? 0)}
              </strong>
              <small>{ms.cvd_divergence ?? "—"}</small>
            </div>

            <div className="mk-micro-cell">
              <span>疑似对倒巨量分钟</span>
              <strong className={`mk-mono ${ms.suspect_wash_count > 0 ? "mk-gold" : ""}`}>
                {ms.suspect_wash_count} 处
              </strong>
              <small>均量 {ms.avg_minute_vol_lots.toLocaleString()} 手/分</small>
            </div>
          </div>

          {/* 4-Session Intraday Rhythm Breakdown */}
          {ms.sessions && ms.sessions.length > 0 && !compact ? (
            <div className="mk-session-grid">
              {ms.sessions.map((s) => (
                <div key={s.range} className="mk-session-card">
                  <div className="mk-session-card__top">
                    <strong>{s.name}</strong>
                    <span className="mk-muted mk-mono">{s.range}</span>
                  </div>
                  <div className="mk-session-card__nums mk-mono">
                    <span className={s.ret_pct != null && s.ret_pct >= 0 ? "mk-up" : "mk-down"}>
                      {s.ret_pct != null ? `${s.ret_pct >= 0 ? "+" : ""}${s.ret_pct.toFixed(2)}%` : "—"}
                    </span>
                    <span className="mk-muted">量占 {s.vol_share_pct.toFixed(1)}%</span>
                  </div>
                  <div className="mk-session-card__foot mk-mono">
                    <span className={s.net_delta_lots >= 0 ? "mk-up" : "mk-down"}>
                      净量 {fmtSignedLots(s.net_delta_lots)}
                    </span>
                    <span className="mk-muted">
                      偏均 {s.end_vs_vwap_pct != null ? `${s.end_vs_vwap_pct >= 0 ? "+" : ""}${s.end_vs_vwap_pct.toFixed(2)}%` : "—"}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          ) : null}

          {ms.markers.length > 0 ? (
            <div className="mk-micro-markers">
              {ms.markers.map((m) => (
                <button
                  key={`${m.kind}-${m.index}`}
                  type="button"
                  className={`mk-marker-chip ${pinnedIdx === m.index ? "mk-marker-chip--active" : ""}`}
                  onMouseEnter={() => setHoverIdx(m.index)}
                  onMouseLeave={() => setHoverIdx(null)}
                  onClick={() => setPinnedIdx((prevIdx) => (prevIdx === m.index ? null : m.index))}
                >
                  <span className={`mk-marker-dot mk-marker-dot--${m.kind}`}>{m.short_tag}</span>
                  <span>{m.detail}</span>
                </button>
              ))}
            </div>
          ) : null}

          <div className="mk-micro-foot">{ms.boundary_note}</div>
        </div>
      ) : null}

      {/* Strict Causal Intraday Strategy Signal Ledger */}
      {strat && !compact ? (
        <div className="mk-strat-panel">
          <div className="mk-strat-head">
            <div className="mk-strat-head__title">
              <strong>日内策略观察点账本</strong>
              <span className="mk-badge mk-badge--cyan">严格因果·零未来函数</span>
            </div>
            <div className="mk-strat-head__stats mk-mono">
              {strat.orb_low != null && strat.orb_high != null ? (
                <span>ORB(15m) {strat.orb_low.toFixed(2)}~{strat.orb_high.toFixed(2)}</span>
              ) : null}
              <span>振幅 {strat.intraday_amp_pct.toFixed(2)}% ({strat.t0_feasible ? "具备做T波动空间" : "振幅偏窄·慎做T"})</span>
              <span>多/空信号 {strat.long_signal_count}/{strat.short_signal_count}</span>
              {strat.signals.length > 0 ? (
                <>
                  {strat.favorable_30m_count != null ? (
                    <span>
                      30分正向 {strat.favorable_30m_count}/{strat.signals.length} (
                      {Math.round((strat.favorable_30m_count / strat.signals.length) * 100)}%)
                    </span>
                  ) : null}
                  <span>
                    至收盘正向 {strat.favorable_count}/{strat.signals.length} (
                    {Math.round((strat.favorable_count / strat.signals.length) * 100)}%)
                  </span>
                </>
              ) : null}
            </div>
          </div>

          {strat.simulated_t0_pair_desc && strat.simulated_t0_net_pct != null ? (
            <div className="mk-t0-sim-bar mk-mono">
              <span>{strat.simulated_t0_pair_desc}</span>
              <span>
                毛差价 {strat.simulated_t0_gross_pct != null && strat.simulated_t0_gross_pct >= 0 ? "+" : ""}
                {strat.simulated_t0_gross_pct?.toFixed(2)}% · 扣费({strat.t0_cost_threshold_pct}%)净差价{" "}
                <strong className={strat.simulated_t0_net_pct >= 0 ? "mk-up" : "mk-down"}>
                  {strat.simulated_t0_net_pct >= 0 ? "+" : ""}
                  {strat.simulated_t0_net_pct.toFixed(2)}%
                </strong>
              </span>
            </div>
          ) : null}

          {strat.signals.length > 0 ? (
            <div className="mk-strat-list">
              {strat.signals.map((sig) => {
                const isLong = sig.direction === "LONG_WATCH" || sig.direction === "T0_BUY";
                const dirLabel =
                  sig.direction === "LONG_WATCH"
                    ? "顺势观察"
                    : sig.direction === "T0_BUY"
                      ? "底仓低吸"
                      : sig.direction === "T0_SELL"
                        ? "底仓高抛"
                        : "风险警示";
                return (
                  <button
                    key={`${sig.strategy_id}-${sig.index}`}
                    type="button"
                    className={`mk-strat-row ${pinnedIdx === sig.index ? "mk-strat-row--active" : ""}`}
                    onMouseEnter={() => setHoverIdx(sig.index)}
                    onMouseLeave={() => setHoverIdx(null)}
                    onClick={() => setPinnedIdx((p) => (p === sig.index ? null : sig.index))}
                  >
                    <span className={`mk-sig-badge ${isLong ? "mk-sig-badge--long" : "mk-sig-badge--short"}`}>
                      {sig.short_tag}
                    </span>
                    <span className="mk-mono mk-strat-row__time">{sig.time}</span>
                    <span className="mk-strat-row__name">
                      <strong>{sig.strategy_name}</strong>
                      <small>{dirLabel}</small>
                    </span>
                    <span className="mk-mono mk-strat-row__px">
                      @{sig.price.toFixed(2)}
                      {sig.invalidation_price != null ? (
                        <small className="mk-muted"> 失效 {sig.invalidation_price.toFixed(2)}</small>
                      ) : null}
                    </span>
                    <span className="mk-strat-row__reason">{sig.reason}</span>
                    <span className="mk-mono mk-strat-row__eval">
                      <span className={sig.is_favorable_to_close ? "mk-up" : "mk-down"}>
                        →收盘 {sig.eval_to_close_pct >= 0 ? "+" : ""}{sig.eval_to_close_pct.toFixed(2)}%
                        <small>{sig.is_favorable_to_close ? " 正向" : " 逆向"}</small>
                      </span>
                      {sig.eval_30m_pct != null && sig.mfe_pct != null ? (
                        <small className="mk-muted" style={{ display: "block", fontSize: 10 }}>
                          30m {sig.eval_30m_pct >= 0 ? "+" : ""}{sig.eval_30m_pct.toFixed(2)}% · MFE +{sig.mfe_pct.toFixed(2)}%
                        </small>
                      ) : null}
                    </span>
                  </button>
                );
              })}
            </div>
          ) : (
            <div className="mk-strat-empty">当日未触发高置信度因果策略观察点（行情较平稳或受熔断规则过滤）。</div>
          )}

          <div className="mk-micro-foot">{strat.causal_note}</div>
        </div>
      ) : null}
    </div>
  );
}
