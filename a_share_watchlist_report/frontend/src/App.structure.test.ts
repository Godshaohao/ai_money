import { describe, expect, test } from "vitest";
import appSource from "./App.tsx?raw";


describe("App structure", () => {
  test("keeps heavy detail components outside App.tsx", () => {
    expect(appSource).not.toContain("function ResearchReportPanel");
    expect(appSource).not.toContain("function ScoreBreakdownChart");
  });
});
