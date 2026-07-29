import type { StrategyCandidate } from "../types";
import type { SignalGroup } from "../workbench";

const dataGapFlags = ["HISTORY_GAP", "DATA_ISSUE", "NO_PRICE_DATA"];

export function buildSignalGroups(rows: StrategyCandidate[]): SignalGroup[] {
  const groups: SignalGroup[] = [
    { key: "data_gap", label: "数据缺口", rows: [] },
    { key: "risk_review", label: "风险复核", rows: [] },
    { key: "watch_review", label: "观察复核", rows: [] }
  ];

  for (const row of rows) {
    const flags = row.risk_flags.toUpperCase();
    const group = dataGapFlags.some((flag) => flags.includes(flag))
      ? groups[0]
      : row.module === "holding_risk" || row.label.includes("RISK")
        ? groups[1]
        : groups[2];
    group.rows.push(row);
  }

  return groups.filter((group) => group.rows.length > 0);
}
