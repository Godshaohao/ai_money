import type { SectorWorkbench } from "../types";


export function SectorEchelonChart({ cards }: { cards: SectorWorkbench["cards"] }) {
  const chartCards = cards.filter((card) => card.limit_up_count > 0);
  const maxCount = Math.max(1, ...chartCards.map((card) => Math.max(card.limit_up_count, card.broken_count)));

  return (
    <section className="chart-panel" aria-label="题材梯队图表">
      <div className="chart-panel__head">
        <h3>题材梯队图表</h3>
        <span>涨停 / 炸板</span>
      </div>
      {chartCards.length ? (
        <div className="sector-chart">
          {chartCards.map((card) => {
            const limitWidth = `${Math.max(6, (card.limit_up_count / maxCount) * 100)}%`;
            const brokenWidth = `${Math.max(card.broken_count ? 6 : 0, (card.broken_count / maxCount) * 100)}%`;
            return (
              <div className="sector-chart__row" key={`${card.trade_date}-${card.industry}`}>
                <span>{card.industry}</span>
                <div className="sector-chart__bars">
                  <i className="sector-chart__bar sector-chart__bar--limit" style={{ width: limitWidth }} />
                  <i className="sector-chart__bar sector-chart__bar--broken" style={{ width: brokenWidth }} />
                </div>
                <strong>{card.limit_up_count} / {card.broken_count}</strong>
              </div>
            );
          })}
        </div>
      ) : (
        <div className="empty-state">暂无题材梯队图表数据</div>
      )}
    </section>
  );
}
