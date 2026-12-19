import { AlertTriangle, Eye, ShieldAlert } from "lucide-react";
import type { SignalGroup, SignalGroupKey } from "../workbench";

type SignalQueueProps = {
  groups: SignalGroup[];
  selectedSymbol: string | null;
  onSelectSymbol: (symbol: string) => void;
};

const queueGroups: { key: SignalGroupKey; label: string; icon: typeof AlertTriangle }[] = [
  { key: "data_gap", label: "数据缺口", icon: AlertTriangle },
  { key: "risk_review", label: "风险复核", icon: ShieldAlert },
  { key: "watch_review", label: "观察复核", icon: Eye }
];

export function SignalQueue({ groups, selectedSymbol, onSelectSymbol }: SignalQueueProps) {
  return (
    <aside className="signal-queue" aria-label="待复核信号">
      <header className="signal-queue__heading">
        <div>
          <p>待复核信号</p>
          <h2>优先队列</h2>
        </div>
        <span>{groups.reduce((count, group) => count + group.rows.length, 0)}</span>
      </header>

      <div className="signal-queue__groups">
        {queueGroups.map(({ key, label, icon: Icon }) => {
          const group = groups.find((item) => item.key === key);
          const rows = group?.rows ?? [];
          return (
            <section key={key} className={`signal-queue__group signal-queue__group--${key}`}>
              <header>
                <span><Icon size={14} aria-hidden="true" />{label}</span>
                <strong>{rows.length}</strong>
              </header>
              {rows.length ? (
                <div className="signal-queue__rows">
                  {rows.map((row) => (
                    <button
                      type="button"
                      key={row.id}
                      className={selectedSymbol === row.symbol ? "signal-row signal-row--selected" : "signal-row"}
                      aria-label={`查看 ${row.name} ${row.symbol} ${label}`}
                      onClick={() => onSelectSymbol(row.symbol)}
                    >
                      <span className="signal-row__identity"><strong>{row.name}</strong><small>{row.symbol}</small></span>
                      <span className="signal-row__score">{row.score}</span>
                      <span className="signal-row__label">{row.label}</span>
                      <span className="signal-row__reason">{row.reason || "未记录复核原因"}</span>
                      <span className="signal-row__flags">{row.risk_flags || "未记录风险标签"}</span>
                    </button>
                  ))}
                </div>
              ) : (
                <p className="signal-queue__empty">当前无待复核记录</p>
              )}
            </section>
          );
        })}
      </div>
    </aside>
  );
}
