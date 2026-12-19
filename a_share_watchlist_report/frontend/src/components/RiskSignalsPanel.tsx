import { useCallback, useEffect, useState } from "react";
import { fetchRiskSignals, type MarginHistoryPoint, type RiskSignalsResponse } from "../marketApi";

function fmtDate(d: number | null | undefined): string {
  if (!d) return "—";
  const s = String(d);
  return s.length === 8 ? `${s.slice(0, 4)}-${s.slice(4, 6)}-${s.slice(6, 8)}` : s;
}

function MarginTrendSvg({ series }: { series: MarginHistoryPoint[] }) {
  if (series.length < 3) return null;
  const w = 720;
  const h = 156;
  const padL = 54;
  const padR = 46;
  const padT = 14;
  const padB = 24;
  const iw = w - padL - padR;
  const ih = h - padT - padB;

  const bals = series.map((p) => p.margin_balance_yi);
  const minB = Math.min(...bals) * 0.995;
  const maxB = Math.max(...bals) * 1.005;
  const spanB = Math.max(1, maxB - minB);

  const maints = series.map((p) => p.avg_maintenance_ratio).filter((v): v is number => v != null);
  const minM = maints.length ? Math.min(220, ...maints) - 5 : 210;
  const maxM = maints.length ? Math.max(270, ...maints) + 5 : 290;
  const spanM = Math.max(10, maxM - minM);

  const xAt = (i: number) => padL + (i / Math.max(1, series.length - 1)) * iw;
  const yBal = (v: number) => padT + ((maxB - v) / spanB) * ih;
  const yMaint = (v: number) => padT + ((maxM - v) / spanM) * ih;

  const balLine = series.map((p, i) => `${xAt(i).toFixed(1)},${yBal(p.margin_balance_yi).toFixed(1)}`).join(" ");
  const maintPts = series
    .map((p, i) => (p.avg_maintenance_ratio != null ? `${xAt(i).toFixed(1)},${yMaint(p.avg_maintenance_ratio).toFixed(1)}` : null))
    .filter((x): x is string => x != null)
    .join(" ");

  const stepLabel = Math.max(1, Math.floor(series.length / 5));

  return (
    <div className="mk-chart-wrap">
      <svg viewBox={`0 0 ${w} ${h}`} className="mk-svg-chart" role="img" aria-label="近60日两融余额与平均维持担保比例趋势">
        <rect x={padL} y={padT} width={iw} height={ih} fill="#0e1615" stroke="#22322d" rx={4} />
        {[0, 0.5, 1].map((r) => {
          const y = padT + r * ih;
          const bVal = maxB - r * spanB;
          const mVal = maxM - r * spanM;
          return (
            <g key={r}>
              <line x1={padL} x2={w - padR} y1={y} y2={y} stroke="#1c2a26" strokeDasharray="3 3" />
              <text x={padL - 5} y={y + 3.5} textAnchor="end" fontSize="9.5" fill="#7dd3fc" className="mk-mono">
                {(bVal / 10000).toFixed(2)}万亿
              </text>
              <text x={w - padR + 5} y={y + 3.5} textAnchor="start" fontSize="9.5" fill="#f0b949" className="mk-mono">
                {mVal.toFixed(0)}%
              </text>
            </g>
          );
        })}
        {/* 235% Collateral Warning Line */}
        {235 >= minM && 235 <= maxM ? (
          <line
            x1={padL}
            x2={w - padR}
            y1={yMaint(235)}
            y2={yMaint(235)}
            stroke="rgba(229, 109, 103, 0.55)"
            strokeDasharray="5 3"
            strokeWidth="1"
          />
        ) : null}
        <polyline fill="none" stroke="#38bdf8" strokeWidth="1.9" points={balLine} />
        {maintPts ? <polyline fill="none" stroke="#f0b949" strokeWidth="1.5" strokeDasharray="4 2" points={maintPts} /> : null}
        {series.map((p, i) =>
          i === 0 || i === series.length - 1 || i % stepLabel === 0 ? (
            <text key={p.trade_date} x={xAt(i)} y={h - 6} textAnchor="middle" fontSize="9.5" fill="#829890" className="mk-mono">
              {String(p.trade_date).slice(4, 8)}
            </text>
          ) : null
        )}
      </svg>
      <div className="mk-chart-legend">
        <span><i className="dot dot--blue" /> 全市场融资余额（左轴）</span>
        <span><i className="dot dot--amber" /> 官方平均维持担保比例（右轴 · 红虚线=235%警戒带）</span>
      </div>
    </div>
  );
}

