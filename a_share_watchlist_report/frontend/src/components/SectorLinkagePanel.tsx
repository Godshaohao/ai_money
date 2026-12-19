import { useCallback, useEffect, useState } from "react";
import { fetchSectorLinkage, type AbsorptionPoint, type LinkageResponse } from "../marketApi";

function corrCellBg(c: number): string {
  if (c >= 0.85) return "rgba(229, 109, 103, 0.72)";
  if (c >= 0.65) return "rgba(229, 109, 103, 0.45)";
  if (c >= 0.40) return "rgba(229, 109, 103, 0.22)";
  if (c <= -0.35) return "rgba(56, 189, 248, 0.55)";
  if (c <= -0.15) return "rgba(56, 189, 248, 0.25)";
  return "rgba(120, 145, 138, 0.08)";
}

function AbsorptionSvg({ series }: { series: AbsorptionPoint[] }) {
  if (series.length < 3) return null;
  const w = 720;
  const h = 152;
  const padL = 44;
  const padR = 44;
  const padT = 14;
  const padB = 22;
  const iw = w - padL - padR;
  const ih = h - padT - padB;

  const ars = series.map((p) => p.absorption_ratio * 100);
  const corrs = series.map((p) => p.avg_pairwise_corr * 100);
  const minY = Math.max(0, Math.min(...ars, ...corrs) - 5);
  const maxY = Math.min(100, Math.max(85, ...ars) + 4);
  const span = Math.max(10, maxY - minY);

  const xAt = (i: number) => padL + (i / Math.max(1, series.length - 1)) * iw;
  const yAt = (v: number) => padT + ((maxY - v) / span) * ih;

  const arLine = series.map((p, i) => `${xAt(i).toFixed(1)},${yAt(p.absorption_ratio * 100).toFixed(1)}`).join(" ");
  const corrLine = series.map((p, i) => `${xAt(i).toFixed(1)},${yAt(p.avg_pairwise_corr * 100).toFixed(1)}`).join(" ");
  const step = Math.max(1, Math.floor(series.length / 5));

  return (
    <div className="mk-chart-wrap">
      <svg viewBox={`0 0 ${w} ${h}`} className="mk-svg-chart" role="img" aria-label="全市场板块PCA吸收比例与均相关系数趋势">
        <rect x={padL} y={padT} width={iw} height={ih} fill="#0e1615" stroke="#22322d" rx={4} />
        {[minY, (minY + maxY) / 2, maxY].map((v, idx) => (
          <g key={idx}>
            <line x1={padL} x2={w - padR} y1={yAt(v)} y2={yAt(v)} stroke="#1c2a26" strokeDasharray="3 3" />
            <text x={padL - 5} y={yAt(v) + 3.5} textAnchor="end" fontSize="9.5" fill="#9fb5ad" className="mk-mono">
              {v.toFixed(0)}%
            </text>
          </g>
        ))}
        {80 >= minY && 80 <= maxY ? (
          <line x1={padL} x2={w - padR} y1={yAt(80)} y2={yAt(80)} stroke="rgba(229, 109, 103, 0.55)" strokeDasharray="5 3" />
        ) : null}
        <polyline fill="none" stroke="#f0b949" strokeWidth="2" points={arLine} />
        <polyline fill="none" stroke="#43bfc1" strokeWidth="1.5" strokeDasharray="4 2" points={corrLine} />
        {series.map((p, i) =>
          i === 0 || i === series.length - 1 || i % step === 0 ? (
            <text key={p.trade_date} x={xAt(i)} y={h - 5} textAnchor="middle" fontSize="9.5" fill="#829890" className="mk-mono">
              {String(p.trade_date).slice(4, 8)}
            </text>
          ) : null
        )}
      </svg>
      <div className="mk-chart-legend">
        <span><i className="dot dot--amber" /> PCA 吸收比例 AR（前20%主成分方差占比 · 高于80%为极端齐涨齐跌/抱团警戒）</span>
        <span><i className="dot dot--blue" /> 板块平均两两相关系数</span>
      </div>
    </div>
  );
}

