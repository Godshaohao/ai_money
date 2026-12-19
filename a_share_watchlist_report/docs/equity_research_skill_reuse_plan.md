# Equity Research Skill Reuse Loop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Absorb the useful discipline from `rollingSirius/equity-research-skill` into `ai_money` as a V4.5 single-stock research module after candidate selection.

**Architecture:** Keep the current A-share scanner, theme-ladder workbench, FastAPI API, React UI, SQLite strategy repository, and CSV/parquet snapshots. Add an isolated `src/research/` workflow and `src/valuation/` calculators that generate one-symbol research artifacts from existing snapshots and explicit assumptions. Do not turn the research skill into the market scanner, backtest engine, broker connector, or dashboard foundation.

**Tech Stack:** Python, pandas, pyyaml, jinja2, pytest, FastAPI, React, TypeScript, Vitest, SQLite, local Markdown/JSON/CSV outputs.

## Global Constraints

- Analysis-only output: no `BUY`, `SELL`, target price, broker order, or automated trading output.
- Single-stock research only: never run DCF or deep research across the full market in this module.
- Every factual field must carry source name, source date, and generated timestamp where available.
- Missing data must be shown as `未获取到`; do not silently fill with `0`, `-`, or inferred values.
- Conflicting values must be preserved in `source_log.json` with an explicit selected value and reason.
- Initial execution uses existing local snapshots; new live data sources require their own later loop and tests.
- Valuation output is a research-only value range and implied-assumption check, not an investment action.
- UI copy is Chinese except professional terms such as DCF, WACC, SOTP, PE, PB, API, CLI, JSON.
- Preserve MIT attribution if code or structure is copied from `rollingSirius/equity-research-skill`.

---

## Requirement Grill Result

Target user: personal A-share research user who already has a candidate from watchlist, limit-up review, or theme-ladder workflow.

Review scenario: after a stock is selected, the user wants a deeper one-stock research package with source discipline, valuation assumptions, risks, and monitoring points.

Main judgement: whether the stock deserves continued manual research and what evidence gaps remain.

Next action: read the generated Markdown report, inspect assumptions, update manual assumptions, or return to the watchlist.

Current data: `output/watchlist.csv`, `output/limit_up_pool.csv`, `output/limit_up_strategy_review.csv`, `output/dragon_tiger.csv`, `data/prices.parquet`, SQLite strategy snapshots, `universe.csv`, and existing stock-analysis API payloads.

Minimum output: `research_report.md`, `source_log.json`, `quality_check.json`, and optional valuation files for one selected symbol.

Risk if not done now: the product can scan and score candidates, but the “why continue researching this stock” layer remains thin and mixes facts with judgement.

Classification: CLEAR_FOR_PONYTAIL

## Architecture Grill Result

Proposed architecture: Add a V4.5 single-stock research workflow with source logs, Markdown reports, valuation scripts, CLI, API, and frontend entry point.

Decision: SHRINK

Main judgement affected: single-stock research quality after candidate discovery.

Evidence of necessity: user repeatedly asks for richer strategy explanation, useful evidence, better reports, and maturity from open-source research workflows.

Complexity introduced: new research service boundary, generated report artifacts, valuation assumptions, and quality checks.

Simpler substitute: build pure Python report generation from existing snapshots first; add live filing/news/analyst adapters only after artifact contracts are stable.

Forbidden architecture: replacing scanner with a generic agent skill, adding broker API, adding all-market DCF, adding ML report generation, adding auto-refresh research jobs.

Allowed current architecture: explicit CLI command generates one-symbol artifacts; FastAPI reads generated artifacts; React links/render summaries.

## Algorithm Grill Result

Proposed algorithm: research conclusion labels and valuation calibration inspired by equity-research-skill.

Decision: SHRINK_TO_RULE

Main judgement affected: whether a one-stock report is complete enough for manual review.

Baseline rule/table alternative: deterministic report sections, explicit evidence tables, source coverage counts, scripted DCF/reverse DCF from assumptions JSON.

Validation evidence: no labeled training set or expert-validated model exists in this repo.

Failure risk: overconfident labels can mislead a user into treating research text as advice.

Explainability: every label must list the facts and assumptions used.

Allowed current logic: WATCH / REVIEW / RISK_REVIEW / EXCLUDE style review states, source coverage checks, value-range calibration from scripts.

Forbidden algorithmic expansion: LLM investment conclusions, price targets, hidden scoring formulas, machine-learning recommendations.

---

## Loop Roadmap

### Loop 1: Research Policy And Attribution

**Files:**
- Create: `references/equity_research_template.md`
- Create: `references/data_source_policy.md`
- Create: `references/valuation_policy.md`
- Create: `references/cn_hk_market_policy.md`
- Modify: `README.md`

**Interfaces:**
- Consumes: the attached reuse assessment and current project constraints.
- Produces: policy files later tasks can cite from tests and generated report footers.

- [ ] **Step 1: Write documentation contract test**

Create `tests/test_research_policy_docs.py`:

```python
from pathlib import Path


def test_research_policy_documents_define_boundaries() -> None:
    root = Path("references")
    required = [
        "equity_research_template.md",
        "data_source_policy.md",
        "valuation_policy.md",
        "cn_hk_market_policy.md",
    ]
    for name in required:
        text = (root / name).read_text(encoding="utf-8")
        assert "事实" in text
        assert "判断" in text
        assert "未获取到" in text
        assert "BUY" not in text
        assert "SELL" not in text
```

