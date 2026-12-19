import { Activity, CalendarDays, RefreshCw, ShieldAlert } from "lucide-react";
import type { ReportRun, ReportSummary } from "../types";

type CommandHeaderProps = {
  summary: ReportSummary | null;
  busy: boolean;
  latestRun: ReportRun | undefined;
  onRefresh: (mode: "cache" | "live") => void;
};

export function CommandHeader({ summary, busy, latestRun, onRefresh }: CommandHeaderProps) {
  const metrics = summary?.run_metrics ?? {};
  const quality = summary === null ? "加载中" : summary.data_quality.ok ? "数据可用" : "数据待复核";
  const runState = latestRun?.status ?? "未运行";

  return (
    <header className="command-header" aria-label="市场指挥带">
      <div className="command-header__title">
        <p>本地投研工作台</p>
        <h1>A 股观察工作台</h1>
      </div>
      <div className="command-header__signals" aria-label="市场状态摘要">
        <span><Activity size={15} aria-hidden="true" />{runState}</span>
        <span><CalendarDays size={15} aria-hidden="true" />{String(metrics.latest_trade_date ?? "交易日未记录")}</span>
        <span className={summary?.data_quality.ok ? "command-header__signal command-header__signal--ok" : "command-header__signal command-header__signal--warn"}>
          <ShieldAlert size={15} aria-hidden="true" />{quality}
        </span>
      </div>
      <div className="command-header__actions" aria-label="报告刷新">
        <button type="button" onClick={() => onRefresh("cache")} disabled={busy} title="使用本地缓存刷新" aria-label="缓存刷新">
          <RefreshCw size={16} className={busy ? "command-header__spin" : undefined} />
          <span>{busy ? "刷新中" : "缓存刷新"}</span>
        </button>
        <button type="button" onClick={() => onRefresh("live")} disabled={busy} title="实时拉取数据后刷新" aria-label="实时刷新">
          <RefreshCw size={16} className={busy ? "command-header__spin" : undefined} />
          <span>实时刷新</span>
        </button>
      </div>
    </header>
  );
}
