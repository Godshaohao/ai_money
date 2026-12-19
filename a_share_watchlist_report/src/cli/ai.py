import argparse
from typing import Sequence

from src.cli.json_contract import build_cli_response, emit_cli_response


TOOLS = [
    {
        "name": "app.status",
        "argv": ["python", "-m", "src.cli.app", "status", "--json"],
        "description": "读取本地应用、数据质量、报告产物和策略运行状态。",
        "output": "CLI JSON envelope with data.status, data.data_quality, data.strategy_latest_run",
    },
    {
        "name": "report.summary",
        "argv": ["python", "-m", "src.cli.report", "summary", "--json"],
        "description": "读取最新静态报告摘要和核心输出文件状态。",
        "output": "CLI JSON envelope with report summary data",
    },
    {
        "name": "report.run",
        "argv": ["python", "-m", "src.cli.report", "run", "--json"],
        "description": "运行本地报告生成流程。",
        "output": "CLI JSON envelope with generated output inventory",
    },
    {
        "name": "strategy.run",
        "argv": ["python", "-m", "src.cli.strategy", "run", "all", "--json"],
        "description": "运行本地策略复核，生成候选和证据。",
        "output": "CLI JSON envelope with run_id and candidate metrics",
    },
    {
        "name": "strategy.inspect",
        "argv": ["python", "-m", "src.cli.strategy", "inspect", "<symbol>", "--json"],
        "description": "读取单只股票的策略候选和证据。",
        "output": "CLI JSON envelope with candidates and evidence",
    },
    {
        "name": "strategy.export",
        "argv": ["python", "-m", "src.cli.strategy", "export", "--path", "output/strategy_candidates.csv", "--json"],
        "description": "导出最新策略候选表。",
        "output": "CLI JSON envelope with export path and row count",
    },
    {
        "name": "analysis.stock",
        "argv": ["python", "-m", "src.cli.analysis", "stock", "<symbol>", "--json"],
        "description": "生成单股复盘分析，包含涨停事件、板块梯队、策略证据和人工复核清单。",
        "output": "CLI JSON envelope with data.analysis sections",
    },
    {
        "name": "research.build",
        "argv": ["python", "-m", "src.cli.research", "build", "<symbol>", "--json"],
        "description": "生成单股投研复核 Markdown、上下文 JSON 和质量检查结果。",
        "output": "CLI JSON envelope with research artifacts and QA status",
    },
    {
        "name": "market.status",
        "argv": ["python", "-m", "src.cli.market", "status", "--json"],
        "description": "只读查看本地全市场 DuckDB 数据库状态、表元数据与覆盖范围。",
        "output": "CLI JSON envelope with db status, coverage, and table metadata",
    },
    {
        "name": "market.audit",
        "argv": ["python", "-m", "src.cli.market", "audit", "--json"],
        "description": "只读执行全市场 DuckDB 完整性、主键唯一性与数据质量审计。",
        "output": "CLI JSON envelope with audit pass/fail, pk_duplicate_counts, and anomalies",
    },
    {
        "name": "market.stock",
        "argv": ["python", "-m", "src.cli.market", "stock", "<symbol>", "--days", "30", "--json"],
        "description": "只读查询个股主数据、所属板块快照及近期复权/涨跌停行情。",
        "output": "CLI JSON envelope with stock, boards, and enriched daily bars",
    },
    {
        "name": "market.board",
        "argv": ["python", "-m", "src.cli.market", "board", "<name_or_code>", "--days", "20", "--json"],
        "description": "只读查询板块日线行情及最新快照成分股列表。",
        "output": "CLI JSON envelope with board, bars, and latest snapshot members",
    },
    {
        "name": "market.sql",
        "argv": ["python", "-m", "src.cli.market", "sql", "<READ_ONLY_SQL>", "--limit", "100", "--json"],
        "description": "只读执行受控 SELECT/WITH SQL 查询本地全市场 DuckDB。",
        "output": "CLI JSON envelope with columns, row_count, and rows",
    },
    {
        "name": "market.factors",
        "argv": ["python", "-m", "src.cli.market", "factors", "<symbol>", "--days", "20", "--json"],
        "description": "只读查询个股 L2 确定性量化因子序列与指标字典。",
        "output": "CLI JSON envelope with stock, latest, history, and factor_dictionary",
    },
    {
        "name": "market.scan",
        "argv": ["python", "-m", "src.cli.market", "scan", "--date", "latest", "--sort", "ret_20d", "--limit", "30", "--json"],
        "description": "按确定性量化因子（成交额、收益率、均线、突破等）扫描全市场。",
        "output": "CLI JSON envelope with trade_date, total_matched, and items",
    },
    {
        "name": "market.sentiment",
        "argv": ["python", "-m", "src.cli.market", "sentiment", "--days", "20", "--json"],
        "description": "查询全市场广度、成交额、涨跌停、连板晋级率与盈利效应序列。",
        "output": "CLI JSON envelope with latest and series",
    },
    {
        "name": "market.rotation",
        "argv": ["python", "-m", "src.cli.market", "rotation", "--board-type", "industry", "--days", "10", "--top", "20", "--json"],
        "description": "查询板块5日/20日强度排名、加速跃升、点时成分广度与轮动轨迹。",
        "output": "CLI JSON envelope with top_strength_5d, top_accelerating_5d, and trajectory_top10",
    },
    {
        "name": "market.ladder",
        "argv": ["python", "-m", "src.cli.market", "ladder", "--date", "latest", "--json"],
        "description": "查询当日全市场涨停连板梯队、晋级情况与封板明细。",
        "output": "CLI JSON envelope with streak_tiers and items",
    },
    {
        "name": "market.review",
        "argv": ["python", "-m", "src.cli.market", "review", "--date", "latest", "--json"],
        "description": "生成每日盘后复盘结构化数据包（情绪、行业/概念轮动、涨停梯队、成交/突破前排与覆盖声明）。",
        "output": "CLI JSON envelope with coverage, missing_info, sentiment, rotation, ladder, and leaders",
    },
    {
        "name": "market.cycle",
        "argv": ["python", "-m", "src.cli.market", "cycle", "--days", "20", "--json"],
        "description": "查询 L3 市场情绪周期分类（冰点/修复/发酵/高潮/分歧/退潮）与可选历史实证统计。",
        "output": "CLI JSON envelope with latest cycle_state, rule_reason, and series",
    },
    {
        "name": "market.board-states",
        "argv": ["python", "-m", "src.cli.market", "board-states", "--board-type", "industry", "--json"],
        "description": "查询 L3 板块五维轮动状态（持续主线/启动加速/分歧回流/高位退潮）及历史超额验证。",
        "output": "CLI JSON envelope with state_distribution and items",
    },
    {
        "name": "market.leaders",
        "argv": ["python", "-m", "src.cli.market", "leaders", "--role", "all", "--json"],
        "description": "查询 L3 六类客观龙头复核候选（高度/板块/容量/趋势/先锋/补涨）及风险标签（仅分析不构成买卖建议）。",
        "output": "CLI JSON envelope with role_counts, missing_info, and candidate items",
    },
    {
        "name": "market.backtest",
        "argv": ["python", "-m", "src.cli.market", "backtest", "--strategy", "pullback_low_absorb", "--start", "20200101", "--hold-days", "3", "--json"],
        "description": "运行遵守 A 股 T+1、一字涨跌停拦截、停牌与双边成本约束的历史策略回测（含分情绪周期与样本内外拆分）。",
        "output": "CLI JSON envelope with execution_audit, overall, in_sample, out_of_sample, and by_market_cycle",
    },
    {
        "name": "market.leader-packet",
        "argv": ["python", "-m", "src.cli.market", "leader-packet", "--date", "latest", "--json"],
        "description": "为 a-share-leader V2.2 Skill 生成完整确定性数据包（数据门禁、亏钱效应指数与A杀幅度、9大固定方向、概念去重、二进三完整母集、老龙回流与20cm弹性池）。",
        "output": "CLI JSON envelope with data_gate, dragon_feedback, fixed_nine_domains, concept_dedup_audit, streak_promotion_audit, old_dragon_reflow, and gem_elastic_watchlist",
    },
    {
        "name": "market.dragon-feedback",
        "argv": ["python", "-m", "src.cli.market", "dragon-feedback", "--days", "20", "--top-akill", "15", "--json"],
        "description": "只读查询 L3 亏钱效应指数（0-100 高位负反馈指数及5项分项分）与近期强势股 A 杀幅度（5/10/20日后复权回撤、连跌停与一字核按钮）及可选历史实证。",
        "output": "CLI JSON envelope with latest dragon_bearish_index, series, and top_a_kill_stocks",
    },
]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AI Agent 工具清单 CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)
    manifest_parser = subparsers.add_parser("manifest", help="输出 AI 可调用 CLI 工具清单")
    manifest_parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)
    if args.command == "manifest":
        response = build_cli_response(
            command="ai.manifest",
            ok=True,
            data={
                "tools": TOOLS,
                "notes": [
                    "所有工具只输出投研复核数据和证据。",
                    "AI Agent 不应把输出解释为交易指令。",
                ],
            },
        )
        emit_cli_response(response, as_json=args.as_json)
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