- [ ] **Step 2: Run the test to verify it fails**

Run:

```bash
.venv/bin/python -m pytest tests/test_research_policy_docs.py -q
```

Expected: FAIL because the four policy files do not exist.

- [ ] **Step 3: Create policy documents**

Create `references/equity_research_template.md` with this A-share nine-section structure:

```markdown
# 单股深研报告模板

## 1. 一页速览
- 标的、行业、生成时间、数据截至日期
- 复核状态：WATCH / REVIEW / RISK_REVIEW / EXCLUDE
- 事实摘要
- 系统规则判断
- 未获取到的数据

## 2. 业务与题材位置
- 主营业务：未获取到时写未获取到
- 所属题材梯队
- 核心/跟随/修复/滞后定位

## 3. 行业与竞争
- 行业位置
- 可比公司：未获取到时写未获取到

## 4. 财务质量
- 收入、利润、现金流、负债
- 数据缺口必须显式列出

## 5. 技术面与资金面
- 价格、MA、成交额、涨停事件、龙虎榜

## 6. 估值与隐含假设
- DCF / 反向 DCF / 相对估值
- 估值仅为研究区间，不是目标价

## 7. 催化剂与风险事件
- 催化剂事实
- 风险事实

## 8. 观察结论
- 只能使用 WATCH / REVIEW / RISK_REVIEW / EXCLUDE
- 事实与判断分离

## 9. 监控指标
- 3 到 5 个后续人工复核指标
```

Create `references/data_source_policy.md` with:

```markdown
# 数据源纪律

- 行情与涨停：首选当前本地 AKShare / EastMoney 快照。
- 财报：V4.5 初版不新增 live adapter；未接入时写未获取到。
- 新闻与催化剂：V4.5 初版不进入扫描打分；只允许进入单股深研附件。
- 每个字段必须记录 source_name、source_url、as_of_date、observed_at。
- 冲突数据必须保留全部候选值、采信值和采信理由。
- 工具不可用时不静默替换数据源，写入 source_log.json。
```

Create `references/valuation_policy.md` with:

```markdown
# 估值纪律

- DCF 必须由脚本计算，禁止心算。
- 假设必须写入 valuation_assumptions.json。
- 输出字段使用 research_value_low、research_value_high、implied_growth，不使用 target_price。
- 结论只允许：估值假设保守、估值假设中性、估值假设激进、估值数据不足。
- 估值是复核工具，不是交易建议。
```

Create `references/cn_hk_market_policy.md` with:

```markdown
# A 股 / 港股口径

- A 股代码使用 6 位代码；港股代码使用 5 位代码。
- A 股有涨跌停与 T+1；港股无涨跌停。
- A/H 溢价公式：A 股价格 × CNY→HKD 汇率 ÷ H 股价格 - 1。
- V4.5 初版只记录规则，不自动拉取 H 股数据。
- A/H 模块缺数据时写未获取到。
```

- [ ] **Step 4: Add README pointer**

Add a short README section:

```markdown
### V4.5 单股深研边界

单股深研模块参考 equity-research-skill 的研究纪律，但只作为候选股后的研究流程，不替代全市场扫描、题材梯队、策略候选或 dashboard。输出保持分析用途，不提供 BUY / SELL / 目标价 / 自动交易。
```

- [ ] **Step 5: Run verification**

Run:

```bash
.venv/bin/python -m pytest tests/test_research_policy_docs.py -q
```

Expected: PASS.

### Loop 2: Source Log And Reconciliation Contract

**Files:**
- Create: `src/research/__init__.py`
- Create: `src/research/source_log.py`
- Test: `tests/test_research_source_log.py`

**Interfaces:**
- Produces: `SourceEntry`, `make_source_entry()`, `select_source_value()`.
- Later loops consume selected source dictionaries for `source_log.json`.

- [ ] **Step 1: Write failing test**

Create `tests/test_research_source_log.py`:

```python
from src.research.source_log import make_source_entry, select_source_value


def test_source_log_keeps_timestamp_and_conflict_reason() -> None:
    primary = make_source_entry(
        field="close",
        value=39.0,
        source_name="AKShare stock_zh_a_hist",
        source_url="local_snapshot:data/prices.parquet",
        as_of_date="2026-07-15",
        observed_at="2026-07-18T09:00:00+08:00",
    )
    secondary = make_source_entry(
        field="close",
        value=38.8,
        source_name="manual_check",
        source_url="manual",
        as_of_date="2026-07-15",
        observed_at="2026-07-18T09:05:00+08:00",
    )

    selected = select_source_value(
        field="close",
        entries=[secondary, primary],
        preferred_source="AKShare stock_zh_a_hist",
        reason="本地行情快照为当前系统行情口径",
    )

    assert selected["selected_value"] == 39.0
    assert selected["selected_source"] == "AKShare stock_zh_a_hist"
    assert selected["conflicts"][0]["value"] == 38.8
    assert selected["reason"] == "本地行情快照为当前系统行情口径"
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
.venv/bin/python -m pytest tests/test_research_source_log.py -q
```

Expected: FAIL because `src.research.source_log` does not exist.

- [ ] **Step 3: Implement source log**

Create `src/research/source_log.py`:

