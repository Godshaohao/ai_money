import { useEffect, useRef } from "react";
import { X } from "lucide-react";
import type { SecurityDetail, StockAnalysis, StockChart, StockResearch, StrategyDetail } from "../types";
import { formatAmount, strategyFactors, valueText } from "../utils/format";
import { commandModules } from "../workbench";
import { PriceFreshnessPanel } from "./PriceFreshnessPanel";
import { ResearchReportPanel } from "./ResearchReportPanel";
import { ScoreBreakdownChart } from "./ScoreBreakdownChart";
import { StockPriceChart } from "./StockPriceChart";

type ReviewDossierProps = {
  securityDetail: SecurityDetail | null;
  stockAnalysis: StockAnalysis | null;
  stockChart: StockChart | null;
  stockResearch: StockResearch | null;
  strategyDetail: StrategyDetail | null;
  loading: { symbol: string; label: string } | null;
  onClose: () => void;
};

export function ReviewDossier({
  securityDetail,
  stockAnalysis,
  stockChart,
  stockResearch,
  strategyDetail,
  loading,
  onClose
}: ReviewDossierProps) {
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const openerRef = useRef<HTMLElement | null>(null);
  const isOpen = Boolean(securityDetail || stockAnalysis || strategyDetail || loading);

  useEffect(() => {
    if (!isOpen) return;

    openerRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    closeButtonRef.current?.focus();
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKeyDown);

    return () => {
      window.removeEventListener("keydown", handleKeyDown);
      openerRef.current?.focus();
    };
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  return (
    <aside className="detail-panel review-dossier" role="dialog" aria-modal="true" aria-label="个股复盘档案">
      <button
        ref={closeButtonRef}
        type="button"
        className="detail-close"
        onClick={onClose}
        aria-label="关闭个股复盘档案"
      >
        <X size={16} />
      </button>

      {loading ? (
        <section className="dossier-loading" aria-live="polite">
          <p className="eyebrow">{loading.label}</p>
          <h2>{loading.symbol}</h2>
          <div className="dossier-loading__line" />
          <div className="dossier-loading__line dossier-loading__line--short" />
          <p>正在加载{loading.label}</p>
        </section>
      ) : null}

      {securityDetail && !loading ? (
        <>
          <p className="eyebrow">个股证据</p>
          <h2>{securityDetail.symbol} {securityDetail.name}</h2>
          <div className="detail-score">
            <span>{securityDetail.latest_review_label || "暂无复核标签"}</span>
            <strong>{securityDetail.latest_review_score || "-"}</strong>
          </div>
          <p className="detail-flags">{securityDetail.risk_flags || "未记录风险标签"}</p>
          {Object.entries(securityDetail.sections).map(([name, rows]) => (
            <section key={name} className="detail-section">
              <h3>{commandModules.find((section) => section.key === name)?.label ?? name}</h3>
              {rows.slice(0, 5).map((row, index) => <pre key={index}>{JSON.stringify(row, null, 2)}</pre>)}
            </section>
          ))}
        </>
      ) : null}

      {stockAnalysis && !loading ? (
        <>
          <p className="eyebrow">个股复盘</p>
          <h2>{stockAnalysis.identity.symbol} {stockAnalysis.identity.name}</h2>
          <section className="review-brief" aria-label="复盘结论">
            <div>
              <p className="eyebrow">复盘结论</p>
              <strong>{stockAnalysis.review_brief.review_state}</strong>
            </div>
            <p>{stockAnalysis.review_brief.headline}</p>
          </section>
          <div className="detail-score">
            <span>{stockAnalysis.identity.industry}</span>
            <strong>{stockAnalysis.limit_up_reviews[0]?.review_score ?? "-"}</strong>
          </div>
          <p className="detail-flags">
            <strong>{stockAnalysis.data_quality.ok ? "数据质量正常" : "数据质量待复核"}</strong>
            {stockAnalysis.data_quality.flags.length ? <span>{stockAnalysis.data_quality.flags.join("，")}</span> : null}
          </p>
          <section className="review-path" aria-label="复盘路径">
            <h3>复盘路径</h3>
            <strong>市场情绪 → 题材梯队 → 核心股 → 个股证据</strong>
            <p>先看题材是否有高度和宽度，再看个股是否是代表股，最后用价格和事件证据复核。</p>
          </section>
          <section className="detail-section">
            <h3>数据覆盖</h3>
            <div className="data-coverage">
              <div><span>价格历史</span><strong>{stockAnalysis.data_availability.price_history_available ? "已覆盖" : "缺失"}</strong></div>
              <div><span>涨停事件</span><strong>{stockAnalysis.data_availability.limit_up_event_count}</strong></div>
              <div><span>板块样本</span><strong>{stockAnalysis.data_availability.sector_event_count}</strong></div>
              <div><span>策略候选</span><strong>{stockAnalysis.data_availability.strategy_candidate_count}</strong></div>
              <div><span>复核记录</span><strong>{stockAnalysis.data_availability.review_record_count}</strong></div>
              <div><span>龙虎榜记录</span><strong>{stockAnalysis.data_availability.dragon_tiger_count}</strong></div>
            </div>
            {stockAnalysis.data_availability.missing_notes.length ? (
              <ul className="review-list review-list--risk">
                {stockAnalysis.data_availability.missing_notes.map((note) => <li key={note}>{note}</li>)}
              </ul>
            ) : null}
          </section>
          <PriceFreshnessPanel freshness={stockChart?.freshness ?? stockAnalysis.data_availability.price_freshness} />
          <StockPriceChart chart={stockChart} />
          <section className="detail-section position-narrative" aria-label="题材位置判断">
            <div className="position-narrative__head">
              <div>
                <h3>题材位置判断</h3>
                <strong>{stockAnalysis.stock_position_narrative.verdict}</strong>
              </div>
              <span>{stockAnalysis.stock_position_narrative.label}</span>
            </div>
            <p>{stockAnalysis.stock_position_narrative.summary}</p>
            <div className="position-evidence-grid">
              {stockAnalysis.stock_position_narrative.evidence_items.map((item) => (
                <div key={`${item.label}-${item.value}`}>
                  <span>{item.label}</span><strong>{item.value}</strong><em>{item.note}</em>
                </div>
              ))}
            </div>
            <ul className="review-list review-list--risk">
              {stockAnalysis.stock_position_narrative.risk_notes.map((item) => <li key={item}>{item}</li>)}
            </ul>
          </section>
          <section className="detail-section">
            <h3>策略 Playbook</h3>
            <div className="playbook-grid">
              {(stockAnalysis.playbook_results ?? []).map((item) => (
                <article key={item.id} className="playbook-card">
                  <div><span>{item.name}</span><strong>{item.verdict}</strong></div>
                  <em>{item.label}</em>
                  <ul>{item.evidence.slice(0, 4).map((evidence) => <li key={evidence}>{evidence}</li>)}</ul>
                </article>
              ))}
            </div>
          </section>
          <ResearchReportPanel research={stockResearch} />
          <section className="detail-section">
            <h3>关键证据</h3>
            <div className="brief-metrics">
              {stockAnalysis.review_brief.evidence_metrics.map((metric) => (
                <div key={`${metric.label}-${metric.value}`}>
                  <span>{metric.label}</span><strong>{metric.value}</strong><em>{metric.note || "已记录"}</em>
                </div>
              ))}
            </div>
          </section>
          <ScoreBreakdownChart row={stockAnalysis.limit_up_reviews[0] ?? stockAnalysis.strategy.candidates[0]?.source_row} />
          <section className="detail-section">
            <h3>风险说明</h3>
            <ul className="review-list review-list--risk">
              {stockAnalysis.review_brief.risk_notes.map((item) => <li key={item}>{item}</li>)}
            </ul>
          </section>
          <section className="detail-section">
            <h3>涨停时间线</h3>
            {stockAnalysis.event_timeline.length ? (
              <div className="event-timeline">
                {stockAnalysis.event_timeline.slice(0, 6).map((event) => (
                  <article key={`${event.trade_date}-${event.first_limit_time}`}>
                    <div className="event-timeline__head"><strong>{event.trade_date}</strong><span>{event.event_profile}</span></div>
                    <dl>
                      <div><dt>首封</dt><dd>{event.first_limit_time}</dd></div>
                      <div><dt>末封</dt><dd>{event.last_limit_time}</dd></div>
                      <div><dt>炸板</dt><dd>{event.break_count} 次</dd></div>
                      <div><dt>连板</dt><dd>{event.streak_count}</dd></div>
                      <div><dt>成交额</dt><dd>{event.amount_text}</dd></div>
                      <div><dt>封单额</dt><dd>{event.seal_amount_text}</dd></div>
                      <div><dt>换手</dt><dd>{event.turnover_rate_text}</dd></div>
                      <div><dt>较上次</dt><dd>{event.close_change_from_previous_event_text}</dd></div>
                    </dl>
                  </article>
                ))}
              </div>
            ) : <p className="muted-copy">暂无该股涨停时间线。</p>}
          </section>
          <section className="detail-section">
            <h3>最新涨停事件</h3>
            <dl className="detail-facts">
              <div><dt>交易日期</dt><dd>{valueText(stockAnalysis.limit_up_events[0]?.trade_date)}</dd></div>
              <div><dt>连板</dt><dd>{valueText(stockAnalysis.limit_up_events[0]?.streak_count)}</dd></div>
              <div><dt>炸板</dt><dd>{valueText(stockAnalysis.limit_up_events[0]?.break_count)}</dd></div>
              <div><dt>成交额</dt><dd>{formatAmount(Number(stockAnalysis.limit_up_events[0]?.amount ?? 0))}</dd></div>
            </dl>
          </section>
          <section className="detail-section">
            <h3>题材梯队诊断</h3>
            <p>{stockAnalysis.sector_position.position_summary || valueText(stockAnalysis.sector_echelon[0]?.echelon_summary)}</p>
            <div className="sector-position-grid">
              <div><span>梯队位置</span><strong>{stockAnalysis.sector_position.stock_is_leader ? "板块代表股" : "板块跟随股"}</strong></div>
              <div><span>炸板占比</span><strong>{stockAnalysis.sector_position.broken_ratio_pct}%</strong></div>
            </div>
            {stockAnalysis.sector_position.leader_names.length ? <p className="muted-copy">代表股：{stockAnalysis.sector_position.leader_names.join("，")}</p> : null}
          </section>
          <section className="detail-section">
            <h3>历史策略复核明细</h3>
            <p className="muted-copy">复核分用于排序和排查，不代表买卖评级。每条记录对应一次历史涨停事件。</p>
            <div className="strategy-detail-list">
              {(stockAnalysis.strategy.candidates ?? []).slice(0, 6).map((candidate) => (
                <article key={candidate.id} className="strategy-detail-card">
                  <div className="strategy-detail-card__head">
                    <div><span>{valueText(candidate.source_row.trade_date)} · {candidate.module}</span><strong>涨停复核：{candidate.label}</strong></div>
                    <b>{candidate.score}</b>
                  </div>
                  <p>{candidate.reason || valueText(candidate.source_row.reason)}</p>
                  <div className="strategy-factor-grid">
                    {strategyFactors(candidate.source_row).map((factor) => <div key={`${candidate.id}-${factor.label}`}><span>{factor.label}</span><strong>{factor.value}</strong></div>)}
                  </div>
                  {candidate.source_row.score_explain ? <p className="strategy-explain">{valueText(candidate.source_row.score_explain)}</p> : null}
                  <p className="strategy-hard-flags">硬风险：{valueText(candidate.source_row.hard_flags) === "-" ? "未触发" : valueText(candidate.source_row.hard_flags)}</p>
                  <p className="detail-flags"><strong>风险标签</strong><span>{candidate.risk_flags || valueText(candidate.source_row.red_flags) || "未触发"}</span></p>
                </article>
              ))}
            </div>
          </section>
          <section className="detail-section">
            <h3>下一步复核</h3>
            <ul className="review-list">{stockAnalysis.review_brief.next_actions.map((item) => <li key={item}>{item}</li>)}</ul>
          </section>
          <section className="detail-section">
            <h3>原始复核清单</h3>
            <ul className="review-list">{stockAnalysis.review_checklist.map((item) => <li key={item}>{item}</li>)}</ul>
          </section>
        </>
      ) : null}

      {strategyDetail && !loading ? (
        <>
          <p className="eyebrow">策略证据</p>
          <h2>{strategyDetail.symbol}</h2>
          {(strategyDetail.candidates ?? []).map((candidate) => (
            <section key={candidate.id} className="detail-section">
              <h3>{candidate.module} · {candidate.label}</h3>
              <p>{candidate.reason}</p>
              <div className="detail-score"><span>复核分</span><strong>{candidate.score}</strong></div>
              <p className="detail-flags">{candidate.risk_flags || "未记录风险标签"}</p>
            </section>
          ))}
          {(strategyDetail.evidence ?? []).map((evidence) => (
            <section key={evidence.id} className="detail-section"><h3>{evidence.title}</h3><p>{evidence.detail}</p></section>
          ))}
        </>
      ) : null}
    </aside>
  );
}