export function SectorLinkagePanel({ onSelectStock }: { onSelectStock: (query: string) => void }) {
  const [boardType, setBoardType] = useState<"industry" | "concept">("industry");
  const [windowDays, setWindowDays] = useState<number>(20);
  const [data, setData] = useState<LinkageResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchSectorLinkage(boardType, windowDays);
      setData(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, [boardType, windowDays]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="mk-stack">
      <section className="mk-panel">
        <div className="mk-panel__head">
          <div>
            <h2>板块联动指数、PCA 吸收率与相关性热力矩阵（纯 Rust 实时计算）</h2>
            <p className="mk-muted">
              量化全市场行业抱团/齐跌系统性风险（Absorption Ratio）、主线共振簇、跷跷板资金互抽组、板块内部凝聚度与领先先锋龙（Lead-Lag）。
            </p>
          </div>
          <div className="mk-mini-toggles">
            <button
              type="button"
              className={boardType === "industry" ? "mk-chip mk-chip--on" : "mk-chip"}
              onClick={() => setBoardType("industry")}
            >
              行业板块
            </button>
            <button
              type="button"
              className={boardType === "concept" ? "mk-chip mk-chip--on" : "mk-chip"}
              onClick={() => setBoardType("concept")}
            >
              概念题材
            </button>
            {[20, 40, 60].map((w) => (
              <button
                key={w}
                type="button"
                className={windowDays === w ? "mk-chip mk-chip--on" : "mk-chip"}
                onClick={() => setWindowDays(w)}
              >
                {w}日窗
              </button>
            ))}
          </div>
        </div>

        {error ? <div className="mk-error">{error}</div> : null}
        {loading && !data ? <div className="mk-strat-empty">正在用 Rust 雅可比求解器计算板块联动矩阵与 PCA 吸收率...</div> : null}

        {data ? (
          <>
            <div className="mk-kpi-grid">
              <div className="mk-kpi">
                <span>PCA 吸收比例 (AR)</span>
                <strong className={`mk-mono ${data.ar_current >= 0.8 ? "mk-down" : "mk-gold"}`}>
                  {(data.ar_current * 100).toFixed(1)}%
                </strong>
                <small>20日均值 {(data.ar_ma20 * 100).toFixed(1)}% · Z={data.ar_zscore >= 0 ? "+" : ""}{data.ar_zscore.toFixed(2)}σ</small>
              </div>
              <div className="mk-kpi">
                <span>全市场行业均相关系数</span>
                <strong className="mk-mono">{data.avg_corr_current.toFixed(3)}</strong>
                <small>Top30 活跃行业两两滚动相关</small>
              </div>
              <div className="mk-kpi">
                <span>当前联动状态判定</span>
                <strong style={{ fontSize: "14px" }}>{data.ar_regime}</strong>
                <small>计算耗时 {data.elapsed_ms}ms · 截至 {data.as_of_date}</small>
              </div>
              <div className="mk-kpi">
                <span>共振簇 / 跷跷板配对</span>
                <strong className="mk-mono">
                  <span className="mk-up">{data.resonance_pairs.length}</span> /{" "}
                  <span className="mk-down">{data.seesaw_pairs.length}</span>
                </strong>
                <small>正相关≥0.72 · 负相关≤-0.15</small>
              </div>
            </div>

            <AbsorptionSvg series={data.ar_series} />

            {/* Cross-Sector Correlation Heatmap Matrix */}
            {data.matrix_boards.length > 0 ? (
              <div className="mk-linkage-sec">
                <h4>Top {data.matrix_boards.length} 活跃{boardType === "industry" ? "行业" : "概念"} · {data.window_days}日收益率联动热力矩阵</h4>
                <div className="mk-heatmap-wrap">
                  <table className="mk-heatmap-table mk-mono">
                    <thead>
                      <tr>
                        <th>板块</th>
                        {data.matrix_boards.map((b) => (
                          <th key={b.board_id} title={`${b.name} (5日 ${b.ret_5d_pct}%)`}>
                            {b.name.slice(0, 3)}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {data.matrix_boards.map((rb, i) => (
                        <tr key={rb.board_id}>
                          <td className="mk-heatmap-label" title={`${rb.name} | 5日 ${rb.ret_5d_pct}% | 20日 ${rb.ret_20d_pct}%`}>
                            {rb.name.slice(0, 6)}
                          </td>
                          {data.matrix_values[i].map((c, j) => (
                            <td
                              key={j}
                              style={{ background: i === j ? "#1a2825" : corrCellBg(c) }}
                              title={`${rb.name} ↔ ${data.matrix_boards[j].name}: 相关系数 ${c.toFixed(3)}`}
                            >
                              {i === j ? "—" : c.toFixed(2)}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            ) : null}

            {/* Resonance & Seesaw Pair Cards */}
            <div className="mk-two-col">
              <div className="mk-pair-box">
                <h4>强共振主线配对（同涨同跌 · Corr ≥ 0.72）</h4>
                {data.resonance_pairs.length > 0 ? (
                  <div className="mk-pair-list">
                    {data.resonance_pairs.map((p, idx) => (
                      <div key={idx} className="mk-pair-row">
                        <span>{p.board_a_name} ↔ {p.board_b_name}</span>
                        <strong className="mk-mono mk-up">+{p.corr.toFixed(3)}</strong>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="mk-muted">当前窗口无 ≥0.72 极强共振配对。</div>
                )}
              </div>

              <div className="mk-pair-box">
                <h4>跷跷板资金互抽组（负相关对冲 · Corr ≤ -0.15）</h4>
                {data.seesaw_pairs.length > 0 ? (
                  <div className="mk-pair-list">
                    {data.seesaw_pairs.map((p, idx) => (
                      <div key={idx} className="mk-pair-row">
                        <span>{p.board_a_name} ⇄ {p.board_b_name}</span>
                        <strong className="mk-mono mk-down">{p.corr.toFixed(3)}</strong>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="mk-muted">当前窗口无显著负相关跷跷板配对（全市场趋向同向波动）。</div>
                )}
              </div>
            </div>

            {/* Intra-Sector Cohesion & Pioneer Lead-Lag Table */}
            {data.cohesion_ranking.length > 0 ? (
              <div className="mk-linkage-sec">
                <h4>板块内部联动凝聚度排名与领先先锋龙（Lead-Lag）</h4>
                <div className="mk-table-wrap">
                  <table className="mk-table">
                    <thead>
                      <tr>
                        <th>板块名称</th>
                        <th>有效成分股</th>
                        <th>内部凝聚度 (0-100)</th>
                        <th>12日同向率</th>
                        <th>平均成员相关</th>
                        <th>板块5日涨幅</th>
                        <th>领先先锋龙 (Lead-Lag)</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.cohesion_ranking.map((row) => (
                        <tr key={row.board_id}>
                          <td><strong>{row.name}</strong> <span className="mk-mono mk-muted">{row.board_id}</span></td>
                          <td className="mk-mono">{row.member_count}</td>
                          <td className="mk-mono">
                            <div className="mk-coh-bar-wrap">
                              <div className="mk-coh-bar" style={{ width: `${row.cohesion_score}%` }} />
                              <strong>{row.cohesion_score.toFixed(1)}</strong>
                            </div>
                          </td>
                          <td className="mk-mono">{row.same_dir_ratio_pct.toFixed(1)}%</td>
                          <td className="mk-mono">{row.avg_member_corr.toFixed(3)}</td>
                          <td className={`mk-mono ${row.board_ret_5d_pct >= 0 ? "mk-up" : "mk-down"}`}>
                            {row.board_ret_5d_pct >= 0 ? "+" : ""}
                            {row.board_ret_5d_pct.toFixed(2)}%
                          </td>
                          <td>
                            {row.pioneer_ts_code ? (
                              <button
                                type="button"
                                className="mk-chip mk-chip--on"
                                onClick={() => onSelectStock(row.pioneer_ts_code!)}
                                title={`点击查看 ${row.pioneer_name} 详情与领先滞后归因`}
                              >
                                {row.pioneer_name} (LL {row.pioneer_lead_lag != null && row.pioneer_lead_lag >= 0 ? "+" : ""}
                                {row.pioneer_lead_lag?.toFixed(2)})
                              </button>
                            ) : (
                              "—"
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            ) : null}

            <div className="mk-micro-foot">{data.note}</div>
          </>
        ) : null}
      </section>
    </div>
  );
}