```python
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class SourceEntry:
    field: str
    value: Any
    source_name: str
    source_url: str
    as_of_date: str
    observed_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def make_source_entry(
    *,
    field: str,
    value: Any,
    source_name: str,
    source_url: str,
    as_of_date: str,
    observed_at: str,
) -> dict[str, Any]:
    return SourceEntry(field, value, source_name, source_url, as_of_date, observed_at).to_dict()


def select_source_value(
    *,
    field: str,
    entries: list[dict[str, Any]],
    preferred_source: str,
    reason: str,
) -> dict[str, Any]:
    selected = next((entry for entry in entries if entry["source_name"] == preferred_source), entries[0] if entries else {})
    conflicts = [
        entry for entry in entries
        if entry.get("field") == field and entry.get("value") != selected.get("value")
    ]
    return {
        "field": field,
        "selected_value": selected.get("value"),
        "selected_source": selected.get("source_name", ""),
        "reason": reason,
        "entries": entries,
        "conflicts": conflicts,
    }
```

- [ ] **Step 4: Run verification**

Run:

```bash
.venv/bin/python -m pytest tests/test_research_source_log.py -q
```

Expected: PASS.

### Loop 3: Research Context From Existing Snapshots

**Files:**
- Create: `src/research/context.py`
- Test: `tests/test_research_context.py`

**Interfaces:**
- Consumes: `output/*.csv`, `data/prices.parquet`, and `src.stock_analysis.build_stock_analysis()`.
- Produces: `build_research_context(symbol: str, output_dir: Path, db_path: Path, data_dir: Path) -> dict`.

- [ ] **Step 1: Write failing test**

Create `tests/test_research_context.py`:

```python
from pathlib import Path

import pandas as pd

from backend.db.schema import initialize_database
from src.research.context import build_research_context


def test_build_research_context_uses_existing_snapshots(tmp_path: Path) -> None:
    output_dir = tmp_path / "output"
    data_dir = tmp_path / "data"
    output_dir.mkdir()
    data_dir.mkdir()
    db_path = data_dir / "workbench.sqlite"
    initialize_database(db_path)
    pd.DataFrame([
        {
            "symbol": "603538",
            "name": "美诺华",
            "industry": "化学制药",
            "close": 39.0,
            "momentum_12m": 1.13,
            "momentum_6m": 1.24,
            "above_ma200": True,
            "max_drawdown_60d": -0.36,
            "avg_amount_20d": 971408490.6,
            "rank": 9,
            "reason": "进入观察：价格在 MA200 上方。",
        }
    ]).to_csv(output_dir / "watchlist.csv", index=False)
    pd.DataFrame([
        {
            "symbol": "603538",
            "name": "美诺华",
            "trade_date": "2026-07-15",
            "close": 39.0,
            "change_pct": 10.01,
            "amount": 3865780272,
            "turnover_rate": 30.43,
            "seal_amount": 106814370,
            "first_limit_time": "095838",
            "last_limit_time": "144353",
            "break_count": 3,
            "limit_up_stats": "4/2",
            "streak_count": 1,
            "industry": "化学制药",
        }
    ]).to_csv(output_dir / "limit_up_pool.csv", index=False)
    pd.DataFrame(columns=["symbol", "name", "trade_date", "review_score", "review_label"]).to_csv(
        output_dir / "limit_up_strategy_review.csv",
        index=False,
    )
    pd.DataFrame(columns=["symbol", "name", "industry", "exclude_reason"]).to_csv(
        output_dir / "excluded_stocks.csv",
        index=False,
    )
    pd.DataFrame(columns=["symbol", "name", "trade_date", "net_buy_amount"]).to_csv(
        output_dir / "dragon_tiger.csv",
        index=False,
    )
    pd.DataFrame([
        {
            "date": "2026-07-15",
            "symbol": "603538",
            "open": 35.0,
            "high": 39.0,
            "low": 34.8,
            "close": 39.0,
            "amount": 3865780272,
            "volume": 1000,
        }
    ]).to_parquet(data_dir / "prices.parquet", index=False)

    context = build_research_context("603538", output_dir=output_dir, db_path=db_path, data_dir=data_dir)

    assert context["symbol"] == "603538"
    assert context["identity"]["name"] == "美诺华"
    assert context["watchlist"]["rank"] == 9
    assert context["stock_analysis"]["stock_position_narrative"]["label"] in {"题材代表股", "滞后观察股"}
    assert context["source_log"]["fields"]["watchlist.rank"]["selected_value"] == 9
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
.venv/bin/python -m pytest tests/test_research_context.py -q
```

Expected: FAIL because `src.research.context` does not exist.

- [ ] **Step 3: Implement minimal context builder**

Create `src/research/context.py`:

