import type { StrategyCandidate } from "./types";

export type CommandModule = {
  key: string;
  label: string;
};

export type SignalGroupKey = "data_gap" | "risk_review" | "watch_review";

export type SignalGroup = {
  key: SignalGroupKey;
  label: string;
  rows: StrategyCandidate[];
};

export const commandModules: CommandModule[] = [
  { key: "market_regime", label: "市场态势" },
  { key: "watchlist", label: "观察复核" },
  { key: "excluded_stocks", label: "数据缺口" },
  { key: "holding_risk", label: "风险复核" },
  { key: "portfolio_review", label: "组合复核" },
  { key: "dragon_tiger", label: "龙虎榜" },
  { key: "limit_up_strategy_review", label: "涨停复盘" },
  { key: "limit_up_pool", label: "涨停池" },
  { key: "operations_check", label: "运行审计" },
  { key: "artifact_catalog", label: "产物目录" }
];
