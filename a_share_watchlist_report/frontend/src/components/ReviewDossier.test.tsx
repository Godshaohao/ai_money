import "@testing-library/jest-dom/vitest";
import { render, screen } from "@testing-library/react";
import { describe, expect, test, vi } from "vitest";
import { ReviewDossier } from "./ReviewDossier";

describe("ReviewDossier", () => {
  test("opens an immediate loading state while a stock review is fetched", () => {
    render(
      <ReviewDossier
        securityDetail={null}
        stockAnalysis={null}
        stockChart={null}
        stockResearch={null}
        strategyDetail={null}
        loading={{ symbol: "603538", label: "个股复盘" }}
        onClose={vi.fn()}
      />
    );

    expect(screen.getByLabelText("个股复盘档案")).toBeInTheDocument();
    expect(screen.getByText("正在加载个股复盘")).toBeInTheDocument();
    expect(screen.getByText("603538")).toBeInTheDocument();
  });
});