```python
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from src.research.source_log import make_source_entry, select_source_value
from src.stock_analysis import build_stock_analysis


def build_research_context(symbol: str, output_dir: Path, db_path: Path, data_dir: Path) -> dict[str, Any]:
    normalized_symbol = str(symbol).zfill(6)
    watchlist = _symbol_row(Path(output_dir) / "watchlist.csv", normalized_symbol)
    analysis = build_stock_analysis(normalized_symbol, output_dir=Path(output_dir), db_path=Path(db_path))
    observed_at = datetime.now().astimezone().isoformat(timespec="seconds")
    source_fields: dict[str, Any] = {}
    if watchlist:
        entry = make_source_entry(
            field="watchlist.rank",
            value=watchlist.get("rank"),
            source_name="local output/watchlist.csv",
            source_url="local_snapshot:output/watchlist.csv",
            as_of_date=str(watchlist.get("date") or watchlist.get("trade_date") or ""),
            observed_at=observed_at,
        )
        source_fields["watchlist.rank"] = select_source_value(
            field="watchlist.rank",
            entries=[entry],
            preferred_source="local output/watchlist.csv",
            reason="观察池排名来自当前本地输出快照",
        )
    return {
        "symbol": normalized_symbol,
        "identity": analysis.get("identity", {}),
        "watchlist": watchlist,
        "stock_analysis": analysis,
        "source_log": {"generated_at": observed_at, "fields": source_fields},
        "data_dir": str(data_dir),
    }


def _symbol_row(path: Path, symbol: str) -> dict[str, Any]:
    if not path.exists():
        return {}
    frame = pd.read_csv(path, dtype={"symbol": "string"})
    if frame.empty or "symbol" not in frame.columns:
        return {}
    frame["symbol"] = frame["symbol"].astype(str).str.zfill(6)
    rows = frame.loc[frame["symbol"] == symbol]
    if rows.empty:
        return {}
    safe = rows.iloc[0].where(pd.notna(rows.iloc[0]), None)
    return {key: value.item() if hasattr(value, "item") else value for key, value in safe.to_dict().items()}
```

- [ ] **Step 4: Run verification**

Run:

```bash
.venv/bin/python -m pytest tests/test_research_context.py -q
```

Expected: PASS.

### Loop 4: Markdown Research Report

**Files:**
- Create: `templates/equity_research_report.md.j2`
- Create: `src/research/report_builder.py`
- Test: `tests/test_research_report_builder.py`

**Interfaces:**
- Consumes: `build_research_context()` output.
- Produces: `render_research_report(context: dict) -> str`.

- [ ] **Step 1: Write failing test**

Create `tests/test_research_report_builder.py`:

```python
from src.research.report_builder import render_research_report


def test_render_research_report_separates_facts_judgement_and_missing_data() -> None:
    markdown = render_research_report(
        {
            "symbol": "603538",
            "identity": {"name": "美诺华", "industry": "化学制药"},
            "watchlist": {"rank": 9, "reason": "进入观察：价格在 MA200 上方。"},
            "stock_analysis": {
                "stock_position_narrative": {
                    "label": "题材代表股",
                    "verdict": "代表股但分歧高，优先复核回封质量",
                    "summary": "美诺华 在 化学制药 梯队中属于题材代表股。",
                    "evidence_items": [
                        {"label": "板块宽度", "value": "涨停 9 只", "note": "首板 7；二板 1；高标 1"}
                    ],
                    "risk_notes": ["个股或板块分歧高，必须复核炸板次数、回封时间和封单变化。"],
                },
                "data_quality": {"ok": True, "flags": []},
            },
            "source_log": {"generated_at": "2026-07-18T09:00:00+08:00", "fields": {}},
        }
    )

    assert "# 603538 美诺华 单股深研报告" in markdown
    assert "## 事实摘要" in markdown
    assert "## 系统规则判断" in markdown
    assert "## 未获取到的数据" in markdown
    assert "财务质量：未获取到" in markdown
    assert "BUY" not in markdown
    assert "SELL" not in markdown
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
.venv/bin/python -m pytest tests/test_research_report_builder.py -q
```

Expected: FAIL because `src.research.report_builder` does not exist.

- [ ] **Step 3: Implement template and renderer**

Create `templates/equity_research_report.md.j2`:

```jinja
# {{ symbol }} {{ identity.name or "" }} 单股深研报告

生成时间：{{ source_log.generated_at }}

## 1. 一页速览

复核状态：{{ stock_analysis.stock_position_narrative.label }}

## 事实摘要

- 行业：{{ identity.industry or "未获取到" }}
- 观察池：{{ watchlist.reason or "未获取到" }}

## 系统规则判断

{{ stock_analysis.stock_position_narrative.verdict }}

{{ stock_analysis.stock_position_narrative.summary }}

{% for item in stock_analysis.stock_position_narrative.evidence_items %}
- {{ item.label }}：{{ item.value }}（{{ item.note }}）
{% endfor %}

## 2. 业务与题材位置

主营业务：未获取到

## 3. 行业与竞争

行业竞争：未获取到

## 4. 财务质量

财务质量：未获取到

## 5. 技术面与资金面

{% for note in stock_analysis.stock_position_narrative.risk_notes %}
- {{ note }}
{% endfor %}

## 6. 估值与隐含假设

估值数据：未获取到

## 7. 催化剂与风险事件

催化剂：未获取到

## 8. 观察结论

仅用于 WATCH / REVIEW / RISK_REVIEW / EXCLUDE 复核，不提供交易指令。

## 9. 监控指标

- 数据质量变化
- 题材梯队高度
- 炸板与回封质量

## 未获取到的数据

- 主营业务
- 行业竞争
- 财务质量
- 催化剂
```

Create `src/research/report_builder.py`:

```python
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined


def render_research_report(context: dict[str, Any]) -> str:
    env = Environment(
        loader=FileSystemLoader(str(Path("templates"))),
        undefined=StrictUndefined,
        autoescape=False,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    template = env.get_template("equity_research_report.md.j2")
    return template.render(**context)
```

- [ ] **Step 4: Run verification**

