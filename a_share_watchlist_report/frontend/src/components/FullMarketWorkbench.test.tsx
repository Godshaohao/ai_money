import "@testing-library/jest-dom/vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, test, vi } from "vitest";
import { FullMarketWorkbench } from "./FullMarketWorkbench";

describe("FullMarketWorkbench", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  test("renders Rust DuckDB overview, loss effect index, and A-kill table", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/market/health")) {
        return new Response(
          JSON.stringify({
            ok: true,
            engine: "rust-axum-duckdb",
            read_only: true,
            duckdb_version: "v2.0.1",
            db_path: "data/market.duckdb",
            latest_trade_date: 20261218,
            tables_count: 22
          })
        );
      }
      if (url.includes("/api/market/overview")) {
        return new Response(
          JSON.stringify({
            ok: true,
            engine: "rust-axum-duckdb",
            as_of_date: 20261218,
            structure_warnings: [],
            latest: {
              trade_date: 20261218,
              cycle_state: "DIVERGENCE",
              cycle_label_cn: "分歧",
              up_count: 2100,
              down_count: 2400,
              up_ratio: 0.45,
              median_ret_1d: -0.002,
              total_amount: 1.45e12,
              limit_up_count: 42,
              limit_down_count: 8,
              first_board_count: 30,
              second_board_count: 8,
              third_plus_board_count: 4,
              max_streak: 3,
              first_to_second_rate: 0.227,
              second_to_third_rate: 0.333,
              prev_limit_up_next_ret: 0.022,
              above_ma20_ratio: 0.51,
              loss_effect_index: 30.62,
              profit_effect_index: 69.38,
              loss_regime: "MILD_ROTATION",
              loss_regime_cn: "温和分歧",
              a_kill_count: 28,
              recent_strong_count: 407,
              a_kill_avg_dd_5d: -0.2137,
              a_kill_worst_dd_5d: -0.4197,
              worst_a_kill_ts_code: "300949.SZ",
              worst_a_kill_name: "奥雅股份",
              recent_strong_limit_down_count: 1,
              recent_strong_one_word_ld_count: 0,
              score_akill_spread: 6.88,
              score_akill_depth: 15.16,
              score_nuclear_ld: 1.5,
              score_relay_loss: 0.0,
              score_streak_freeze: 7.07,
              rule_reason: "高位分歧"
            },
            series: []
          })
        );
      }
      if (url.includes("/api/market/loss-effect")) {
        return new Response(
          JSON.stringify({
            ok: true,
            as_of_date: 20261218,
            latest: null,
            series: [],
            top_a_kill_stocks: [
              {
                trade_date: 20261218,
                ts_code: "002685.SZ",
                symbol: "002685",
                name: "华东重机",
                board: "SZ_MAIN",
                close: 7.0,
                ret_1d: -0.0667,
                amount: 9.8e8,
                turnover_rate: 12.1,
                turnover_sum_5d: 55.2,
                dd_from_5d_high: -0.3476,
                dd_from_10d_high: -0.3476,
                dd_from_20d_high: -0.3476,
                hist_max_streak_20d: 2,
                limit_down_cnt_5d: 3,
                one_word_ld_cnt_5d: 1,
                down_limit_streak: 0,
                is_limit_down_today: false,
                is_one_word_ld_today: false,
                a_kill_severity: "EXTREME_A_KILL"
              }
            ],
            empirical_validation_2018_now: []
          })
        );
      }
      if (url.includes("/api/market/intraday/")) {
        return new Response(
          JSON.stringify({
            ok: true,
            source: "tencent_ifzq",
            ts_code: "000001.SH",
            tc_code: "sh000001",
            name: "上证指数",
            trade_date: "20261218",
            is_trading_session: false,
            price: 3400.0,
            prev_close: 3390.0,
            open: 3392.0,
            high: 3410.0,
            low: 3388.0,
            pct_chg: 0.29,
            total_amount: 5.5e11,
            points: [
              { time: "09:30", price: 3392.0, avg_price: 3392.0, volume_lots: 1000, cum_volume_lots: 1000, cum_amount: 1e8 },
              { time: "15:00", price: 3400.0, avg_price: 3396.0, volume_lots: 1200, cum_volume_lots: 2200, cum_amount: 2.2e8 }
            ]
          })
        );
      }
      return new Response(JSON.stringify({ ok: true }));
    });

    render(<FullMarketWorkbench />);

    await waitFor(() => {
      expect(screen.getByText("30.62")).toBeInTheDocument();
      expect(screen.getByText("华东重机")).toBeInTheDocument();
      expect(screen.getAllByText("-34.76%").length).toBeGreaterThanOrEqual(1);
    });
    expect(fetchMock).toHaveBeenCalled();
  });
});
