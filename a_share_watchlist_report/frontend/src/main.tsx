import { StrictMode, useState } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { FullMarketWorkbench } from "./components/FullMarketWorkbench";
import "./styles.css";
import "./market.css";

function RootShell() {
  const initialLegacy = typeof window !== "undefined" && window.location.search.includes("mode=legacy");
  const [legacyMode, setLegacyMode] = useState(initialLegacy);

  if (legacyMode) {
    return (
      <div>
        <div className="mk-legacy-bar">
          <button type="button" className="mk-btn mk-btn--primary" onClick={() => setLegacyMode(false)}>
            返回全市场投研台 (Rust + DuckDB)
          </button>
        </div>
        <App />
      </div>
    );
  }
  return <FullMarketWorkbench onSwitchLegacy={() => setLegacyMode(true)} />;
}

createRoot(document.getElementById("root") as HTMLElement).render(
  <StrictMode>
    <RootShell />
  </StrictMode>
);