export function RiskSignalsPanel({ onSelectStock }: { onSelectStock: (query: string) => void }) {
  const [data, setData] = useState<RiskSignalsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [stockTab, setStockTab] = useState<"trap" | "crowded">("trap");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchRiskSignals();
      setData(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const mm = data?.margin_market ?? null;
  const rows = stockTab === "trap" ? data?.margin_trap_stocks ?? [] : data?.margin_crowded_stocks ?? [];

  return (
    <div className="mk-stack">
      {/* Section 1: Major Market Warning Center */}
      <section className="mk-panel">
        <div className="mk-panel__head">
          <div>
            <h2>全市场重大信号与风控预警中心</h2>
            <p className="mk-muted">
              融合大盘指数-广度背离、官方中证金融两融维持担保比例、板块 PCA 系统性吸收率（AR）与短线亏钱效应，实时输出四级风险警报。
            </p>
          </div>
          <div className="mk-radar-actions">
            {data ? (
              <span className="mk-mono mk-muted">
                基准日 {fmtDate(data.as_of_date)} · {data.elapsed_ms}ms
              </span>
            ) : null}
            <button type="button" className="mk-btn" onClick={() => void load()} disabled={loading}>
              {loading ? "扫描中..." : "刷新预警"}
            </button>
          </div>
        </div>

        {error ? <div className="mk-error">{error}</div> : null}

        {data ? (
          data.major_signals.length > 0 ? (
            <div className="mk-risk-grid">
              {data.major_signals.map((sig) => (
                <article key={sig.code} className={`mk-risk-card mk-risk-card--${sig.severity}`}>
                  <div className="mk-risk-card__top">
                    <span className={`mk-pill mk-pill--${sig.severity === "critical" ? "bad" : sig.severity === "warn" ? "warn" : sig.severity === "good" ? "good" : "info"}`}>
                      {sig.category === "MARGIN"
                        ? "两融预警"
                        : sig.category === "DIVERGENCE"
                          ? "背离预警"
                          : sig.category === "LINKAGE"
                            ? "联动预警"
                            : sig.category === "SENTIMENT"
                              ? "情绪预警"
                              : "量能预警"}
                    </span>
                    <span className="mk-mono mk-risk-card__badge">{sig.metric_badge}</span>
                  </div>
                  <h4>{sig.title}</h4>
                  <p>{sig.detail}</p>
                </article>
              ))}
            </div>
          ) : (
            <div className="mk-strat-empty">当前全市场未触发重大级别风险警告，结构平稳。</div>
          )
        ) : null}
      </section>

      {/* Section 2: Market Margin Financing Telemetry */}
      {mm ? (
        <section className="mk-panel">
          <div className="mk-panel__head">
            <div>
              <h3>全市场融资盘与杠杆安全垫监控（截至 {fmtDate(mm.as_of_date)}）</h3>
              <p className="mk-muted">数据源：中证金融官方全市场两融日频数据（3,452 交易日历史基线）</p>
            </div>
            <span className="mk-pill mk-pill--info">{mm.leverage_regime}</span>
          </div>

          <div className="mk-kpi-grid">
            <div className="mk-kpi">
              <span>全市场融资余额</span>
              <strong className="mk-mono">{mm.margin_balance_yi.toLocaleString()}亿</strong>
              <small>
                1日 {mm.margin_balance_chg_1d_yi != null ? `${mm.margin_balance_chg_1d_yi >= 0 ? "+" : ""}${mm.margin_balance_chg_1d_yi.toFixed(1)}亿` : "—"} ·
                5日 {mm.margin_balance_chg_5d_yi != null ? `${mm.margin_balance_chg_5d_yi >= 0 ? "+" : ""}${mm.margin_balance_chg_5d_yi.toFixed(1)}亿` : "—"}
              </small>
            </div>
            <div className="mk-kpi">
              <span>官方平均维持担保比例</span>
              <strong className={`mk-mono ${(mm.avg_maintenance_ratio ?? 250) < 235 ? "mk-down" : "mk-up"}`}>
                {mm.avg_maintenance_ratio != null ? `${mm.avg_maintenance_ratio.toFixed(2)}%` : "—"}
              </strong>
              <small>低于 235% 收窄 · 低于 215% 防强平踩踏</small>
            </div>
            <div className="mk-kpi">
              <span>融资买入额 / 占成交比</span>
              <strong className="mk-mono">
                {mm.margin_buy_yi.toFixed(1)}亿{" "}
                <span className={(mm.margin_buy_share_pct ?? 0) >= 10 ? "mk-gold" : "mk-muted"}>
                  ({mm.margin_buy_share_pct != null ? `${mm.margin_buy_share_pct.toFixed(2)}%` : "—"})
                </span>
              </strong>
              <small>融券余额 {mm.short_balance_yi.toFixed(1)}亿 · 负债户 {mm.debt_investor_wan?.toFixed(1) ?? "—"}万</small>
            </div>
            <div className="mk-kpi">
              <span>杠杆拥挤 Z-Score / 1年分位</span>
              <strong className={`mk-mono ${(mm.margin_zscore_60d ?? 0) >= 1.8 ? "mk-gold" : ""}`}>
                {mm.margin_zscore_60d != null ? `${mm.margin_zscore_60d >= 0 ? "+" : ""}${mm.margin_zscore_60d.toFixed(2)}σ` : "—"}
              </strong>
              <small>
                250日分位 {mm.margin_pct_rank_250d != null ? `${mm.margin_pct_rank_250d.toFixed(1)}%` : "—"}
                {data?.ar_current != null ? ` · PCA吸收率 ${(data.ar_current * 100).toFixed(1)}%` : ""}
              </small>
            </div>
          </div>

          <MarginTrendSvg series={mm.series} />
        </section>
      ) : null}

      {/* Section 3: Individual Stock Margin Trap & Crowding Risk Tables */}
      {data ? (
        <section className="mk-panel">
          <div className="mk-panel__head">
            <div>
              <h3>个股融资盘风险预警榜（点击直达 Alpha/Beta + 筹码 + 两融详情）</h3>
              <p className="mk-muted">
                「融资逆势被套踩踏榜」筛选近 5 日融资余额逆势净增加但股价大跌的潜在多杀多风险标的（官方 T+1 沪深两融明细）。
              </p>
            </div>
            <div className="mk-mini-toggles">
              <button
                type="button"
                className={stockTab === "trap" ? "mk-chip mk-chip--on" : "mk-chip"}
                onClick={() => setStockTab("trap")}
              >
                融资逆势深套踩踏榜 ({data.margin_trap_stocks.length})
              </button>
              <button
                type="button"
                className={stockTab === "crowded" ? "mk-chip mk-chip--on" : "mk-chip"}
                onClick={() => setStockTab("crowded")}
              >
                高杠杆拥挤度 Top ({data.margin_crowded_stocks.length})
              </button>
            </div>
          </div>

          <div className="mk-table-wrap">
            <table className="mk-table">
              <thead>
                <tr>
                  <th>股票</th>
                  <th>最新收盘</th>
                  <th>5日涨幅</th>
                  <th>20日涨幅</th>
                  <th>融资余额(亿)</th>
                  <th>5日融资净变</th>
                  <th>融资占流通市值</th>
                  <th>融资买入占成交</th>
                  <th>两融日期</th>
                  <th>风险标注</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.ts_code} className="mk-row-click" onClick={() => onSelectStock(r.ts_code)}>
                    <td>
                      <strong>{r.name}</strong> <span className="mk-mono mk-muted">{r.symbol}</span>
                    </td>
                    <td className="mk-mono">{r.close.toFixed(2)}</td>
                    <td className={`mk-mono ${r.ret_5d_pct >= 0 ? "mk-up" : "mk-down"}`}>
                      {r.ret_5d_pct >= 0 ? "+" : ""}
                      {r.ret_5d_pct.toFixed(2)}%
                    </td>
                    <td className={`mk-mono ${(r.ret_20d_pct ?? 0) >= 0 ? "mk-up" : "mk-down"}`}>
                      {r.ret_20d_pct != null ? `${r.ret_20d_pct >= 0 ? "+" : ""}${r.ret_20d_pct.toFixed(1)}%` : "—"}
                    </td>
                    <td className="mk-mono">{r.margin_balance_yi.toFixed(2)}亿</td>
                    <td className={`mk-mono ${r.margin_net_buy_5d_yi >= 0 ? "mk-up" : "mk-down"}`}>
                      {r.margin_net_buy_5d_yi >= 0 ? "+" : ""}
                      {r.margin_net_buy_5d_yi.toFixed(2)}亿
                    </td>
                    <td className={`mk-mono ${(r.margin_to_float_mv_pct ?? 0) >= 8 ? "mk-gold" : ""}`}>
                      {r.margin_to_float_mv_pct != null ? `${r.margin_to_float_mv_pct.toFixed(2)}%` : "—"}
                    </td>
                    <td className="mk-mono">
                      {r.margin_buy_to_amount_pct != null ? `${r.margin_buy_to_amount_pct.toFixed(1)}%` : "—"}
                    </td>
                    <td className="mk-mono mk-muted">{fmtDate(r.margin_date)}</td>
                    <td>
                      <span className={`mk-pill ${r.below_ma20 && r.ret_5d_pct <= -7 ? "mk-pill--bad" : "mk-pill--warn"}`}>
                        {r.risk_tag}
                      </span>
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
