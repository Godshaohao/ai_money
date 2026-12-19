import { Layers3, TriangleAlert } from "lucide-react";
import type { SectorWorkbench } from "../types";
import { formatAmount } from "../utils/format";
import { SectorEchelonChart } from "./SectorEchelonChart";

type SectorTheaterProps = {
  workbench: SectorWorkbench | null;
  onSelectSymbol: (symbol: string) => void;
};

export function SectorTheater({ workbench, onSelectSymbol }: SectorTheaterProps) {
  const cards = workbench?.cards ?? [];

  return (
    <section className="sector-theater" aria-label="题材战区">
      <div className="sector-theater__heading">
        <div>
          <p className="eyebrow">题材战区</p>
          <h2>题材梯队工作台</h2>
        </div>
        <div className="sector-theater__date">
          <Layers3 size={16} aria-hidden="true" />
          <span>{workbench?.latest_trade_date || "暂无交易日"}</span>
        </div>
      </div>

      <div className="sector-theater__summary" aria-label="题材战区概览">
        <div><span>题材数</span><strong>{workbench?.summary.sector_count ?? 0}</strong></div>
        <div><span>涨停数</span><strong>{workbench?.summary.limit_up_count ?? 0}</strong></div>
        <div><span>炸板题材</span><strong>{workbench?.summary.broken_count ?? 0}</strong></div>
        <div><span>高标题材</span><strong>{workbench?.summary.high_board_count ?? 0}</strong></div>
      </div>

      <SectorEchelonChart cards={cards.slice(0, 6)} />

      {workbench?.errors.length ? (
        <div className="empty-state">{workbench.errors.join("；")}</div>
      ) : null}

      <div className="sector-theater__bands">
        {cards.slice(0, 8).map((card) => (
          <article key={`${card.trade_date}-${card.industry}`} className="sector-band">
            <header className="sector-band__heading">
              <div>
                <span>战区</span>
                <h3>{card.industry}</h3>
              </div>
              <strong>{card.max_streak_count} 连板</strong>
            </header>
            <p className="sector-band__summary">{card.echelon_summary}</p>

            <div className="sector-band__diagnostics" aria-label={`${card.industry} 诊断`}>
              {card.diagnostics.map((item) => (
                <div key={`${card.industry}-${item.label}`}>
                  <span>{item.label}</span>
                  <strong>{item.value}</strong>
                </div>
              ))}
            </div>

            <div className="sector-band__ladder" aria-label={`${card.industry} 梯队`}>
              <div><span>首板</span><strong>{card.first_board_count}</strong></div>
              <div><span>二板</span><strong>{card.second_board_count}</strong></div>
              <div><span>高标</span><strong>{card.high_board_count}</strong></div>
              <div><span>炸板</span><strong>{card.broken_count}</strong></div>
            </div>

            <div className="sector-band__leaders" aria-label={`${card.industry} 代表股`}>
              {card.leaders.map((leader) => (
                <button
                  type="button"
                  key={leader.symbol}
                  aria-label={`复核 ${leader.name} ${leader.symbol}`}
                  onClick={() => onSelectSymbol(leader.symbol)}
                >
                  <span>{leader.name}</span>
                  <strong>{leader.symbol}</strong>
                </button>
              ))}
            </div>

            <footer className="sector-band__footer">
              <span>成交额 {formatAmount(card.total_amount)}</span>
              <div>
                {card.risk_flags.length ? card.risk_flags.map((flag) => <em key={flag}>{flag}</em>) : <span>未记录风险标记</span>}
              </div>
            </footer>
          </article>
        ))}
      </div>

      {cards.length === 0 ? (
        <div className="sector-theater__empty"><TriangleAlert size={16} aria-hidden="true" />暂无题材梯队数据</div>
      ) : null}
    </section>
  );
}
