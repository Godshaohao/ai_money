import { Database, FolderCog, Gauge, ShieldCheck, TriangleAlert } from "lucide-react";
import type { AppStatus, ReportRun, ReportSummary } from "../types";
import { metricText, sourceStateLabel } from "../utils/format";

type MarketSituationProps = {
  summary: ReportSummary | null;
  latestRun: ReportRun | undefined;
  appStatus: AppStatus | null;
  appStatusError: string;
};

export function MarketSituation({ summary, latestRun, appStatus, appStatusError }: MarketSituationProps) {
  const metrics = summary?.run_metrics ?? {};
  const qualityOk = summary?.data_quality.ok ?? false;

  return (
    <section className="market-situation" aria-label="市场态势">
      <div className="market-situation__lead">
        <span>市场态势</span>
        <strong>{sourceStateLabel(metrics.data_source_state)}</strong>
        <p>{latestRun ? `${latestRun.status} · ${latestRun.message ?? "运行记录已同步"}` : "尚未读取运行记录"}</p>
      </div>
      <dl className="market-situation__metrics" aria-label="数据链路状态">
        <div>
          <dt><Database size={15} aria-hidden="true" />数据质量</dt>
          <dd>{qualityOk ? <ShieldCheck size={16} aria-hidden="true" /> : <TriangleAlert size={16} aria-hidden="true" />}{qualityOk ? "已通过" : "待复核"}</dd>
        </div>
        <div>
          <dt><Gauge size={15} aria-hidden="true" />涨停复核</dt>
          <dd>{metricText(metrics.limit_up_review_count)}</dd>
        </div>
        <div>
          <dt><TriangleAlert size={15} aria-hidden="true" />异常数</dt>
          <dd>{metricText(metrics.warning_count)}</dd>
        </div>
        <div>
          <dt><FolderCog size={15} aria-hidden="true" />本机状态</dt>
          <dd>{appStatusError ? "后端未连接" : appStatus?.health ?? "检测中"}</dd>
        </div>
      </dl>
    </section>
  );
}
