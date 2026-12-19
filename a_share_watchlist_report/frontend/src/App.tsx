import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, Search, Table2 } from "lucide-react";
import {
  fetchAppStatus,
  fetchRuns,
  fetchSecurityDetail,
  fetchSectorWorkbench,
  fetchStockChart,
  fetchStockAnalysis,
  fetchStockResearch,
  fetchStrategyCandidates,
  fetchStrategyDetail,
  fetchStrategyRuns,
  fetchSummary,
  fetchTable,
  refreshReport
} from "./api";
import { DataTable } from "./components/DataTable";
import { CommandHeader } from "./components/CommandHeader";
import { CommandRail } from "./components/CommandRail";
import { MarketSituation } from "./components/MarketSituation";
import { ReviewDossier } from "./components/ReviewDossier";
import { SectorTheater } from "./components/SectorTheater";
import { SignalQueue } from "./components/SignalQueue";
import type {
  AppStatus,
  ReportRun,
  ReportSummary,
  ReportTable,
  SecurityDetail,
  SectorWorkbench,
  StockChart,
  StockResearch,
  StockAnalysis,
  StrategyCandidates,
  StrategyDetail,
  StrategyRun
} from "./types";
import { buildSignalGroups } from "./utils/signalQueue";
import { commandModules as sections } from "./workbench";

const strategyModules = [
  { key: "", label: "全部" },
  { key: "limit_up", label: "涨停复核" },
  { key: "watchlist", label: "观察池" },
  { key: "holding_risk", label: "持仓风险" }
];

const strategyColumns = ["module", "symbol", "name", "score", "label", "risk_flags", "reason"];