Run:

```bash
.venv/bin/python -m pytest tests/test_research_report_builder.py -q
```

Expected: PASS.

### Loop 5: DCF And Reverse DCF Calculators

**Files:**
- Create: `src/valuation/__init__.py`
- Create: `src/valuation/dcf.py`
- Create: `src/valuation/reverse_dcf.py`
- Create: `src/valuation/calibration.py`
- Test: `tests/test_valuation.py`

**Interfaces:**
- Produces: `run_dcf(assumptions: dict) -> dict`, `run_reverse_dcf(assumptions: dict) -> dict`, `calibrate_value_range(summary: dict) -> dict`.

- [ ] **Step 1: Write failing test**

Create `tests/test_valuation.py`:

```python
from src.valuation.calibration import calibrate_value_range
from src.valuation.dcf import run_dcf
from src.valuation.reverse_dcf import run_reverse_dcf


def test_dcf_and_reverse_dcf_are_scripted_and_research_only() -> None:
    assumptions = {
        "current_price": 39.0,
        "shares_outstanding": 100.0,
        "free_cash_flow": 120.0,
        "growth_rates": [0.10, 0.08, 0.05],
        "terminal_growth": 0.025,
        "discount_rate": 0.10,
        "net_debt": 500.0,
    }

    dcf = run_dcf(assumptions)
    reverse = run_reverse_dcf({**assumptions, "market_cap": 3900.0})
    calibrated = calibrate_value_range({"dcf": dcf, "reverse_dcf": reverse})

    assert dcf["research_value_low"] > 0
    assert dcf["research_value_high"] >= dcf["research_value_low"]
    assert "target_price" not in dcf
    assert reverse["implied_growth"] is not None
    assert calibrated["valuation_label"] in {
        "估值假设保守",
        "估值假设中性",
        "估值假设激进",
        "估值数据不足",
    }
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
.venv/bin/python -m pytest tests/test_valuation.py -q
```

Expected: FAIL because valuation modules do not exist.

- [ ] **Step 3: Implement minimal calculators**

Implement deterministic scripts with no external data fetch:

```python
# src/valuation/dcf.py
def run_dcf(assumptions: dict) -> dict:
    fcf = float(assumptions["free_cash_flow"])
    discount = float(assumptions["discount_rate"])
    terminal_growth = float(assumptions["terminal_growth"])
    shares = float(assumptions["shares_outstanding"])
    net_debt = float(assumptions.get("net_debt", 0))
    value = 0.0
    for year, growth in enumerate(assumptions["growth_rates"], start=1):
        fcf *= 1 + float(growth)
        value += fcf / ((1 + discount) ** year)
    terminal = fcf * (1 + terminal_growth) / (discount - terminal_growth)
    value += terminal / ((1 + discount) ** len(assumptions["growth_rates"]))
    equity_value = max(0.0, value - net_debt)
    per_share = equity_value / shares if shares else 0.0
    return {
        "research_value_low": round(per_share * 0.85, 2),
        "research_value_mid": round(per_share, 2),
        "research_value_high": round(per_share * 1.15, 2),
        "method": "three_stage_dcf",
    }
```

```python
# src/valuation/reverse_dcf.py
def run_reverse_dcf(assumptions: dict) -> dict:
    market_cap = float(assumptions["market_cap"])
    fcf = float(assumptions["free_cash_flow"])
    years = max(1, len(assumptions.get("growth_rates", [])))
    implied_growth = (market_cap / max(fcf, 1.0)) ** (1 / years) - 1
    return {"implied_growth": round(implied_growth, 4), "method": "reverse_dcf"}
```

```python
# src/valuation/calibration.py
def calibrate_value_range(summary: dict) -> dict:
    dcf = summary.get("dcf", {})
    reverse = summary.get("reverse_dcf", {})
    if not dcf or reverse.get("implied_growth") is None:
        return {"valuation_label": "估值数据不足"}
    implied_growth = float(reverse["implied_growth"])
    if implied_growth > 0.30:
        label = "估值假设激进"
    elif implied_growth < 0.05:
        label = "估值假设保守"
    else:
        label = "估值假设中性"
    return {"valuation_label": label}
```

- [ ] **Step 4: Run verification**

Run:

```bash
.venv/bin/python -m pytest tests/test_valuation.py -q
```

Expected: PASS.

### Loop 6: Research Quality Check

**Files:**
- Create: `src/research/quality_check.py`
- Test: `tests/test_research_quality_check.py`

**Interfaces:**
- Consumes: research context, rendered Markdown, valuation summary.
- Produces: `run_research_quality_check(context: dict, markdown: str, valuation: dict | None) -> dict`.

- [ ] **Step 1: Write failing test**

Create `tests/test_research_quality_check.py`:

```python
from src.research.quality_check import run_research_quality_check


def test_quality_check_blocks_forbidden_outputs_and_missing_sources() -> None:
    result = run_research_quality_check(
        context={"source_log": {"fields": {}}},
        markdown="结论：BUY\n财务质量：未获取到",
        valuation=None,
    )

    assert result["ok"] is False
    assert "FORBIDDEN_OUTPUT" in result["errors"]
    assert "SOURCE_COVERAGE_LOW" in result["warnings"]
    assert "VALUATION_NOT_RUN" in result["warnings"]
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
.venv/bin/python -m pytest tests/test_research_quality_check.py -q
```

