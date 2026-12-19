import json
from pathlib import Path

import pandas as pd

import run_report
from src.data.data_cache import write_daily_bar_cache
from src.data.dragon_tiger import empty_dragon_tiger_frame
from src.data.limit_up_pool import empty_limit_up_pool_frame


def _write_inputs(root: Path, holdings_text: str = "symbol,shares,cost_basis\n") -> None:
    (root / "config.yaml").write_text(
        "\n".join(
            [
                "max_universe_size: 100",
                "top_n_watchlist: 20",
                "market_indices:",
                '  沪深300: "000300"',
                'start_date: "20180101"',
                "trend_ma_days: 200",
                "short_trend_days: 20",
                "momentum_12m_days: 252",
                "momentum_6m_days: 126",
                "max_drawdown_days: 60",
                "min_listing_days: 250",
                "min_avg_amount_20d: 50000000",
                "max_missing_days: 5",
            ]
        ),
        encoding="utf-8",
    )
    (root / "universe.csv").write_text("symbol,name,industry\n600519,贵州茅台,食品饮料\n", encoding="utf-8")
    (root / "holdings.csv").write_text(holdings_text, encoding="utf-8")


def _stock_prices(symbol: str = "600519") -> pd.DataFrame:
    dates = pd.date_range("2025-01-01", periods=260, freq="D")
    return pd.DataFrame(
        {
            "date": dates,
            "symbol": symbol,
            "close": [100.0 + day * 0.2 for day in range(260)],
            "amount": [100_000_000.0 for _ in range(260)],
        }
    )


def _daily_bars(symbol: str = "600519") -> pd.DataFrame:
    prices = _stock_prices(symbol)
    return pd.DataFrame(
        {
            "date": prices["date"],
            "symbol": prices["symbol"],
            "name": "贵州茅台",
            "industry": "食品饮料",
            "open": prices["close"],
            "high": prices["close"],
            "low": prices["close"],
            "close": prices["close"],
            "amount": prices["amount"],
            "volume": [1_000_000.0 for _ in range(len(prices))],
            "source": "akshare",
            "adjust": "qfq",
            "updated_at": "2026-01-01T00:00:00+00:00",
        }
    )


def _index_prices(index_name: str = "沪深300", index_code: str = "000300") -> pd.DataFrame:
    dates = pd.date_range("2025-01-01", periods=220, freq="D")
    return pd.DataFrame(
        {
            "date": dates,
            "index_name": index_name,
            "index_code": index_code,
            "close": [100.0 + day * 0.1 for day in range(220)],
        }
    )


def _disable_event_pools(monkeypatch) -> None:
    monkeypatch.setattr(run_report, "fetch_today_dragon_tiger", lambda: empty_dragon_tiger_frame())
    monkeypatch.setattr(run_report, "fetch_recent_limit_up_pool", lambda: empty_limit_up_pool_frame())


