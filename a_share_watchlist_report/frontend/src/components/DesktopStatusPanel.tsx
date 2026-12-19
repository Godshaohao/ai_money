import { apiBaseUrl } from "../api";
import type { AppStatus } from "../types";


export function DesktopStatusPanel({ status, error }: { status: AppStatus | null; error: string }) {
  const isTauri = typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
  return (
    <section className="desktop-status-panel" aria-label="桌面运行状态">
      <div className="desktop-status-panel__head">
        <div>
          <p className="eyebrow">本机应用</p>
          <h2>桌面运行状态</h2>
        </div>
        <span>{isTauri ? "Tauri 桌面模式" : "浏览器模式"}</span>
      </div>
      <div className="desktop-status-grid">
        <div>
          <span>后端状态</span>
          <strong>{error ? "后端未连接" : status?.health ?? "检测中"}</strong>
        </div>
        <div>
          <span>API</span>
          <strong>{apiBaseUrl() || "Vite proxy"}</strong>
        </div>
        <div>
          <span>输出目录</span>
          <strong>{status?.output_dir ?? "-"}</strong>
        </div>
        <div>
          <span>SQLite</span>
          <strong>{status?.db_path ?? "-"}</strong>
        </div>
      </div>
      {error ? <p>{error}；可运行 python scripts/desktop_backend.py 启动后端。</p> : null}
    </section>
  );
}