Expected: FAIL because `src.research.quality_check` does not exist.

- [ ] **Step 3: Implement quality check**

Create `src/research/quality_check.py`:

```python
FORBIDDEN_TERMS = ["BUY", "SELL", "target_price", "自动交易", "券商下单"]


def run_research_quality_check(context: dict, markdown: str, valuation: dict | None) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    if any(term in markdown for term in FORBIDDEN_TERMS):
        errors.append("FORBIDDEN_OUTPUT")
    fields = (context.get("source_log") or {}).get("fields") or {}
    if len(fields) < 1:
        warnings.append("SOURCE_COVERAGE_LOW")
    if valuation is None:
        warnings.append("VALUATION_NOT_RUN")
    if "未获取到" in markdown:
        warnings.append("MISSING_DATA_DISCLOSED")
    return {"ok": not errors, "errors": errors, "warnings": warnings}
```

- [ ] **Step 4: Run verification**

Run:

```bash
.venv/bin/python -m pytest tests/test_research_quality_check.py -q
```

Expected: PASS.

### Loop 7: Research CLI And Artifact Writer

**Files:**
- Create: `src/cli/research.py`
- Modify: `src/cli/ai.py`
- Test: `tests/test_research_cli.py`

**Interfaces:**
- Produces CLI:
  - `python -m src.cli.research build 603538 --json`
  - output directory: `output/equity_research/603538/`
  - files: `research_report.md`, `source_log.json`, `quality_check.json`, `valuation_assumptions.json`, `valuation_summary.csv`.

- [ ] **Step 1: Write failing CLI test**

Create `tests/test_research_cli.py`:

```python
import json
from pathlib import Path

import pandas as pd

from backend.db.schema import initialize_database
from src.cli import research


def test_research_cli_build_writes_artifacts(tmp_path: Path, monkeypatch, capsys) -> None:
    output_dir = tmp_path / "output"
    data_dir = tmp_path / "data"
    output_dir.mkdir()
    data_dir.mkdir()
    db_path = data_dir / "workbench.sqlite"
    initialize_database(db_path)
    pd.DataFrame([{"symbol": "603538", "name": "美诺华", "industry": "化学制药", "rank": 9}]).to_csv(
        output_dir / "watchlist.csv",
        index=False,
    )
    pd.DataFrame(columns=["symbol", "name", "trade_date", "close", "break_count", "streak_count", "industry"]).to_csv(
        output_dir / "limit_up_pool.csv",
        index=False,
    )
    pd.DataFrame(columns=["symbol", "name", "trade_date", "review_score", "review_label"]).to_csv(
        output_dir / "limit_up_strategy_review.csv",
        index=False,
    )
    pd.DataFrame(columns=["symbol", "name", "industry", "exclude_reason"]).to_csv(
        output_dir / "excluded_stocks.csv",
        index=False,
    )
    pd.DataFrame(columns=["symbol", "name", "trade_date", "net_buy_amount"]).to_csv(
        output_dir / "dragon_tiger.csv",
        index=False,
    )
    monkeypatch.chdir(tmp_path)

    research.main([
        "build",
        "603538",
        "--output-dir",
        str(output_dir),
        "--data-dir",
        str(data_dir),
        "--db",
        str(db_path),
        "--json",
    ])

    payload = json.loads(capsys.readouterr().out)
    report_dir = output_dir / "equity_research" / "603538"
    assert payload["data"]["symbol"] == "603538"
    assert (report_dir / "research_report.md").exists()
    assert (report_dir / "source_log.json").exists()
    assert (report_dir / "quality_check.json").exists()
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
.venv/bin/python -m pytest tests/test_research_cli.py -q
```

Expected: FAIL because `src.cli.research` does not exist.

- [ ] **Step 3: Implement CLI**

Create `src/cli/research.py`:

```python
import argparse
import json
from pathlib import Path

import pandas as pd

from src.research.context import build_research_context
from src.research.quality_check import run_research_quality_check
from src.research.report_builder import render_research_report


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="research")
    subparsers = parser.add_subparsers(dest="command", required=True)
    build = subparsers.add_parser("build")
    build.add_argument("symbol")
    build.add_argument("--output-dir", default="output")
    build.add_argument("--data-dir", default="data")
    build.add_argument("--db", default="data/workbench.sqlite")
    build.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "build":
        payload = _build(args)
        if args.json:
            print(json.dumps({"ok": True, "data": payload}, ensure_ascii=False))


def _build(args: argparse.Namespace) -> dict:
    symbol = str(args.symbol).zfill(6)
    output_dir = Path(args.output_dir)
    report_dir = output_dir / "equity_research" / symbol
    report_dir.mkdir(parents=True, exist_ok=True)
    context = build_research_context(symbol, output_dir=output_dir, db_path=Path(args.db), data_dir=Path(args.data_dir))
    markdown = render_research_report(context)
    quality = run_research_quality_check(context, markdown, valuation=None)
    (report_dir / "research_report.md").write_text(markdown, encoding="utf-8")
    (report_dir / "source_log.json").write_text(json.dumps(context["source_log"], ensure_ascii=False, indent=2), encoding="utf-8")
    (report_dir / "quality_check.json").write_text(json.dumps(quality, ensure_ascii=False, indent=2), encoding="utf-8")
    (report_dir / "valuation_assumptions.json").write_text("{}", encoding="utf-8")
    pd.DataFrame(columns=["method", "research_value_low", "research_value_mid", "research_value_high", "valuation_label"]).to_csv(
        report_dir / "valuation_summary.csv",
        index=False,
    )
    return {"symbol": symbol, "report_dir": str(report_dir), "quality": quality}


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Add AI manifest command**

Modify `src/cli/ai.py` so manifest includes:

```python
{
    "name": "research.build",
    "argv": ["python", "-m", "src.cli.research", "build", "<symbol>", "--json"],
    "output": "CLI JSON envelope with research artifact paths and quality_check",
}
```

- [ ] **Step 5: Run verification**

Run:

```bash
.venv/bin/python -m pytest tests/test_research_cli.py tests/test_ai_manifest_cli.py -q
```

Expected: PASS.

### Loop 8: Backend Research Artifact API

**Files:**
- Create: `backend/routes/research.py`
- Create: `backend/services/research_artifacts.py`
- Modify: `backend/app.py`
- Test: `tests/test_backend_research_api.py`

**Interfaces:**
- Consumes generated artifacts from `output/equity_research/{symbol}/`.
- Produces read-only API:
  - `GET /api/research/stocks/{symbol}`

- [ ] **Step 1: Write failing API test**

Create `tests/test_backend_research_api.py`:

```python
import asyncio
import json
from pathlib import Path

