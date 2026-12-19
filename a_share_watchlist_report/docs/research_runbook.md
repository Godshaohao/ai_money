# 投研复核层本地 Runbook

本 runbook 仅用于投研复核，目标是确认研究层能从本地 artifact 生成 Markdown、上下文 JSON、质量检查结果，并能被 API 和前端读取。

## 1. 生成基础数据

```bash
python run_report.py
python -m src.cli.strategy run all --json
```

## 2. 生成单股研究 artifact

```bash
python -m src.cli.research build 603538 --json
```

应生成：

- `output/research/603538.md`
- `output/research/603538.context.json`
- `output/research/603538.quality.json`

## 3. 检查后端 API

```text
GET /api/research/stocks/603538
```

响应应包含：

- `exists`
- `markdown`
- `context`
- `quality`
- `artifacts`

## 4. 检查前端

```bash
cd frontend
npm run test -- --run
npm run build
```

个股复盘侧栏应显示：

- 投研复核报告
- 报告质量
- 来源日志
- 数据缺口

## 5. 全量本地 smoke

```bash
python -m compileall .
pytest
python run_report.py
python -m src.cli.research build 603538 --json
```

所有研究输出都必须保留来源、质量状态和人工复核边界。