def test_data_issue_path_writes_empty_watchlist_csv(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path
    _write_inputs(root)
    _disable_event_pools(monkeypatch)

    monkeypatch.setattr(run_report, "ROOT", root)
    monkeypatch.setattr(run_report, "DATA_DIR", root / "data")
    monkeypatch.setattr(run_report, "OUTPUT_DIR", root / "output")

    def fail_fetch(
        universe: pd.DataFrame,
        config: dict,
        output_path: str | Path,
        daily_bar_output_path: str | Path | None = None,
    ) -> pd.DataFrame:
        raise RuntimeError("synthetic fetch failure")

    monkeypatch.setattr(run_report, "build_price_cache", fail_fetch)

    assert run_report.main() == 0

    output_dir = root / "output"
    for filename in [
        "report.html",
        "watchlist.csv",
        "excluded_stocks.csv",
        "holding_risk.csv",
        "portfolio_review.csv",
        "market_regime.csv",
        "dragon_tiger.csv",
        "limit_up_pool.csv",
        "limit_up_strategy_review.csv",
        "operations_check.csv",
        "run_manifest.json",
        "artifact_catalog.csv",
        "run_metrics.json",
        "data_quality_status.json",
    ]:
        assert (output_dir / filename).exists()

    watchlist_path = output_dir / "watchlist.csv"
    assert watchlist_path.exists()
    assert watchlist_path.read_text(encoding="utf-8").startswith("symbol,name,industry,close")

    status = json.loads((output_dir / "data_quality_status.json").read_text(encoding="utf-8"))
    assert status["ok"] is False

    coverage = json.loads((root / "data" / "reports" / "data_coverage_report.json").read_text(encoding="utf-8"))
    assert coverage["cached_symbols"] == 0
    assert coverage["failed_symbols"] == ["600519"]
    assert (root / "data" / "cache" / "daily_bars.parquet").exists()

    report_html = (output_dir / "report.html").read_text(encoding="utf-8")
    assert "DATA_ISSUE" in report_html


def test_success_path_writes_observation_report(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path
    _write_inputs(root, "symbol,shares,cost_basis\n600519,100,90\n")
    _disable_event_pools(monkeypatch)

    monkeypatch.setattr(run_report, "ROOT", root)
    monkeypatch.setattr(run_report, "DATA_DIR", root / "data")
    monkeypatch.setattr(run_report, "OUTPUT_DIR", root / "output")

    def fake_build_price_cache(
        universe: pd.DataFrame,
        config: dict,
        output_path: str | Path,
        daily_bar_output_path: str | Path | None = None,
    ) -> pd.DataFrame:
        prices = _stock_prices()
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        prices.to_parquet(output_path, index=False)
        if daily_bar_output_path is not None:
            write_daily_bar_cache(_daily_bars(), daily_bar_output_path)
        return prices

    def fake_build_index_price_cache(config: dict, output_path: str | Path) -> pd.DataFrame:
        index_prices = _index_prices()
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        index_prices.to_parquet(output_path, index=False)
        return index_prices

    monkeypatch.setattr(run_report, "build_price_cache", fake_build_price_cache)
    monkeypatch.setattr(run_report, "build_index_price_cache", fake_build_index_price_cache)

    assert run_report.main() == 0

    output_dir = root / "output"
    for filename in [
        "report.html",
        "watchlist.csv",
        "excluded_stocks.csv",
        "holding_risk.csv",
        "portfolio_review.csv",
        "market_regime.csv",
        "dragon_tiger.csv",
        "limit_up_pool.csv",
        "limit_up_strategy_review.csv",
        "operations_check.csv",
        "run_manifest.json",
        "artifact_catalog.csv",
        "run_metrics.json",
        "data_quality_status.json",
    ]:
        assert (output_dir / filename).exists()

    status = json.loads((output_dir / "data_quality_status.json").read_text(encoding="utf-8"))
    assert status["ok"] is True
    run_metrics = json.loads((output_dir / "run_metrics.json").read_text(encoding="utf-8"))
    assert run_metrics["status"] == "OK"
    assert run_metrics["watchlist_count"] == 1

    coverage = json.loads((root / "data" / "reports" / "data_coverage_report.json").read_text(encoding="utf-8"))
    assert coverage["total_symbols"] == 1
    assert coverage["cached_symbols"] == 1
    assert (root / "data" / "cache" / "daily_bars.parquet").exists()

    watchlist = pd.read_csv(output_dir / "watchlist.csv", dtype={"symbol": "string"})
    assert watchlist.loc[0, "symbol"] == "600519"
    assert "12M 动量" in watchlist.loc[0, "reason"]
    assert "20 日平均成交额" in watchlist.loc[0, "reason"]

    market_regime = pd.read_csv(output_dir / "market_regime.csv")
    assert market_regime.loc[0, "status"] == "POSITIVE"

    report_html = (output_dir / "report.html").read_text(encoding="utf-8")
    for label in [
        "市场状态",
        "风险敞口复核",
        "观察池 Top 20",
        "排除股票",
        "持仓风险复核",
        "组合复核",
        "龙虎榜",
        "数据质量状态",
        "运行审计",
        "指标快照",
        "产物目录",
    ]:
        assert label in report_html
    assert "DATA_ISSUE" not in report_html


def test_success_path_renders_and_syncs_report_once(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path
    _write_inputs(root, "symbol,shares,cost_basis\n600519,100,90\n")
    _disable_event_pools(monkeypatch)

    monkeypatch.setattr(run_report, "ROOT", root)
    monkeypatch.setattr(run_report, "DATA_DIR", root / "data")
    monkeypatch.setattr(run_report, "OUTPUT_DIR", root / "output")

    def fake_build_price_cache(
        universe: pd.DataFrame,
        config: dict,
        output_path: str | Path,
        daily_bar_output_path: str | Path | None = None,
    ) -> pd.DataFrame:
        prices = _stock_prices()
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        prices.to_parquet(output_path, index=False)
        if daily_bar_output_path is not None:
            write_daily_bar_cache(_daily_bars(), daily_bar_output_path)
        return prices

    def fake_build_index_price_cache(config: dict, output_path: str | Path) -> pd.DataFrame:
        index_prices = _index_prices()
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        index_prices.to_parquet(output_path, index=False)
        return index_prices

    calls = {"render": 0, "sync": 0}

    def fake_render_report(*args, **kwargs) -> None:
        calls["render"] += 1
        (root / "output" / "report.html").write_text("<html>OK</html>", encoding="utf-8")

    def fake_sync_report_tables_to_sqlite() -> list[str]:
        calls["sync"] += 1
        return []

    monkeypatch.setattr(run_report, "build_price_cache", fake_build_price_cache)
    monkeypatch.setattr(run_report, "build_index_price_cache", fake_build_index_price_cache)
    monkeypatch.setattr(run_report, "render_report", fake_render_report)
    monkeypatch.setattr(run_report, "_sync_report_tables_to_sqlite", fake_sync_report_tables_to_sqlite)

    assert run_report.main() == 0

    assert calls == {"render": 1, "sync": 1}


def test_live_fetch_failure_uses_existing_local_cache(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path
    _write_inputs(root, "symbol,shares,cost_basis\n600519,100,90\n")
    _disable_event_pools(monkeypatch)
    data_dir = root / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    _stock_prices().to_parquet(data_dir / "prices.parquet", index=False)
    _index_prices().to_parquet(data_dir / "index_prices.parquet", index=False)

    monkeypatch.setattr(run_report, "ROOT", root)
    monkeypatch.setattr(run_report, "DATA_DIR", data_dir)
    monkeypatch.setattr(run_report, "OUTPUT_DIR", root / "output")

    def fail_live_fetch(
        universe: pd.DataFrame,
        config: dict,
        output_path: str | Path,
        daily_bar_output_path: str | Path | None = None,
    ) -> pd.DataFrame:
        raise RuntimeError("synthetic live fetch failure")

    monkeypatch.setattr(run_report, "build_price_cache", fail_live_fetch)

    assert run_report.main() == 0

    status = json.loads((root / "output" / "data_quality_status.json").read_text(encoding="utf-8"))
    assert status["ok"] is True
    assert "using existing local cache" in status["warnings"][0]


def test_cache_only_mode_uses_existing_local_cache_without_live_fetch(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path
    _write_inputs(root, "symbol,shares,cost_basis\n600519,100,90\n")
    data_dir = root / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    _stock_prices().to_parquet(data_dir / "prices.parquet", index=False)
    _index_prices().to_parquet(data_dir / "index_prices.parquet", index=False)
    write_daily_bar_cache(_daily_bars(), data_dir / "cache" / "daily_bars.parquet")
    (data_dir / "cache").mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [
            {
                "symbol": "600519",
                "name": "贵州茅台",
                "trade_date": "2026-07-10",
                "close": 100.0,
                "change_pct": 10.0,
                "amount": 100_000_000.0,
                "turnover_rate": 3.0,
                "seal_amount": 80_000_000.0,
                "first_limit_time": "093000",
                "last_limit_time": "093000",
                "break_count": 0,
                "limit_up_stats": "1/1",
                "streak_count": 1,
                "industry": "食品饮料",
                "source": "test_cache",
            }
        ]
    ).to_csv(data_dir / "cache" / "limit_up_pool.csv", index=False)
    empty_dragon_tiger_frame().to_csv(data_dir / "cache" / "dragon_tiger.csv", index=False)

    monkeypatch.setattr(run_report, "ROOT", root)
    monkeypatch.setattr(run_report, "DATA_DIR", data_dir)
    monkeypatch.setattr(run_report, "OUTPUT_DIR", root / "output")

    def unexpected_live_fetch(*args, **kwargs) -> pd.DataFrame:
        raise AssertionError("cache-only mode must not call live fetch")

    monkeypatch.setattr(run_report, "build_price_cache", unexpected_live_fetch)
    monkeypatch.setattr(run_report, "fetch_today_dragon_tiger", unexpected_live_fetch)
    monkeypatch.setattr(run_report, "fetch_recent_limit_up_pool", unexpected_live_fetch)

    assert run_report.main(cache_only=True) == 0

    status = json.loads((root / "output" / "data_quality_status.json").read_text(encoding="utf-8"))
    assert status["ok"] is True
    assert "cache-only refresh" in status["warnings"][0]
    limit_up_pool = pd.read_csv(root / "output" / "limit_up_pool.csv", dtype={"symbol": "string"})
    assert limit_up_pool.loc[0, "symbol"] == "600519"

    coverage = json.loads((root / "data" / "reports" / "data_coverage_report.json").read_text(encoding="utf-8"))
    assert coverage["cached_symbols"] == 1
    assert coverage["missing_symbols"] == []
    assert (root / "data" / "cache" / "daily_bars.parquet").exists()

    report_html = (root / "output" / "report.html").read_text(encoding="utf-8")
    assert "DATA_ISSUE" not in report_html
    assert "观察池 Top 20" in report_html


def test_empty_event_frame_does_not_overwrite_non_empty_cache(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path
    monkeypatch.setattr(run_report, "DATA_DIR", root / "data")
    cache_dir = root / "data" / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    existing = pd.DataFrame(
        [
            {
                "symbol": "600519",
                "name": "贵州茅台",
                "trade_date": "2026-07-10",
                "close": 100.0,
                "change_pct": 10.0,
                "amount": 100_000_000.0,
                "turnover_rate": 3.0,
                "seal_amount": 80_000_000.0,
                "first_limit_time": "09:30:00",
                "last_limit_time": "09:30:00",
                "break_count": 0,
                "limit_up_stats": "1天1板",
                "streak_count": 1,
                "industry": "食品饮料",
                "source": "test_cache",
            }
        ]
    )
    existing.to_csv(cache_dir / "limit_up_pool.csv", index=False)

    run_report._write_cached_event_frame("limit_up_pool.csv", empty_limit_up_pool_frame())

    cached = pd.read_csv(cache_dir / "limit_up_pool.csv", dtype={"symbol": "string"})
    assert cached.loc[0, "symbol"] == "600519"


def test_cache_only_mode_restores_limit_up_pool_from_strategy_candidates(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path
    _write_inputs(root, "symbol,shares,cost_basis\n600519,100,90\n")
    data_dir = root / "data"
    output_dir = root / "output"
    data_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    _stock_prices().to_parquet(data_dir / "prices.parquet", index=False)
    _index_prices().to_parquet(data_dir / "index_prices.parquet", index=False)
    write_daily_bar_cache(_daily_bars(), data_dir / "cache" / "daily_bars.parquet")
    pd.DataFrame(
        [
            {
                "id": 1,
                "run_id": 1,
                "module": "limit_up",
                "symbol": "600519",
                "name": "贵州茅台",
                "score": 88.0,
                "label": "WATCH_REVIEW",
                "risk_flags": "",
                "reason": "近期涨停复核：涨幅 10.00%，连板 1，炸板 0，成交额 2.50 亿；未触发硬风险标签",
                "source_table": "limit_up_strategy_review",
                "source_row": '{"symbol": "600519", "name": "贵州茅台", "trade_date": "2026-07-10"}',
            }
        ]
    ).to_csv(output_dir / "strategy_candidates.csv", index=False)

    monkeypatch.setattr(run_report, "ROOT", root)
    monkeypatch.setattr(run_report, "DATA_DIR", data_dir)
    monkeypatch.setattr(run_report, "OUTPUT_DIR", output_dir)
    monkeypatch.setattr(run_report, "build_price_cache", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError()))
    monkeypatch.setattr(run_report, "fetch_today_dragon_tiger", lambda: empty_dragon_tiger_frame())
    monkeypatch.setattr(run_report, "fetch_recent_limit_up_pool", lambda: empty_limit_up_pool_frame())

    assert run_report.main(cache_only=True) == 0

    limit_up_pool = pd.read_csv(output_dir / "limit_up_pool.csv", dtype={"symbol": "string"})
    assert limit_up_pool.loc[0, "symbol"] == "600519"
    assert limit_up_pool.loc[0, "source"] == "strategy_candidate_snapshot"
    assert limit_up_pool.loc[0, "amount"] == 250_000_000
    review = pd.read_csv(output_dir / "limit_up_strategy_review.csv", dtype={"symbol": "string"})
    assert review.loc[0, "symbol"] == "600519"


def test_data_issue_preserves_cached_limit_up_pool_and_review(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path
    _write_inputs(root, "symbol,shares,cost_basis\n")
    data_dir = root / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    prices = _stock_prices("600519").assign(amount=1_000.0)
    prices.to_parquet(data_dir / "prices.parquet", index=False)
    _index_prices().to_parquet(data_dir / "index_prices.parquet", index=False)
    daily_bars = _daily_bars("600519")
    daily_bars["amount"] = 1_000.0
    write_daily_bar_cache(daily_bars, data_dir / "cache" / "daily_bars.parquet")
    pd.DataFrame(
        [
            {
                "symbol": "600519",
                "name": "贵州茅台",
                "trade_date": "2026-07-10",
                "close": 100.0,
                "change_pct": 10.0,
                "amount": 100_000_000.0,
                "turnover_rate": 3.0,
                "seal_amount": 80_000_000.0,
                "first_limit_time": "093000",
                "last_limit_time": "093000",
                "break_count": 0,
                "limit_up_stats": "1/1",
                "streak_count": 1,
                "industry": "食品饮料",
                "source": "test_cache",
            }
        ]
    ).to_csv(data_dir / "cache" / "limit_up_pool.csv", index=False)

    monkeypatch.setattr(run_report, "ROOT", root)
    monkeypatch.setattr(run_report, "DATA_DIR", data_dir)
    monkeypatch.setattr(run_report, "OUTPUT_DIR", root / "output")
    monkeypatch.setattr(run_report, "build_price_cache", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError()))
    monkeypatch.setattr(run_report, "fetch_today_dragon_tiger", lambda: empty_dragon_tiger_frame())
    monkeypatch.setattr(run_report, "fetch_recent_limit_up_pool", lambda: empty_limit_up_pool_frame())

    assert run_report.main(cache_only=True) == 0

    status = json.loads((root / "output" / "data_quality_status.json").read_text(encoding="utf-8"))
    assert status["ok"] is False
    limit_up_pool = pd.read_csv(root / "output" / "limit_up_pool.csv", dtype={"symbol": "string"})
    assert limit_up_pool.loc[0, "symbol"] == "600519"
    review = pd.read_csv(root / "output" / "limit_up_strategy_review.csv", dtype={"symbol": "string"})
    assert review.loc[0, "symbol"] == "600519"
    assert "HISTORY_GAP" not in str(review.loc[0, "red_flags"])


def test_success_path_adds_dragon_tiger_symbols_to_universe(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path
    _write_inputs(root)

    monkeypatch.setattr(run_report, "ROOT", root)
    monkeypatch.setattr(run_report, "DATA_DIR", root / "data")
    monkeypatch.setattr(run_report, "OUTPUT_DIR", root / "output")
    monkeypatch.setattr(
        run_report,
        "fetch_today_dragon_tiger",
        lambda: pd.DataFrame(
            [
                {
                    "symbol": "000001",
                    "name": "平安银行",
                    "trade_date": "2026-07-07",
                    "close": 12.34,
                    "change_pct": 10.0,
                    "net_buy_amount": 1_000_000.0,
                    "buy_amount": 2_000_000.0,
                    "sell_amount": 1_000_000.0,
                    "deal_amount": 3_000_000.0,
                    "turnover_rate": 8.8,
                    "reason": "日涨幅偏离值达7%",
                    "source": "akshare_eastmoney_lhb",
                }
            ]
        ),
    )
    monkeypatch.setattr(run_report, "fetch_recent_limit_up_pool", lambda: empty_limit_up_pool_frame())

    seen_symbols: list[str] = []

    def fake_build_price_cache(
        universe: pd.DataFrame,
        config: dict,
        output_path: str | Path,
        daily_bar_output_path: str | Path | None = None,
    ) -> pd.DataFrame:
        seen_symbols.extend(universe["symbol"].astype(str).tolist())
        prices = pd.concat([_stock_prices("600519"), _stock_prices("000001")], ignore_index=True)
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        prices.to_parquet(output_path, index=False)
        if daily_bar_output_path is not None:
            daily_bars = pd.concat([_daily_bars("600519"), _daily_bars("000001")], ignore_index=True)
            write_daily_bar_cache(daily_bars, daily_bar_output_path)
        return prices

    def fake_build_index_price_cache(config: dict, output_path: str | Path) -> pd.DataFrame:
        index_prices = _index_prices()
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        index_prices.to_parquet(output_path, index=False)
        return index_prices

    monkeypatch.setattr(run_report, "build_price_cache", fake_build_price_cache)
    monkeypatch.setattr(run_report, "build_index_price_cache", fake_build_index_price_cache)

    assert run_report.main() == 0

    assert seen_symbols == ["600519", "000001"]
    dragon_tiger = pd.read_csv(root / "output" / "dragon_tiger.csv", dtype={"symbol": "string"})
    assert dragon_tiger.loc[0, "symbol"] == "000001"
    assert "平安银行" in (root / "output" / "report.html").read_text(encoding="utf-8")


def test_live_success_path_backfills_limit_up_price_history_before_strategy_review(
    tmp_path: Path, monkeypatch
) -> None:
    root = tmp_path
    _write_inputs(root)
    monkeypatch.setattr(run_report, "ROOT", root)
    monkeypatch.setattr(run_report, "DATA_DIR", root / "data")
    monkeypatch.setattr(run_report, "OUTPUT_DIR", root / "output")
    monkeypatch.setattr(run_report, "fetch_today_dragon_tiger", lambda: empty_dragon_tiger_frame())
    monkeypatch.setattr(
        run_report,
        "fetch_recent_limit_up_pool",
        lambda: pd.DataFrame(
            [
                {
                    "symbol": "000001",
                    "name": "平安银行",
                    "trade_date": "2026-07-10",
                    "close": 12.0,
                    "change_pct": 10.0,
                    "amount": 200_000_000.0,
                    "turnover_rate": 3.0,
                    "seal_amount": 80_000_000.0,
                    "first_limit_time": "09:30:00",
                    "last_limit_time": "09:30:00",
                    "break_count": 0,
                    "limit_up_stats": "1天1板",
                    "streak_count": 1,
                    "industry": "银行",
                    "source": "test",
                }
            ]
        ),
    )

    def fake_build_price_cache(
        universe: pd.DataFrame,
        config: dict,
        output_path: str | Path,
        daily_bar_output_path: str | Path | None = None,
    ) -> pd.DataFrame:
        prices = _stock_prices("600519")
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        prices.to_parquet(output_path, index=False)
        if daily_bar_output_path is not None:
            write_daily_bar_cache(_daily_bars("600519"), daily_bar_output_path)
        return prices

    def fake_build_index_price_cache(config: dict, output_path: str | Path) -> pd.DataFrame:
        index_prices = _index_prices()
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        index_prices.to_parquet(output_path, index=False)
        return index_prices

    backfill_calls: list[list[str]] = []

    def fake_backfill_price_cache(
        targets: pd.DataFrame,
        config: dict,
        output_path: str | Path,
        daily_bar_output_path: str | Path,
    ) -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
        backfill_calls.append(targets["symbol"].astype(str).str.zfill(6).tolist())
        prices = pd.concat([_stock_prices("600519"), _stock_prices("000001")], ignore_index=True)
        daily_bars = pd.concat([_daily_bars("600519"), _daily_bars("000001")], ignore_index=True)
        prices.to_parquet(output_path, index=False)
        write_daily_bar_cache(daily_bars, daily_bar_output_path)
        return prices, daily_bars, []

    monkeypatch.setattr(run_report, "build_price_cache", fake_build_price_cache)
    monkeypatch.setattr(run_report, "build_index_price_cache", fake_build_index_price_cache)
    monkeypatch.setattr(run_report, "backfill_price_cache", fake_backfill_price_cache, raising=False)

    assert run_report.main(cache_only=False) == 0

    assert backfill_calls == [["000001"]]
    review = pd.read_csv(root / "output" / "limit_up_strategy_review.csv", dtype={"symbol": "string"})
    row = review.loc[review["symbol"].astype(str).str.zfill(6).eq("000001")].iloc[0]
    assert "HISTORY_GAP" not in str(row["red_flags"])


def test_limit_up_price_targets_preserve_latest_trade_date_per_symbol() -> None:
    limit_up_pool = pd.DataFrame(
        [
            {"symbol": "600519", "name": "贵州茅台", "industry": "食品饮料", "trade_date": "2026-07-10"},
            {"symbol": "600519", "name": "贵州茅台", "industry": "食品饮料", "trade_date": "2026-07-20"},
            {"symbol": "000001", "name": "平安银行", "industry": "银行", "trade_date": "2026-07-13"},
        ]
    )

    targets = run_report._limit_up_price_targets(limit_up_pool)

    assert list(targets.columns) == ["symbol", "name", "industry", "trade_date"]
    assert targets.loc[targets["symbol"].eq("600519"), "trade_date"].item() == "2026-07-20"
    assert targets.loc[targets["symbol"].eq("000001"), "trade_date"].item() == "2026-07-13"


def test_price_event_staleness_warning_detects_newer_limit_up_pool() -> None:
    prices = pd.DataFrame(
        [
            {"symbol": "600519", "date": "2026-07-10", "close": 100.0, "amount": 100_000_000.0},
        ]
    )
    limit_up_pool = pd.DataFrame(
        [
            {"symbol": "600519", "trade_date": "2026-07-20"},
        ]
    )

    warning = run_report._price_event_staleness_warning(prices, limit_up_pool)

    assert warning == "PRICE_CACHE_STALE: latest price date 2026-07-10 is older than latest limit-up date 2026-07-20"


def test_live_refresh_persists_failed_symbol_freshness_without_erasing_cached_history(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path
    _write_inputs(root)
    _disable_event_pools(monkeypatch)
    monkeypatch.setattr(run_report, "ROOT", root)
    monkeypatch.setattr(run_report, "DATA_DIR", root / "data")
    monkeypatch.setattr(run_report, "OUTPUT_DIR", root / "output")

    def fake_build_price_cache(
        universe: pd.DataFrame,
        config: dict,
        output_path: str | Path,
        daily_bar_output_path: str | Path | None = None,
        failed_symbols: list[str] | None = None,
        refresh_attempts: list[dict] | None = None,
    ) -> pd.DataFrame:
        prices = _stock_prices()
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        prices.to_parquet(output_path, index=False)
        if daily_bar_output_path is not None:
            write_daily_bar_cache(_daily_bars(), daily_bar_output_path)
        if failed_symbols is not None:
            failed_symbols.append("600519")
        if refresh_attempts is not None:
            refresh_attempts.append(
                {
                    "symbol": "600519",
                    "state": "REFRESH_FAILED",
                    "reason": "TimeoutError: history request timed out",
                    "attempted_at": "2026-07-21T09:30:00+08:00",
                    "source": "akshare",
                }
            )
        return prices

    def fake_build_index_price_cache(config: dict, output_path: str | Path) -> pd.DataFrame:
        index_prices = _index_prices()
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        index_prices.to_parquet(output_path, index=False)
        return index_prices

    monkeypatch.setattr(run_report, "build_price_cache", fake_build_price_cache)
    monkeypatch.setattr(run_report, "build_index_price_cache", fake_build_index_price_cache)

    assert run_report.main(cache_only=False) == 0

    coverage = json.loads((root / "data" / "reports" / "data_coverage_report.json").read_text(encoding="utf-8"))
    status = json.loads((root / "output" / "data_quality_status.json").read_text(encoding="utf-8"))
    assert coverage["symbols"]["600519"]["state"] == "REFRESH_FAILED"
    assert coverage["symbols"]["600519"]["latest_date"] == _stock_prices()["date"].max().strftime("%Y-%m-%d")
    assert status["price_freshness"]["refresh_failed_count"] == 1
