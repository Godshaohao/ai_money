import { numericValue, valueText } from "../utils/format";


export function ScoreBreakdownChart({ row }: { row?: Record<string, string | number | boolean | null> }) {
  const metrics = [
    { label: "数据可信度", value: numericValue(row?.data_confidence_score), max: 20, tone: "trust" },
    { label: "板面质量", value: numericValue(row?.board_quality_score), max: 35, tone: "board" },
    { label: "题材地位", value: numericValue(row?.theme_position_score), max: 25, tone: "theme" },
    { label: "风险惩罚", value: numericValue(row?.risk_penalty_score), max: 60, tone: "risk" }
  ].filter((metric) => metric.value !== null);

  return (
    <section className="detail-section chart-panel" aria-label="评分拆解图">
      <div className="chart-panel__head">
        <h3>评分拆解图</h3>
        <span>{valueText(row?.review_label)}</span>
      </div>
      {metrics.length ? (
        <div className="score-chart">
          {metrics.map((metric) => (
            <div className="score-chart__row" key={metric.label}>
              <span>{metric.label}</span>
              <div className="score-chart__track">
                <i
                  className={`score-chart__bar score-chart__bar--${metric.tone}`}
                  style={{ width: `${Math.min(100, Math.max(0, (metric.value ?? 0) / metric.max * 100))}%` }}
                />
              </div>
              <strong>{metric.value}/{metric.max}</strong>
            </div>
          ))}
        </div>
      ) : (
        <div className="empty-state">暂无评分拆解数据</div>
      )}
    </section>
  );
}
