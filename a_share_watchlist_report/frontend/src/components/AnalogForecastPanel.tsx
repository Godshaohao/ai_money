import { useState } from "react";
import type { AnalogForecastResponse } from "../marketApi";

type Props = {
  data: AnalogForecastResponse | null;
  loading?: boolean;
  error?: string;
  onSelectStock?: (tsCode: string) => void;
};

function fmtDate(d: number): string {
  const s = String(d);
  return s.length === 8 ? `${s.slice(0, 4)}-${s.slice(4, 6)}-${s.slice(6, 8)}` : s;
}

function fmtSigned(v: number, digits = 2): string {
  return `${v >= 0 ? "+" : ""}${v.toFixed(digits)}%`;
}

export function AnalogForecastPanel({ data, loading, error, onSelectStock }: Props) {
  const [showCases, setShowCases] = useState(true);

  if (loading && !data) {
    return (
      <div className="mk-drawer-sec">
        <h4>历史相似形态 K-NN 实证预测（纯 Rust + Rayon 全市场检索）</h4>
        <div className="mk-intraday-empty">正在全市场近 3 年样本库中检索最相似历史形态...</div>
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="mk-drawer-sec">
        <h4>历史相似形态 K-NN 实证预测</h4>
        <div className="mk-intraday-empty">{error}</div>
      </div>
    );
  }

  if (!data || data.horizons.length === 0) return null;

  const horizons = data.horizons;
  // Build SVG empirical fan chart for T+0 (0%) -> T+1 -> T+3 -> T+5
  const xs = [0, 1, 2, 3];
  const labels = ["T+0", ...horizons.map((h) => `T+${h.horizon_days}`)];
  const p10s = [0, ...horizons.map((h) => h.p10_ret_pct)];
  const p25s = [0, ...horizons.map((h) => h.p25_ret_pct)];
  const p50s = [0, ...horizons.map((h) => h.median_ret_pct)];
  const p75s = [0, ...horizons.map((h) => h.p75_ret_pct)];
  const p90s = [0, ...horizons.map((h) => h.p90_ret_pct)];

  const allVals = [...p10s, ...p90s, 3, -3];
  const yMin = Math.min(...allVals) * 1.12;
  const yMax = Math.max(...allVals) * 1.12;
  const span = Math.max(4, yMax - yMin);

  const w = 540;
  const h = 158;
  const padL = 44;
  const padR = 24;
  const padT = 14;
  const padB = 24;
  const innerW = w - padL - padR;
  const innerH = h - padT - padB;

  const xAt = (i: number) => padL + (i / (xs.length - 1)) * innerW;
  const yAt = (v: number) => padT + ((yMax - v) / span) * innerH;
  const zeroY = yAt(0);

  const bandPoly = (upper: number[], lower: number[]) => {
    const top = upper.map((v, i) => `${xAt(i).toFixed(1)},${yAt(v).toFixed(1)}`).join(" ");
    const bot = [...lower]
      .reverse()
      .map((v, idx) => {
        const origI = lower.length - 1 - idx;
        return `${xAt(origI).toFixed(1)},${yAt(v).toFixed(1)}`;
      })
      .join(" ");
    return `${top} ${bot}`;
  };

  const medLine = p50s.map((v, i) => `${xAt(i).toFixed(1)},${yAt(v).toFixed(1)}`).join(" ");
  const lastMed = p50s[p50s.length - 1] ?? 0;

  return (
    <div className="mk-drawer-sec mk-analog-panel">
      <div className="mk-analog-head">
        <div>
          <h4>
            历史相似形态 K-NN 实证预测扇形带（T+1 / T+3 / T+5）
            <span className="mk-badge mk-badge--cyan" style={{ marginLeft: 8 }}>
              样本库 {data.corpus_size.toLocaleString()} 条
            </span>
          </h4>
          <span className="mk-muted mk-mono" style={{ fontSize: 11 }}>
            基准日 {fmtDate(data.as_of_date)} · Top-{data.k_neighbors} 相似样本 · 平均相似度 {data.avg_similarity_pct.toFixed(1)}% · 耗时 {data.elapsed_ms} ms
          </span>
        </div>
        <button
          type="button"
          className="mk-btn mk-btn--ghost"
          style={{ padding: "4px 10px", fontSize: 12 }}
          onClick={() => setShowCases((v) => !v)}
        >
          {showCases ? "收起相似案例" : `展开 Top ${data.top_cases.length} 相似案例`}
        </button>
      </div>

      {/* Empirical Return Fan Chart + 3 Horizon Cards */}
      <div className="mk-analog-grid">
        <div className="mk-analog-chart-wrap">
          <svg viewBox={`0 0 ${w} ${h}`} className="mk-svg-chart" role="img" aria-label="历史相似形态收益分位数扇形图">
            {[yMax * 0.85, 0, yMin * 0.85].map((lvl, idx) => {
              const y = yAt(lvl);
              const isZero = idx === 1;
              return (
                <g key={idx}>
                  <line
                    x1={padL}
                    x2={w - padR}
                    y1={y}
                    y2={y}
                    stroke={isZero ? "#4a655d" : "#22312c"}
                    strokeDasharray={isZero ? "4 3" : "2 3"}
                    strokeWidth={isZero ? "1.1" : "0.8"}
                  />
                  <text x={padL - 6} y={y + 3.5} textAnchor="end" fontSize="9.5" fill={isZero ? "#b7cbc3" : "#7e948c"} className="mk-mono">
                    {lvl >= 0 ? `+${lvl.toFixed(0)}%` : `${lvl.toFixed(0)}%`}
                  </text>
                </g>
              );
            })}

            {/* P10-P90 Outer Fan */}
            <polygon points={bandPoly(p90s, p10s)} fill="rgba(83, 214, 216, 0.12)" />
            {/* P25-P75 Inner IQR Fan */}
            <polygon points={bandPoly(p75s, p25s)} fill="rgba(83, 214, 216, 0.24)" />
            {/* Median Trajectory */}
            <polyline
              fill="none"
              stroke={lastMed >= 0 ? "#fb7185" : "#54bf88"}
              strokeWidth="2.2"
              points={medLine}
            />

            {xs.map((_, i) => (
              <g key={i}>
                <circle
                  cx={xAt(i)}
                  cy={yAt(p50s[i])}
                  r={i === 0 ? 3 : 3.8}
                  fill={p50s[i] >= 0 ? "#fb7185" : "#54bf88"}
                  stroke="#0d1213"
                  strokeWidth="1.2"
                />
                {i > 0 ? (
                  <text
                    x={xAt(i)}
                    y={yAt(p50s[i]) - 7}
                    textAnchor="middle"
                    fontSize="9.5"
                    fontWeight="700"
                    fill={p50s[i] >= 0 ? "#fda4af" : "#7ee0ab"}
                    className="mk-mono"
                  >
                    {fmtSigned(p50s[i], 1)}
                  </text>
                ) : null}
                <text x={xAt(i)} y={h - 6} textAnchor="middle" fontSize="10" fill="#9fb2aa" className="mk-mono">
                  {labels[i]}
                </text>
              </g>
            ))}

            {/* Reference zero dot */}
            <circle cx={xAt(0)} cy={zeroY} r={2.5} fill="#b7cbc3" />
          </svg>
          <div className="mk-chart-legend" style={{ marginTop: 4 }}>
            <span><i className="dot dot--coral" /> 中位数路径 (P50)</span>
            <span><i className="dot dot--blue" /> 浅扇区 P10~P90 · 深扇区 P25~P75</span>
          </div>
        </div>

        <div className="mk-analog-cards">
          {horizons.map((hz) => (
            <div key={hz.horizon_days} className="mk-analog-hcard">
              <div className="mk-analog-hcard__top">
                <strong>T+{hz.horizon_days} 实证分布</strong>
                <span className={`mk-mono ${hz.win_rate_pct >= 52 ? "mk-up" : hz.win_rate_pct <= 45 ? "mk-down" : ""}`}>
                  胜率 {hz.win_rate_pct.toFixed(1)}%
                </span>
              </div>
              <div className="mk-analog-hcard__mid mk-mono">
                <div>
                  <span className="mk-muted">中位</span>
                  <strong className={hz.median_ret_pct >= 0 ? "mk-up" : "mk-down"}>
                    {fmtSigned(hz.median_ret_pct)}
                  </strong>
                </div>
                <div>
                  <span className="mk-muted">均值</span>
                  <strong className={hz.mean_ret_pct >= 0 ? "mk-up" : "mk-down"}>
                    {fmtSigned(hz.mean_ret_pct)}
                  </strong>
                </div>
                <div>
                  <span className="mk-muted">IQR</span>
                  <span>
                    {fmtSigned(hz.p25_ret_pct, 1)}~{fmtSigned(hz.p75_ret_pct, 1)}
                  </span>
                </div>
              </div>
              <div className="mk-analog-hcard__tails mk-mono">
                <span className="mk-up">大肉(≥+7%) {hz.big_gain_prob_pct.toFixed(0)}%</span>
                <span className="mk-down">大面(≤-7%) {hz.big_loss_prob_pct.toFixed(0)}%</span>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Inspectable Top-K Historical Analog Cases */}
      {showCases && data.top_cases.length > 0 ? (
        <div className="mk-table-wrap" style={{ marginTop: 10 }}>
          <table className="mk-table mk-table--compact">
            <thead>
              <tr>
                <th>相似历史案例</th>
                <th>日期</th>
                <th>相似度</th>
                <th>当日</th>
                <th>5日</th>
                <th>20日</th>
                <th>实证 T+1</th>
                <th>实证 T+3</th>
                <th>实证 T+5</th>
              </tr>
            </thead>
            <tbody>
              {data.top_cases.map((c) => (
                <tr key={`${c.ts_code}-${c.trade_date}`}>
                  <td>
                    {onSelectStock ? (
                      <button type="button" className="mk-link" onClick={() => onSelectStock(c.ts_code)}>
                        <strong>{c.name}</strong> <span className="mk-muted">{c.ts_code}</span>
                      </button>
                    ) : (
                      <>
                        <strong>{c.name}</strong> <span className="mk-muted">{c.ts_code}</span>
                      </>
                    )}
                  </td>
                  <td className="mk-mono">{fmtDate(c.trade_date)}</td>
                  <td className="mk-mono mk-gold">{c.similarity_pct.toFixed(1)}%</td>
                  <td className={`mk-mono ${c.ret_1d_pct >= 0 ? "mk-up" : "mk-down"}`}>{fmtSigned(c.ret_1d_pct, 1)}</td>
                  <td className={`mk-mono ${c.ret_5d_pct >= 0 ? "mk-up" : "mk-down"}`}>{fmtSigned(c.ret_5d_pct, 1)}</td>
                  <td className={`mk-mono ${c.ret_20d_pct >= 0 ? "mk-up" : "mk-down"}`}>{fmtSigned(c.ret_20d_pct, 1)}</td>
                  <td className={`mk-mono ${c.fwd_1d_pct >= 0 ? "mk-up" : "mk-down"}`}>
                    <strong>{fmtSigned(c.fwd_1d_pct, 1)}</strong>
                  </td>
                  <td className={`mk-mono ${c.fwd_3d_pct >= 0 ? "mk-up" : "mk-down"}`}>
                    <strong>{fmtSigned(c.fwd_3d_pct, 1)}</strong>
                  </td>
                  <td className={`mk-mono ${c.fwd_5d_pct >= 0 ? "mk-up" : "mk-down"}`}>
                    <strong>{fmtSigned(c.fwd_5d_pct, 1)}</strong>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      <div className="mk-micro-foot" style={{ marginTop: 8 }}>{data.note}</div>
    </div>
  );
}
