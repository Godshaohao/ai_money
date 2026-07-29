import { describe, expect, test } from "vitest";
import type { StrategyCandidate } from "../types";
import { buildSignalGroups } from "./signalQueue";

function candidate(overrides: Partial<StrategyCandidate>): StrategyCandidate {
  return {
    id: 1,
    run_id: 1,
    module: "watchlist",
    symbol: "600519",
    name: "贵州茅台",
    score: 90,
    label: "CORE_REVIEW",
    risk_flags: "",
    reason: "观察池复核",
    source_table: "watchlist",
    source_row: {},
    ...overrides
  };
}

describe("buildSignalGroups", () => {
  test("groups current evidence without changing candidate order", () => {
    const groups = buildSignalGroups([
      candidate({ id: 1, symbol: "603538", name: "美诺华", module: "limit_up", score: 48, label: "DATA_REVIEW", risk_flags: "HISTORY_GAP" }),
      candidate({ id: 2, symbol: "300750", name: "宁德时代", module: "holding_risk", score: 40, label: "RISK_REVIEW", risk_flags: "BELOW_MA200" }),
      candidate({ id: 3, symbol: "600519", name: "贵州茅台", module: "watchlist", score: 90, label: "CORE_REVIEW" })
    ]);

    expect(groups.map((group) => group.key)).toEqual(["data_gap", "risk_review", "watch_review"]);
    expect(groups[0]?.rows.map((row) => row.symbol)).toEqual(["603538"]);
    expect(groups[1]?.rows.map((row) => row.symbol)).toEqual(["300750"]);
    expect(groups[2]?.rows.map((row) => row.symbol)).toEqual(["600519"]);
  });
});
