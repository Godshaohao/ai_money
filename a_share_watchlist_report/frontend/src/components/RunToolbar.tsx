import { RefreshCw } from "lucide-react";

type RunToolbarProps = {
  busy: boolean;
  onRefresh: (mode: "cache" | "live") => void;
};

export function RunToolbar({ busy, onRefresh }: RunToolbarProps) {
  return (
    <div className="run-toolbar">
      <button type="button" onClick={() => onRefresh("cache")} disabled={busy} title="使用本地缓存快速刷新">
        <RefreshCw size={16} />
        <span>{busy ? "刷新中" : "缓存刷新"}</span>
      </button>
      <button type="button" onClick={() => onRefresh("live")} disabled={busy} title="实时拉取数据后刷新">
        <RefreshCw size={16} />
        <span>实时刷新</span>
      </button>
    </div>
  );
}