export function App() {
  const [summary, setSummary] = useState<ReportSummary | null>(null);
  const [runs, setRuns] = useState<ReportRun[]>([]);
  const [strategyRuns, setStrategyRuns] = useState<StrategyRun[]>([]);
  const [strategyCandidates, setStrategyCandidates] = useState<StrategyCandidates | null>(null);
  const [sectorWorkbench, setSectorWorkbench] = useState<SectorWorkbench | null>(null);
  const [strategyModule, setStrategyModule] = useState("");
  const [strategyDetail, setStrategyDetail] = useState<StrategyDetail | null>(null);
  const [tables, setTables] = useState<Record<string, ReportTable | null>>({});
  const [activeTable, setActiveTable] = useState("watchlist");
  const [searchText, setSearchText] = useState("");
  const [sortBy, setSortBy] = useState("");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
  const [page, setPage] = useState(0);
  const [securityDetail, setSecurityDetail] = useState<SecurityDetail | null>(null);
  const [stockAnalysis, setStockAnalysis] = useState<StockAnalysis | null>(null);
  const [stockChart, setStockChart] = useState<StockChart | null>(null);
  const [stockResearch, setStockResearch] = useState<StockResearch | null>(null);
  const [detailLoading, setDetailLoading] = useState<{ symbol: string; label: string } | null>(null);
  const [appStatus, setAppStatus] = useState<AppStatus | null>(null);
  const [appStatusError, setAppStatusError] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [tableLoading, setTableLoading] = useState(false);
  const pageSize = 50;

  async function loadWorkbench() {
    setError("");
    try {
      const [nextSummary, nextRuns, nextStrategyRuns, nextSectorWorkbench] = await Promise.all([
        fetchSummary(),
        fetchRuns(),
        fetchStrategyRuns(),
        fetchSectorWorkbench()
      ]);
      setSummary(nextSummary);
      setRuns(nextRuns.runs);
      setStrategyRuns(nextStrategyRuns.runs);
      setSectorWorkbench(nextSectorWorkbench);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "加载工作台失败");
    }
  }

  useEffect(() => {
    void loadWorkbench();
  }, []);

  useEffect(() => {
    fetchAppStatus()
      .then((status) => {
        setAppStatus(status);
        setAppStatusError("");
      })
      .catch((exc) => {
        setAppStatus(null);
        setAppStatusError(exc instanceof Error ? exc.message : "后端未连接");
      });
  }, []);

  useEffect(() => {
    setPage(0);
    setSearchText("");
    setSortBy("");
    setSecurityDetail(null);
  }, [activeTable]);

  useEffect(() => {
    let cancelled = false;

    async function loadActiveTable() {
      setTableLoading(true);
      try {
        const table = await fetchTable(activeTable, {
          limit: pageSize,
          offset: page * pageSize,
          search: searchText,
          sortBy,
          sortDir
        });
        if (!cancelled) setTables((current) => ({ ...current, [activeTable]: table }));
      } catch (exc) {
        if (!cancelled) setError(exc instanceof Error ? exc.message : "加载表格失败");
      } finally {
        if (!cancelled) setTableLoading(false);
      }
    }
    void loadActiveTable();

    return () => {
      cancelled = true;
    };
  }, [activeTable, page, reloadKey, searchText, sortBy, sortDir]);

  useEffect(() => {
    async function loadStrategyCandidates() {
      try {
        setStrategyCandidates(
          await fetchStrategyCandidates({
            limit: pageSize,
            module: strategyModule,
            sortBy: "score",
            sortDir: "desc"
          })
        );
      } catch (exc) {
        setError(exc instanceof Error ? exc.message : "加载策略候选失败");
      }
    }
    void loadStrategyCandidates();
  }, [reloadKey, strategyModule]);

  async function handleRefresh(mode: "cache" | "live") {
    setBusy(true);
    setError("");
    try {
      const result = await refreshReport(mode);
      setSummary(result.summary);
      await loadWorkbench();
      setReloadKey((value) => value + 1);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "刷新报告失败");
    } finally {
      setBusy(false);
    }
  }

  const active = useMemo(() => sections.find((section) => section.key === activeTable) ?? sections[0], [activeTable]);
  const latestRun = runs[0];
  const latestStrategyRun = strategyRuns[0];
  const activeData = tables[active.key] ?? null;
  const filteredCount = activeData?.filtered_count ?? activeData?.row_count ?? 0;
  const pageCount = Math.max(1, Math.ceil(filteredCount / pageSize));
  const rowCounts = Object.fromEntries(
    sections.map((section) => [section.key, tables[section.key]?.row_count ?? summary?.row_counts[section.key] ?? 0])
  );
  const signalGroups = useMemo(() => buildSignalGroups(strategyCandidates?.rows ?? []), [strategyCandidates]);
  const selectedReviewSymbol = strategyDetail?.symbol ?? stockAnalysis?.identity.symbol ?? securityDetail?.symbol ?? null;
  const strategyTable: ReportTable | null = strategyCandidates
    ? {
        name: "strategy_candidates",
        exists: true,
        columns: strategyColumns,
        row_count: strategyCandidates.row_count,
        filtered_count: strategyCandidates.filtered_count,
        limit: strategyCandidates.limit,
        offset: strategyCandidates.offset,
        rows: strategyCandidates.rows.map((row) => ({
          module: row.module,
          symbol: row.symbol,
          name: row.name,
          score: row.score,
          label: row.label,
          risk_flags: row.risk_flags,
          reason: row.reason,
        })),
        errors: [],
      }
    : null;

  function handleSort(column: string) {
    if (sortBy === column) {
      setSortDir((current) => (current === "asc" ? "desc" : "asc"));
    } else {
      setSortBy(column);
      setSortDir("desc");
    }
    setPage(0);
  }

  async function handleSelectSymbol(symbol: string) {
    setError("");
    setDetailLoading({ symbol, label: "个股证据" });
    try {
      setStockAnalysis(null);
      setStockChart(null);
      setStockResearch(null);
      setStrategyDetail(null);
      setSecurityDetail(await fetchSecurityDetail(symbol));
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "加载个股证据失败");
    } finally {
      setDetailLoading(null);
    }
  }

  async function handleSelectStrategySymbol(symbol: string) {
    setError("");
    setDetailLoading({ symbol, label: "策略证据" });
    try {
      setStockAnalysis(null);
      setStockChart(null);
      setStockResearch(null);
      setSecurityDetail(null);
      setStrategyDetail(await fetchStrategyDetail(symbol));
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "加载策略证据失败");
    } finally {
      setDetailLoading(null);
    }
  }

  async function handleSelectSectorStock(symbol: string) {
    setError("");
    setDetailLoading({ symbol, label: "个股复盘" });
    try {
      setSecurityDetail(null);
      setStrategyDetail(null);
      setStockResearch(null);
      const [analysisResponse, chartResponse, researchResponse] = await Promise.all([
        fetchStockAnalysis(symbol),
        fetchStockChart(symbol),
        fetchStockResearch(symbol)
      ]);
      setStockAnalysis(analysisResponse.analysis);
      setStockChart(chartResponse);
      setStockResearch(researchResponse);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "加载个股复盘失败");
    } finally {
      setDetailLoading(null);
    }
  }

  const handleCloseDossier = useCallback(() => {
    setSecurityDetail(null);
    setStockAnalysis(null);
    setStockChart(null);
    setStockResearch(null);
    setStrategyDetail(null);
    setDetailLoading(null);
  }, []);

  return (
    <main className="command-workbench">
      <CommandRail activeKey={activeTable} modules={sections} rowCounts={rowCounts} onSelect={setActiveTable} />

      <section className="command-workbench__main">
        <CommandHeader summary={summary} busy={busy} latestRun={latestRun} onRefresh={handleRefresh} />

        {error ? (
          <div className="notice notice--bad">
            <AlertTriangle size={16} />
            <span>{error}</span>
          </div>
        ) : null}

        <MarketSituation summary={summary} latestRun={latestRun} appStatus={appStatus} appStatusError={appStatusError} />

        <SectorTheater workbench={sectorWorkbench} onSelectSymbol={handleSelectSectorStock} />

        <section className="strategy-panel" aria-label="策略复核台">
          <div className="panel-heading">
            <div>
              <p className="eyebrow">策略复核台</p>
              <h2>统一候选池</h2>
            </div>
            <div className="panel-count">
              <Table2 size={16} />
              <span>
                {strategyCandidates?.filtered_count ?? 0} / {strategyCandidates?.row_count ?? 0} 个候选
              </span>
            </div>
          </div>
          <div className="strategy-summary">
            <div>
              <span>最新策略运行</span>
              <strong>
                {latestStrategyRun
                  ? `${latestStrategyRun.status} · ${latestStrategyRun.strategy_name}`
                  : "暂无策略运行"}
              </strong>
            </div>
            <div>
              <span>候选 / 风险</span>
              <strong>
                {latestStrategyRun?.metrics.candidate_count ?? 0} / {latestStrategyRun?.metrics.risk_count ?? 0}
              </strong>
            </div>
          </div>
          <div className="strategy-tabs" aria-label="策略模块筛选">
            {strategyModules.map((module) => (
              <button
                type="button"
                key={module.key}
                className={strategyModule === module.key ? "strategy-tab strategy-tab--active" : "strategy-tab"}
                onClick={() => {
                  setStrategyModule(module.key);
                  setStrategyDetail(null);
                }}
              >
                {module.label}
              </button>
            ))}
          </div>
          <DataTable table={strategyTable} onSelectSymbol={handleSelectStrategySymbol} sortBy="score" sortDir="desc" />
        </section>

        <section className="table-panel" aria-label={`${active.label}明细表`}>
          <div className="panel-heading">
            <div>
              <p className="eyebrow">复核队列</p>
              <h2>{active.label}</h2>
            </div>
            <div className="panel-count">
              <Table2 size={16} />
              <span>{filteredCount} / {activeData?.row_count ?? 0} 行</span>
            </div>
          </div>
          {tableLoading ? <p className="table-loading" aria-live="polite">正在加载{active.label}</p> : null}
          <div className="table-controls">
            <label className="search-box">
              <Search size={15} />
              <input
                value={searchText}
                onChange={(event) => {
                  setSearchText(event.target.value);
                  setPage(0);
                }}
                placeholder="按代码、名称、标签、原因筛选"
              />
            </label>
            <div className="pager">
              <button type="button" onClick={() => setPage((current) => Math.max(0, current - 1))} disabled={page === 0}>
                上一页
              </button>
              <span>{page + 1} / {pageCount}</span>
              <button
                type="button"
                onClick={() => setPage((current) => Math.min(pageCount - 1, current + 1))}
                disabled={page + 1 >= pageCount}
              >
                下一页
              </button>
            </div>
          </div>
          <DataTable
            table={activeData}
            sortBy={sortBy}
            sortDir={sortDir}
            onSort={handleSort}
            onSelectSymbol={handleSelectSymbol}
          />
        </section>
      </section>

      <SignalQueue
        groups={signalGroups}
        selectedSymbol={selectedReviewSymbol}
        onSelectSymbol={handleSelectStrategySymbol}
      />

      <ReviewDossier
        securityDetail={securityDetail}
        stockAnalysis={stockAnalysis}
        stockChart={stockChart}
        stockResearch={stockResearch}
        strategyDetail={strategyDetail}
        loading={detailLoading}
        onClose={handleCloseDossier}
      />

    </main>
  );
}
