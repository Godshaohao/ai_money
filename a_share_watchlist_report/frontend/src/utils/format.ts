export function isNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

export function formatAmount(value: number): string {
  if (!Number.isFinite(value) || value <= 0) return "-";
  if (value >= 100_000_000) return `${(value / 100_000_000).toFixed(2)} 亿`;
  if (value >= 10_000) return `${(value / 10_000).toFixed(2)} 万`;
  return String(value);
}

export function numericValue(value: string | number | boolean | null | undefined): number | null {
  if (value === null || value === undefined || value === "") return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

export function valueText(value: unknown): string {
  if (value === null || value === undefined || value === "") return "-";
  return String(value);
}

export function metricText(value: string | number | boolean | null | undefined): string {
  if (value === null || value === undefined || value === "") return "-";
  return String(value);
}

export function sourceStateLabel(value: string | number | boolean | null | undefined): string {
  if (value === "CACHE_FALLBACK") return "本地缓存降级";
  if (value === "LIVE_OK") return "实时接口正常";
  if (value === "DATA_ISSUE") return "数据质量待复核";
  return valueText(value);
}

export function asRecord(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

export function asRecordArray(value: unknown): Record<string, unknown>[] {
  return Array.isArray(value)
    ? value.filter((item): item is Record<string, unknown> =>
        item !== null && typeof item === "object" && !Array.isArray(item)
      )
    : [];
}

export function asTextList(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.map((item) => valueText(item)).filter((item) => item !== "-");
}

export function researchStatusLabel(value: unknown): string {
  const text = valueText(value);
  const labels: Record<string, string> = {
    active_review: "复核中",
    watch_review: "观察复核",
    risk_review: "风险复核",
    data_review: "数据复核",
    observed: "已发生",
    available: "可用",
    missing: "缺失",
    partial: "部分可用",
  };
  return labels[text] ?? text;
}

export function markdownSections(markdown: string): { title: string; lines: string[] }[] {
  const sections: { title: string; lines: string[] }[] = [];
  let current: { title: string; lines: string[] } | null = null;
  for (const rawLine of markdown.split("\n")) {
    const line = rawLine.trim();
    if (!line || line.startsWith(">")) continue;
    if (line.startsWith("# ")) {
      current = { title: line.slice(2).trim(), lines: [] };
      sections.push(current);
      continue;
    }
    if (line.startsWith("## ")) {
      current = { title: line.slice(3).trim(), lines: [] };
      sections.push(current);
      continue;
    }
    if (line.startsWith("### ")) {
      current = { title: line.slice(4).trim(), lines: [] };
      sections.push(current);
      continue;
    }
    if (current === null) {
      current = { title: "报告正文", lines: [] };
      sections.push(current);
    }
    current.lines.push(line);
  }
  return sections.filter((section) => section.title || section.lines.length);
}

export function cleanMarkdownLine(value: string): string {
  return value.replace(/`/g, "");
}

export function strategyFactors(
  row: Record<string, string | number | boolean | null>,
): { label: string; value: string }[] {
  return [
    { label: "数据可信度", value: scoreText(row.data_confidence_score, 20) },
    { label: "板面质量", value: scoreText(row.board_quality_score, 35) },
    { label: "题材地位", value: scoreText(row.theme_position_score, 25) },
    { label: "风险惩罚", value: scoreText(row.risk_penalty_score, 60) },
    { label: "市场环境", value: valueText(row.market_context) },
    { label: "涨停强度", value: valueText(row.limit_up_strength) },
    { label: "连板分", value: valueText(row.streak_score) },
    { label: "封板质量", value: valueText(row.board_quality) },
    { label: "流动性", value: valueText(row.liquidity_score) },
    { label: "隔夜风险", value: valueText(row.overnight_risk) },
    { label: "数据质量", value: valueText(row.data_quality_score) }
  ].filter((factor) => factor.value !== "-");
}

export function scoreText(value: string | number | boolean | null | undefined, maxScore: number): string {
  if (value === null || value === undefined || value === "") return "-";
  return `${value}/${maxScore}`;
}