from backend.app import create_app


def _call_json(app, path: str) -> tuple[int, dict]:
    messages: list[dict] = []
    sent = False

    async def receive() -> dict:
        nonlocal sent
        if sent:
            return {"type": "http.disconnect"}
        sent = True
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict) -> None:
        messages.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "path": path,
        "raw_path": path.encode("ascii"),
        "root_path": "",
        "scheme": "http",
        "query_string": b"",
        "headers": [],
        "client": ("testclient", 50000),
        "server": ("testserver", 80),
    }
    asyncio.run(app(scope, receive, send))
    start = next(message for message in messages if message["type"] == "http.response.start")
    body = b"".join(message.get("body", b"") for message in messages if message["type"] == "http.response.body")
    return int(start["status"]), json.loads(body.decode("utf-8"))


def test_research_api_reads_generated_artifacts(tmp_path: Path) -> None:
    report_dir = tmp_path / "output" / "equity_research" / "603538"
    report_dir.mkdir(parents=True)
    (report_dir / "research_report.md").write_text("# 603538 美诺华 单股深研报告", encoding="utf-8")
    (report_dir / "source_log.json").write_text('{"fields": {}}', encoding="utf-8")
    (report_dir / "quality_check.json").write_text('{"ok": true, "errors": [], "warnings": []}', encoding="utf-8")
    app = create_app(root=tmp_path, db_path=tmp_path / "data" / "workbench.sqlite")

    status, payload = _call_json(app, "/api/research/stocks/603538")

    assert status == 200
    assert payload["symbol"] == "603538"
    assert payload["exists"] is True
    assert "单股深研报告" in payload["markdown"]
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
.venv/bin/python -m pytest tests/test_backend_research_api.py -q
```

Expected: FAIL because route is missing.

- [ ] **Step 3: Implement read-only service and route**

Create `backend/services/research_artifacts.py`:

```python
import json
from pathlib import Path


def read_research_artifact(root: Path, symbol: str) -> dict:
    normalized_symbol = str(symbol).zfill(6)
    report_dir = Path(root) / "output" / "equity_research" / normalized_symbol
    markdown_path = report_dir / "research_report.md"
    source_path = report_dir / "source_log.json"
    quality_path = report_dir / "quality_check.json"
    if not markdown_path.exists():
        return {"symbol": normalized_symbol, "exists": False, "markdown": "", "source_log": {}, "quality_check": {}}
    return {
        "symbol": normalized_symbol,
        "exists": True,
        "markdown": markdown_path.read_text(encoding="utf-8"),
        "source_log": json.loads(source_path.read_text(encoding="utf-8")) if source_path.exists() else {},
        "quality_check": json.loads(quality_path.read_text(encoding="utf-8")) if quality_path.exists() else {},
    }
```

Create `backend/routes/research.py`:

```python
from fastapi import APIRouter, Request

from backend.services.research_artifacts import read_research_artifact

router = APIRouter(prefix="/api/research")


@router.get("/stocks/{symbol}")
async def stock_research(symbol: str, request: Request) -> dict:
    return read_research_artifact(request.app.state.root, symbol)
```

Modify `backend/app.py`:

```python
from backend.routes.research import router as research_router

app.include_router(research_router)
```

- [ ] **Step 4: Run verification**

Run:

```bash
.venv/bin/python -m pytest tests/test_backend_research_api.py -q
```

Expected: PASS.

### Loop 9: Frontend Single-Stock Research Panel

**Files:**
- Modify: `frontend/src/types.ts`
- Modify: `frontend/src/api.ts`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/styles.css`
- Test: `frontend/src/App.test.tsx`

**Interfaces:**
- Consumes: `GET /api/research/stocks/{symbol}`.
- Produces: a compact `单股深研` section in the existing stock drawer.

- [ ] **Step 1: Write failing frontend test**

In `frontend/src/App.test.tsx`, extend the stock-detail flow:

