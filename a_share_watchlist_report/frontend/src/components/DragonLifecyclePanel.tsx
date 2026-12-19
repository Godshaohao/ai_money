import { useEffect, useMemo, useState } from "react";
import {
  fetchDragonLifecycle,
  type DivergenceCandidateRow,
  type DragonLifecycleResponse,
  type LaunchCandidateRow
} from "../marketApi";

type Props = {
  dateInput: string;
  onSelectStock: (query: string) => void;
};

function fmtDate(d: number): string {
  const s = String(d);
  return s.length === 8 ? `${s.slice(0, 4)}-${s.slice(4, 6)}-${s.slice(6, 8)}` : s;
}

function fmtSigned(v: number, digits = 1): string {
  return `${v >= 0 ? "+" : ""}${v.toFixed(digits)}%`;
}

export function DragonLifecyclePanel({ dateInput, onSelectStock }: Props) {
  const [data, setData] = useState<DragonLifecycleResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [mode, setMode] = useState<"launch" | "divergence" | "benchmark">("launch");
  const [stageFilter, setStageFilter] = useState<"ALL" | "1B" | "2B" | "3B" | "CHINEXT_20CM">("ALL");
  const [expandedLaunch, setExpandedLaunch] = useState<string | null>(null);
  const [expandedDiv, setExpandedDiv] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    fetchDragonLifecycle(dateInput, 40, 40)
      .then((res) => {
        if (!active) return;
        setData(res);
        if (res.launch_candidates.length > 0) {
          setExpandedLaunch(res.launch_candidates[0].ts_code);
        }
        if (res.divergence_candidates.length > 0) {
          setExpandedDiv(res.divergence_candidates[0].ts_code);
        }
      })
      .catch((e) => {
        if (!active) return;
        setError(e instanceof Error ? e.message : "加载龙头启动与分歧模型失败");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [dateInput]);

  const filteredLaunches = useMemo(() => {
    if (!data) return [];
    if (stageFilter === "ALL") return data.launch_candidates;
    return data.launch_candidates.filter((c) => c.stage_code === stageFilter);
  }, [data, stageFilter]);

  if (loading && !data) {
    return (
      <section className="mk-card">
        <div className="mk-card__head">
          <h2>历史真龙启动 & 分歧识别中心 V2（同层无偏基准 · 14维大环境/身位/监管）</h2>
          <span>纯 Rust + Rayon K-NN 检索中...</span>
        </div>
        <div className="mk-intraday-empty">正在基于 2020–2026 分层历史真龙库执行同层因果匹配...</div>
      </section>
    );
  }

  if (error && !data) {
    return (
      <section className="mk-card">
        <div className="mk-error">龙头识别引擎加载失败：{error}</div>
      </section>
    );
  }

  if (!data) return null;

  const lb = data.launch_benchmark;
  const env = data.market_env;
  const totalLaunchCorpus = lb.true_dragon_count + lb.fake_dragon_count;

  const renderLaunchDetail = (row: LaunchCandidateRow) => {
    const p = row.pillars;
    return (
      <tr key={`${row.ts_code}-detail`} className="mk-dragon-detail-row">
        <td colSpan={10}>
          <div className="mk-dragon-detail">
            {/* 4-Pillar Objective Diagnostic Meters */}
            <div className="mk-pillar-grid">
              <div className="mk-gauge">
                <div className="mk-gauge__top">
                  <span>① 周期与逆势穿越度</span>
                  <strong className="mk-mono">{p.cycle_crossing_score.toFixed(0)}/100</strong>
                </div>
                <div className="mk-gauge__track">
                  <div className="mk-gauge__fill mk-gauge__fill--up" style={{ width: `${p.cycle_crossing_score}%` }} />
                </div>
              </div>
              <div className="mk-gauge">
                <div className="mk-gauge__top">
                  <span>② 空间身位与板块卡位</span>
                  <strong className="mk-mono">{p.space_sector_score.toFixed(0)}/100</strong>
                </div>
                <div className="mk-gauge__track">
                  <div className="mk-gauge__fill mk-gauge__fill--gold" style={{ width: `${p.space_sector_score}%` }} />
                </div>
              </div>
              <div className="mk-gauge">
                <div className="mk-gauge__top">
                  <span>③ 筹码与低价辨识度</span>
                  <strong className="mk-mono">{p.chip_price_score.toFixed(0)}/100</strong>
                </div>
                <div className="mk-gauge__track">
                  <div className="mk-gauge__fill mk-gauge__fill--down" style={{ width: `${p.chip_price_score}%` }} />
                </div>
              </div>
              <div className="mk-gauge">
                <div className="mk-gauge__top">
                  <span>④ 监管严重异动红线余量</span>
                  <strong className={`mk-mono ${p.reg_headroom_boards <= 2 ? "mk-down" : "mk-up"}`}>
                    余 ≈{p.reg_headroom_boards} 板 (10日{fmtSigned(row.ret_10d_pct, 0)})
                  </strong>
                </div>
                <div className="mk-gauge__track">
                  <div
                    className={`mk-gauge__fill ${p.reg_headroom_boards <= 2 ? "mk-gauge__fill--down" : "mk-gauge__fill--gold"}`}
                    style={{ width: `${Math.min(100, (p.reg_headroom_boards / 6) * 100)}%` }}
                  />
                </div>
              </div>
            </div>

            <div className="mk-dragon-tags">
              {row.evidence_tags.map((t, i) => (
                <span key={`e-${i}`} className="mk-pill mk-pill--good">✓ {t}</span>
              ))}
              {row.risk_tags.map((t, i) => (
                <span key={`r-${i}`} className="mk-pill mk-pill--warn">⚠ {t}</span>
              ))}
            </div>

            {/* Honest 40% Non-Price/Volume Event Verification Slot */}
            <div className="mk-dragon-event-slot">
              <strong>待联机核验（占真龙成因约 40%，本地纯量价库不可见）：</strong>
              <span>{row.event_verify_hints.join(" ｜ ")}</span>
            </div>

            <div className="mk-dragon-proto-grid">
              <div className="mk-dragon-proto-box">
                <h5>同层最相似历史真龙原型（仅与历史同为「{row.stage_label}」样本对比）</h5>
                {row.top_true_dragons.length === 0 ? (
                  <div className="mk-muted" style={{ fontSize: 12 }}>暂无高相似同层历史真龙</div>
                ) : (
                  <div className="mk-proto-list">
                    {row.top_true_dragons.map((m) => (
                      <div key={`${m.ts_code}-${m.launch_date}`} className="mk-proto-item mk-mono">
                        <button type="button" className="mk-link" onClick={() => onSelectStock(m.ts_code)}>
                          <strong>{m.name}</strong> <span className="mk-muted">{m.ts_code}</span>
                        </button>
                        <span className="mk-muted">{fmtDate(m.launch_date)} ({m.launch_streak}板)</span>
                        <span className="mk-gold">相似 {m.similarity_pct.toFixed(1)}%</span>
                        <span className="mk-up">后续最高 {m.max_future_streak}板 · 10日冲高 {fmtSigned(m.max_gain_10d_pct)}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="mk-dragon-proto-box">
                <h5>同层 Top 4 最近邻对照（含成功与失败·杜绝幸存者偏差）</h5>
                <div className="mk-proto-list">
                  {row.top_analogs.map((m) => (
                    <div key={`all-${m.ts_code}-${m.launch_date}`} className="mk-proto-item mk-mono">
                      <button type="button" className="mk-link" onClick={() => onSelectStock(m.ts_code)}>
                        <strong>{m.name}</strong>
                      </button>
                      <span className="mk-muted">{fmtDate(m.launch_date)}</span>
                      <span className={`mk-pill ${m.became_true_dragon ? "mk-pill--good" : "mk-pill--info"}`}>
                        {m.became_true_dragon ? `成真龙(${m.max_future_streak}板)` : "止步普通"}
                      </span>
                      <span className={m.fwd_5d_pct >= 0 ? "mk-up" : "mk-down"}>5日 {fmtSigned(m.fwd_5d_pct)}</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </td>
      </tr>
    );
  };

  const renderDivDetail = (row: DivergenceCandidateRow) => (
    <tr key={`${row.ts_code}-div-detail`} className="mk-dragon-detail-row">
      <td colSpan={10}>
        <div className="mk-dragon-detail">
          <div className="mk-dragon-watch-plan">
            <strong>次日竞价/盘口确认计划：</strong>
            <span>{row.next_day_watch_plan}</span>
            <span className="mk-mono mk-muted" style={{ marginLeft: 10 }}>
              (10日涨幅 {fmtSigned(row.ret_10d_pct, 0)} · 距监管严重异动红线余 ≈{row.reg_headroom_boards} 板)
            </span>
          </div>
          <div className="mk-dragon-tags">
            {row.evidence_tags.map((t, i) => (
              <span key={`de-${i}`} className="mk-pill mk-pill--good">✓ {t}</span>
            ))}
            {row.risk_tags.map((t, i) => (
              <span key={`dr-${i}`} className="mk-pill mk-pill--bad">⚠ {t}</span>
            ))}
          </div>
          <div className="mk-dragon-proto-box">
            <h5>历史上最相似的 4 次龙头分歧实证轨迹（含大环境与身位维度）</h5>
            <div className="mk-proto-list">
              {row.top_analogs.map((m) => (
                <div key={`${m.ts_code}-${m.div_date}`} className="mk-proto-item mk-mono">
                  <button type="button" className="mk-link" onClick={() => onSelectStock(m.ts_code)}>
                    <strong>{m.name}</strong> <span className="mk-muted">{m.ts_code}</span>
                  </button>
                  <span className="mk-muted">{fmtDate(m.div_date)} · {m.div_type_cn}({m.peak_streak}板)</span>
                  <span className="mk-gold">相似 {m.similarity_pct.toFixed(1)}%</span>
                  <span className={m.resumed_consensus ? "mk-up" : m.a_kill_drop ? "mk-down" : "mk-muted"}>
                    次日 {fmtSigned(m.fwd_1d_pct)} · 5日冲 {fmtSigned(m.f5_max_pct)} / 杀 {fmtSigned(m.f5_min_pct)}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </td>
    </tr>
  );

  return (
    <section className="mk-card mk-dragon-panel">
      <div className="mk-card__head">
        <div>
          <h2>
            历史真龙启动 & 分歧识别中心
            <span className="mk-badge mk-badge--cyan" style={{ marginLeft: 8 }}>V2.0 同层无偏 · 14维因果</span>
          </h2>
          <p className="mk-muted" style={{ margin: "3px 0 0", fontSize: 12 }}>
            基准日 <strong>{fmtDate(data.as_of_date)}</strong> · 历史库{" "}
            <strong className="mk-mono">{totalLaunchCorpus.toLocaleString()}</strong> 例（同层比同层，彻底消除跨板分母错配）· 耗时{" "}
            <strong className="mk-mono">{data.elapsed_ms} ms</strong>
          </p>
        </div>
        <div className="mk-filters">
          <button
            type="button"
            className={mode === "launch" ? "mk-tab mk-tab--active" : "mk-tab"}
            onClick={() => setMode("launch")}
          >
            潜在龙头启动榜 ({data.launch_candidates.length})
          </button>
          <button
            type="button"
            className={mode === "divergence" ? "mk-tab mk-tab--active" : "mk-tab"}
            onClick={() => setMode("divergence")}
          >
            龙头分歧诊断榜 ({data.divergence_candidates.length})
          </button>
          <button
            type="button"
            className={mode === "benchmark" ? "mk-tab mk-tab--active" : "mk-tab"}
            onClick={() => setMode("benchmark")}
          >
            2020–2026 分层统计基准
          </button>
        </div>
      </div>

      {/* Macro & Sentiment Cycle Environment Context Bar */}
      <div className="mk-dragon-env-bar">
        <div className="mk-dragon-env-chips mk-mono">
          <span className="mk-pill mk-pill--info">周期：{env.cycle_state_cn}</span>
          <span>市场最高身位 <strong>{env.market_max_streak}板</strong></span>
          <span>大盘上涨占比 <strong>{env.market_up_ratio_pct.toFixed(1)}%</strong></span>
          <span>涨停家数 <strong>{env.market_lu_count}</strong></span>
          <span>亏钱效应 <strong>{env.market_loss_effect.toFixed(1)}</strong></span>
        </div>
        <div className="mk-dragon-env-verdict">{env.env_verdict}</div>
      </div>

      {mode === "launch" ? (
        <>
          <div className="mk-alert-filters" style={{ marginBottom: 8 }}>
            {(
              [
                ["ALL", `全部同层 (${data.launch_candidates.length})`],
                ["3B", `三板卡位 (${data.launch_candidates.filter((c) => c.stage_code === "3B").length})`],
                ["2B", `二板确认 (${data.launch_candidates.filter((c) => c.stage_code === "2B").length})`],
                ["1B", `首板潜伏 (${data.launch_candidates.filter((c) => c.stage_code === "1B").length})`],
                ["CHINEXT_20CM", `20cm弹性 (${data.launch_candidates.filter((c) => c.stage_code === "CHINEXT_20CM").length})`]
              ] as const
            ).map(([code, lbl]) => (
              <button
                key={code}
                type="button"
                className={stageFilter === code ? "mk-chip mk-chip--on" : "mk-chip"}
                onClick={() => setStageFilter(code)}
              >
                {lbl}
              </button>
            ))}
          </div>
          <div className="mk-table-wrap">
            {filteredLaunches.length === 0 ? (
              <div className="mk-intraday-empty">当前筛选层级下无符合条件的启动候选股。</div>
            ) : (
              <table className="mk-table">
                <thead>
                  <tr>
                    <th>代码 / 名称</th>
                    <th>同层阶段 / 身位</th>
                    <th>板块(同行涨停)</th>
                    <th>现价 / 流通盘</th>
                    <th>换手 / 60日位</th>
                    <th>同层成龙率(基准)</th>
                    <th>真实同层Lift</th>
                    <th>次日晋级率</th>
                    <th>10日冲高P50</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredLaunches.map((row) => {
                    const isOpen = expandedLaunch === row.ts_code;
                    return [
                      <tr
                        key={row.ts_code}
                        className={`mk-row-click ${isOpen ? "mk-row-active" : ""}`}
                        onClick={() => setExpandedLaunch(isOpen ? null : row.ts_code)}
                      >
                        <td>
                          <button
                            type="button"
                            className="mk-link"
                            onClick={(e) => {
                              e.stopPropagation();
                              onSelectStock(row.ts_code);
                            }}
                          >
                            <strong>{row.name}</strong> <span className="mk-muted">{row.ts_code}</span>
                          </button>
                        </td>
                        <td>
                          <span className={`mk-pill ${row.gap_to_mkt_height <= 0 ? "mk-pill--good" : row.streak_limit_up >= 2 ? "mk-pill--up" : "mk-pill--info"}`}>
                            {row.stage_label}
                            {row.gap_to_mkt_height <= 0 ? "·最高标" : row.gap_to_mkt_height === 1 ? "·次高" : ""}
                          </span>
                        </td>
                        <td>
                          {row.related_board ?? "—"}
                          <span className="mk-muted mk-mono"> ({row.board_lu_count}板{row.is_board_leader ? "·龙1" : ""})</span>
                        </td>
                        <td className="mk-mono">
                          <span className={row.close < 10 ? "mk-gold" : ""}>{row.close.toFixed(2)}元</span>{" "}
                          <span className="mk-muted">/ {row.float_mv_yi.toFixed(0)}亿</span>
                        </td>
                        <td className="mk-mono">
                          <span className={row.turnover_rate > 25 ? "mk-down" : ""}>{row.turnover_rate.toFixed(1)}%</span>{" "}
                          <span className="mk-muted">/ {row.pos_60d_pct.toFixed(0)}%</span>
                        </td>
                        <td className="mk-mono">
                          <strong className={row.lift_vs_base >= 1.5 ? "mk-up" : ""}>
                            {row.dragon_gene_prob_pct.toFixed(1)}%
                          </strong>{" "}
                          <span className="mk-muted">({row.stage_base_rate_pct.toFixed(1)}%)</span>
                        </td>
                        <td className="mk-mono">
                          <span className={`mk-pill ${row.lift_vs_base >= 1.6 ? "mk-pill--good" : row.lift_vs_base >= 1.2 ? "mk-pill--warn" : "mk-pill--info"}`}>
                            {row.lift_vs_base.toFixed(2)}x
                          </span>
                        </td>
                        <td className="mk-mono">{row.next_board_promote_prob_pct.toFixed(1)}%</td>
                        <td className="mk-mono mk-up">{fmtSigned(row.expected_10d_peak_p50_pct)}</td>
                        <td>
                          <span className="mk-muted" style={{ fontSize: 11 }}>
                            {isOpen ? "收起 ▲" : "四维画像 ▼"}
                          </span>
                        </td>
                      </tr>,
                      isOpen ? renderLaunchDetail(row) : null
                    ];
                  })}
                </tbody>
              </table>
            )}
          </div>
        </>
      ) : null}

      {mode === "divergence" ? (
        <div className="mk-table-wrap">
          {data.divergence_candidates.length === 0 ? (
            <div className="mk-intraday-empty">当日无符合条件的高标换手分歧、炸板分歧或连板首阴标的。</div>
          ) : (
            <table className="mk-table">
              <thead>
                <tr>
                  <th>代码 / 名称</th>
                  <th>分歧类型</th>
                  <th>综合诊断</th>
                  <th>峰值高度 / 身位差</th>
                  <th>换手 / 监管余量</th>
                  <th>转一致概率(≥+12%)</th>
                  <th>A杀风险(≤-12%)</th>
                  <th>同类次日中位</th>
                  <th>同类5日冲高/下杀</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                {data.divergence_candidates.map((row) => {
                  const isOpen = expandedDiv === row.ts_code;
                  const vTone =
                    row.verdict === "HEALTHY_DIVERGENCE"
                      ? "good"
                      : row.verdict === "DISTRIBUTION_TOP"
                        ? "bad"
                        : "warn";
                  return [
                    <tr
                      key={row.ts_code}
                      className={`mk-row-click ${isOpen ? "mk-row-active" : ""}`}
                      onClick={() => setExpandedDiv(isOpen ? null : row.ts_code)}
                    >
                      <td>
                        <button
                          type="button"
                          className="mk-link"
                          onClick={(e) => {
                            e.stopPropagation();
                            onSelectStock(row.ts_code);
                          }}
                        >
                          <strong>{row.name}</strong> <span className="mk-muted">{row.ts_code}</span>
                        </button>
                      </td>
                      <td><span className="mk-pill">{row.div_type_cn}</span></td>
                      <td><span className={`mk-pill mk-pill--${vTone}`}>{row.verdict_cn}</span></td>
                      <td className="mk-mono">
                        {row.peak_streak}板{" "}
                        <span className="mk-muted">
                          ({row.gap_to_mkt_height <= 0 ? "最高标" : `低${row.gap_to_mkt_height}板`})
                        </span>
                      </td>
                      <td className="mk-mono">
                        <span className={row.turnover_rate > 25 ? "mk-down" : ""}>{row.turnover_rate.toFixed(1)}%</span>{" "}
                        <span className={row.reg_headroom_boards <= 2 ? "mk-down" : "mk-muted"}>
                          / 余{row.reg_headroom_boards}板
                        </span>
                      </td>
                      <td className="mk-mono">
                        <strong className={row.consensus_resume_prob_pct >= 28 ? "mk-up" : ""}>
                          {row.consensus_resume_prob_pct.toFixed(1)}%
                        </strong>
                      </td>
                      <td className="mk-mono">
                        <strong className={row.a_kill_top_prob_pct >= 40 ? "mk-down" : "mk-muted"}>
                          {row.a_kill_top_prob_pct.toFixed(1)}%
                        </strong>
                      </td>
                      <td className={`mk-mono ${row.fwd_1d_median_pct >= 0 ? "mk-up" : "mk-down"}`}>
                        {fmtSigned(row.fwd_1d_median_pct, 2)}
                      </td>
                      <td className="mk-mono">
                        <span className="mk-up">{fmtSigned(row.f5_max_median_pct)}</span> /{" "}
                        <span className="mk-down">{fmtSigned(row.f5_min_median_pct)}</span>
                      </td>
                      <td>
                        <span className="mk-muted" style={{ fontSize: 11 }}>
                          {isOpen ? "收起 ▲" : "竞价计划 ▼"}
                        </span>
                      </td>
                    </tr>,
                    isOpen ? renderDivDetail(row) : null
                  ];
                })}
              </tbody>
            </table>
          )}
        </div>
      ) : null}

      {mode === "benchmark" ? (
        <div className="mk-dragon-bench-wrap">
          <div className="mk-table-wrap">
            <table className="mk-table mk-table--compact">
              <thead>
                <tr>
                  <th>启动层级（同层无偏基准）</th>
                  <th>真龙增量定义</th>
                  <th>2020–2026样本数</th>
                  <th>同层基准成龙率</th>
                  <th>同层次日晋级率</th>
                  <th>5日中位收益</th>
                  <th>真龙 vs 普通中位股价</th>
                  <th>真龙 vs 普通60日位</th>
                </tr>
              </thead>
              <tbody>
                {(lb.by_stage ?? []).map((st) => (
                  <tr key={st.stage_code}>
                    <td><strong>{st.stage_label}</strong> <span className="mk-muted">{st.stage_code}</span></td>
                    <td className="mk-muted">{st.target_desc}</td>
                    <td className="mk-mono">{st.total_count.toLocaleString()}</td>
                    <td className="mk-mono mk-up"><strong>{st.base_dragon_rate_pct.toFixed(2)}%</strong></td>
                    <td className="mk-mono">{st.base_promote_rate_pct.toFixed(1)}%</td>
                    <td className={`mk-mono ${st.med_fwd5d_pct >= 0 ? "mk-up" : "mk-down"}`}>{fmtSigned(st.med_fwd5d_pct, 2)}</td>
                    <td className="mk-mono">
                      <span className="mk-gold">{st.true_med_price.toFixed(1)}元</span> vs {st.fake_med_price.toFixed(1)}元
                    </td>
                    <td className="mk-mono">
                      <span className="mk-up">{st.true_med_pos60_pct.toFixed(1)}%</span> vs {st.fake_med_pos60_pct.toFixed(1)}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="mk-table-wrap" style={{ marginTop: 10 }}>
            <table className="mk-table mk-table--compact">
              <thead>
                <tr>
                  <th>历史龙头分歧类型 (2020–2026)</th>
                  <th>样本数</th>
                  <th>5日转一致再涨≥+12%概率</th>
                  <th>5日A杀回撤≤-12%概率</th>
                  <th>次日收益中位数</th>
                  <th>5日最高涨幅中位</th>
                  <th>5日最大回撤中位</th>
                </tr>
              </thead>
              <tbody>
                {data.divergence_benchmarks.map((b) => (
                  <tr key={b.div_type}>
                    <td><strong>{b.div_type_cn}</strong></td>
                    <td className="mk-mono">{b.sample_count.toLocaleString()}</td>
                    <td className="mk-mono mk-up"><strong>{b.resume_consensus_pct.toFixed(1)}%</strong></td>
                    <td className="mk-mono mk-down"><strong>{b.a_kill_pct.toFixed(1)}%</strong></td>
                    <td className={`mk-mono ${b.med_fwd1d_pct >= 0 ? "mk-up" : "mk-down"}`}>{fmtSigned(b.med_fwd1d_pct, 2)}</td>
                    <td className="mk-mono mk-up">{fmtSigned(b.med_f5_max_pct, 2)}</td>
                    <td className="mk-mono mk-down">{fmtSigned(b.med_f5_min_pct, 2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}

      <div className="mk-micro-foot" style={{ marginTop: 8 }}>{data.note}</div>
    </section>
  );
}
