import { CircleAlert, Clock3, Database, ShieldCheck } from "lucide-react";
import type { PriceFreshness } from "../types";

const stateCopy = {
  FRESH: { label: "数据已更新", Icon: ShieldCheck },
  STALE: { label: "数据已过期", Icon: Clock3 },
  PARTIAL: { label: "历史部分覆盖", Icon: CircleAlert },
  MISSING: { label: "价格历史缺失", Icon: CircleAlert },
  REFRESH_FAILED: { label: "刷新失败，已保留旧缓存", Icon: CircleAlert }
} as const;

function sourceLabel(source: string) {
  if (source === "akshare") return "AKShare";
  if (source === "cache") return "本地缓存";
  return source || "未记录";
}

export function PriceFreshnessPanel({ freshness }: { freshness: PriceFreshness }) {
  const status = stateCopy[freshness.state];
  const Icon = status.Icon;
  const hasReason = Boolean(freshness.reason && freshness.reason !== "fresh price history");

  return (
    <section className={`price-freshness price-freshness--${freshness.state.toLowerCase()}`} aria-label="价格历史证据">
      <div className="price-freshness__status">
        <Icon aria-hidden="true" size={18} />
        <div>
          <span>价格历史证据</span>
          <strong>{status.label}</strong>
        </div>
      </div>
      <div className="price-freshness__facts" aria-label="价格历史覆盖详情">
        <span>最新价格：{freshness.latest_date || "未取得"}</span>
        <span>覆盖：{freshness.coverage_days} 个交易日</span>
        <span><Database aria-hidden="true" size={14} />来源：{sourceLabel(freshness.source)}</span>
      </div>
      {hasReason ? <p>{freshness.reason}</p> : null}
    </section>
  );
}