```typescript
if (parsed.pathname.endsWith("/api/research/stocks/603538")) {
  return Promise.resolve({
    ok: true,
    json: () => Promise.resolve({
      symbol: "603538",
      exists: true,
      markdown: "# 603538 美诺华 单股深研报告\n\n## 事实摘要\n\n- 行业：化学制药",
      source_log: { fields: {} },
      quality_check: { ok: true, errors: [], warnings: ["MISSING_DATA_DISCLOSED"] }
    })
  });
}

expect(screen.getByText("单股深研")).toBeInTheDocument();
expect(screen.getByText("603538 美诺华 单股深研报告")).toBeInTheDocument();
expect(screen.getByText("MISSING_DATA_DISCLOSED")).toBeInTheDocument();
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
npm run test -- --run
```

Expected: FAIL because research API types and UI do not exist.

- [ ] **Step 3: Add frontend type and API call**

Add to `frontend/src/types.ts`:

```typescript
export type StockResearchArtifact = {
  symbol: string;
  exists: boolean;
  markdown: string;
  source_log: Record<string, unknown>;
  quality_check: { ok?: boolean; errors?: string[]; warnings?: string[] };
};
```

Add to `frontend/src/api.ts`:

```typescript
export async function fetchStockResearch(symbol: string): Promise<StockResearchArtifact> {
  return fetchJson<StockResearchArtifact>(`/api/research/stocks/${symbol}`);
}
```

- [ ] **Step 4: Render research panel**

Modify `frontend/src/App.tsx` so selecting a stock also fetches research artifacts. Add a section:

```tsx
<section className="detail-section research-panel" aria-label="单股深研">
  <h3>单股深研</h3>
  {stockResearch?.exists ? (
    <>
      <strong>{firstMarkdownHeading(stockResearch.markdown)}</strong>
      <div className="research-quality">
        {(stockResearch.quality_check.warnings ?? []).map((warning) => (
          <span key={warning}>{warning}</span>
        ))}
      </div>
      <pre>{stockResearch.markdown.slice(0, 1200)}</pre>
    </>
  ) : (
    <p className="muted-copy">暂无单股深研报告，请先运行 research.build。</p>
  )}
</section>
```

Add helper:

```typescript
function firstMarkdownHeading(markdown: string): string {
  return markdown.split("\n").find((line) => line.startsWith("# "))?.replace(/^#\s+/, "") || "单股深研报告";
}
```

- [ ] **Step 5: Run verification**

Run:

```bash
npm run test -- --run
npm run build
```

Expected: PASS.

### Loop 10: Smoke Check And Runbook

**Files:**
- Modify: `README.md`
- Create: `docs/research_runbook.md`
- Test: `tests/test_research_smoke_contract.py`

**Interfaces:**
- Produces a local operator flow:
  - `python -m src.cli.research build 603538 --json`
  - browser opens existing React app and shows `单股深研`.

- [ ] **Step 1: Write smoke contract test**

Create `tests/test_research_smoke_contract.py`:

```python
from pathlib import Path


def test_research_runbook_lists_required_commands() -> None:
    text = Path("docs/research_runbook.md").read_text(encoding="utf-8")
    assert "python -m src.cli.research build 603538 --json" in text
    assert "output/equity_research/603538/research_report.md" in text
    assert "BUY" not in text
    assert "SELL" not in text
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
.venv/bin/python -m pytest tests/test_research_smoke_contract.py -q
```

Expected: FAIL because runbook does not exist.

- [ ] **Step 3: Write runbook**

Create `docs/research_runbook.md`:

````markdown
# 单股深研运行手册

## 生成报告

```bash
python -m src.cli.research build 603538 --json
```

## 输出文件

- output/equity_research/603538/research_report.md
- output/equity_research/603538/source_log.json
- output/equity_research/603538/quality_check.json
- output/equity_research/603538/valuation_assumptions.json
- output/equity_research/603538/valuation_summary.csv

## 边界

该模块只用于单股深研复核，不提供交易指令、目标价、券商连接或自动交易。
````

- [ ] **Step 4: Full verification**

Run:

```bash
.venv/bin/python -m compileall backend src tests run_report.py
.venv/bin/python -m pytest -q
npm run test -- --run
npm run build
python -m src.cli.research build 603538 --json
```

Expected:

- compileall exits 0.
- pytest exits 0.
- Vitest exits 0.
- Vite build exits 0.
- CLI writes `output/equity_research/603538/research_report.md`.

---

## Deferred Loops Requiring Separate Approval

These loops are valuable but should not be bundled into V4.5 initial execution:

1. CNInfo / exchange filing adapters for A-share annual reports.
2. Analyst-consensus adapters from public pages.
3. News/catalyst adapters.
4. A/H dual-listing live data and FX conversion.
5. Full DCF assumption editor in frontend.

Each deferred loop must define a source policy, timestamp contract, retry/fail-closed behavior, and tests before implementation.

## Self-Review

Spec coverage: the plan maps the attachment's five reusable ideas to concrete loops: report structure, fact/judgement separation, source timestamps, valuation scripts, and quality self-check.

Placeholder scan: no unresolved placeholder marker remains. Deferred work is explicitly out of V4.5 initial execution.

Type consistency: `build_research_context()`, `render_research_report()`, `run_research_quality_check()`, and `GET /api/research/stocks/{symbol}` are named consistently across backend, CLI, tests, and frontend tasks.

Scope check: the plan keeps `equity-research-skill` as a single-stock research module after candidate selection; it does not replace scanner, dashboard, strategy library, or data cache.
