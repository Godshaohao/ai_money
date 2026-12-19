import pandas as pd

from src import data_loader_akshare


class _FakeAkshare:
    def __init__(self) -> None:
        self.symbols: list[str] = []
        self.stock_calls: list[dict] = []

    def stock_zh_index_daily(self, symbol: str) -> pd.DataFrame:
        self.symbols.append(symbol)
        return pd.DataFrame(
            [
                {"date": "2024-01-01", "open": 1.0, "high": 1.0, "low": 1.0, "close": 100.0, "volume": 1},
                {"date": "2024-01-02", "open": 1.0, "high": 1.0, "low": 1.0, "close": 101.0, "volume": 1},
            ]
        )

    def stock_zh_a_hist(
        self,
        symbol: str,
        period: str,
        start_date: str,
        end_date: str,
        adjust: str,
    ) -> pd.DataFrame:
        self.symbols.append(symbol)
        self.stock_calls.append(
            {
                "symbol": symbol,
                "period": period,
                "start_date": start_date,
                "end_date": end_date,
                "adjust": adjust,
            }
        )
        return pd.DataFrame(
            [
                {"日期": "2024-01-01", "开盘": 1.0, "最高": 1.0, "最低": 1.0, "收盘": 10.0, "成交额": 1000.0},
                {"日期": "2024-01-02", "开盘": 1.0, "最高": 1.0, "最低": 1.0, "收盘": 11.0, "成交额": 1200.0},
            ]
        )


def test_fetch_stock_daily_uses_raw_six_digit_stock_code(monkeypatch) -> None:
    fake = _FakeAkshare()
    monkeypatch.setattr(data_loader_akshare, "ak", fake)

    result = data_loader_akshare.fetch_stock_daily("600519", "20240101", "20240102")

    assert fake.symbols == ["600519"]
    assert fake.stock_calls == [
        {
            "symbol": "600519",
            "period": "daily",
            "start_date": "20240101",
            "end_date": "20240102",
            "adjust": "qfq",
        }
    ]
    assert list(result.columns) == ["date", "symbol", "close", "amount"]
    assert result.iloc[-1]["symbol"] == "600519"
    assert result.iloc[-1]["close"] == 11.0


def test_fetch_stock_daily_falls_back_to_same_source_eastmoney_client(monkeypatch) -> None:
    class FailingAkshare:
        def stock_zh_a_hist(self, **kwargs):
            raise ConnectionError("remote disconnected")

    fallback_calls: list[dict] = []

    def fake_fallback(symbol: str, period: str, start_date: str, end_date: str, adjust: str) -> pd.DataFrame:
        fallback_calls.append(
            {
                "symbol": symbol,
                "period": period,
                "start_date": start_date,
                "end_date": end_date,
                "adjust": adjust,
            }
        )
        return pd.DataFrame(
            [
                {"日期": "2024-01-01", "开盘": 1.0, "最高": 1.0, "最低": 1.0, "收盘": 10.0, "成交额": 1000.0},
            ]
        )

    monkeypatch.setattr(data_loader_akshare, "ak", FailingAkshare())
    monkeypatch.setattr(data_loader_akshare, "fetch_stock_hist_eastmoney", fake_fallback)

    result = data_loader_akshare.fetch_stock_daily("600519", "20240101", "20240102")

    assert fallback_calls == [
        {
            "symbol": "600519",
            "period": "daily",
            "start_date": "20240101",
            "end_date": "20240102",
            "adjust": "qfq",
        }
    ]
    assert result.loc[0, "symbol"] == "600519"
    assert result.loc[0, "close"] == 10.0


def test_fetch_stock_daily_bar_falls_back_to_akshare_tencent_history(monkeypatch) -> None:
    class FailingAkshare:
        def __init__(self) -> None:
            self.tx_calls: list[dict] = []

        def stock_zh_a_hist(self, **kwargs):
            raise ConnectionError("eastmoney disconnected")

        def stock_zh_a_hist_tx(self, symbol: str, start_date: str, end_date: str, adjust: str, timeout: int):
            self.tx_calls.append(
                {
                    "symbol": symbol,
                    "start_date": start_date,
                    "end_date": end_date,
                    "adjust": adjust,
                    "timeout": timeout,
                }
            )
            return pd.DataFrame(
                [
                    {"date": "2024-01-01", "open": 1.0, "high": 1.2, "low": 0.9, "close": 10.0, "amount": 1000.0},
                ]
            )

    fake = FailingAkshare()
    monkeypatch.setattr(data_loader_akshare, "ak", fake)
    monkeypatch.setattr(
        data_loader_akshare,
        "fetch_stock_hist_eastmoney",
        lambda **kwargs: (_ for _ in ()).throw(RuntimeError("eastmoney fallback failed")),
    )

    result = data_loader_akshare.fetch_stock_daily_bar("603538", "美诺华", "化学制药", "20240101", "20240102")

    assert fake.tx_calls == [
        {
            "symbol": "sh603538",
            "start_date": "20240101",
            "end_date": "20240102",
            "adjust": "qfq",
            "timeout": 15,
        }
    ]
    assert result.loc[0, "symbol"] == "603538"
    assert result.loc[0, "name"] == "美诺华"
    assert result.loc[0, "industry"] == "化学制药"
    assert result.loc[0, "close"] == 10.0


def test_fetch_stock_daily_bar_can_use_tencent_history_directly(monkeypatch) -> None:
    class TencentOnlyAkshare:
        def __init__(self) -> None:
            self.hist_calls = 0
            self.tx_calls: list[str] = []

        def stock_zh_a_hist(self, **kwargs):
            self.hist_calls += 1
            raise ConnectionError("direct Tencent mode must not call EastMoney history")

        def stock_zh_a_hist_tx(self, symbol: str, start_date: str, end_date: str, adjust: str, timeout: int):
            self.tx_calls.append(symbol)
            return pd.DataFrame(
                [
                    {"date": "2024-01-01", "open": 1.0, "high": 1.2, "low": 0.9, "close": 10.0, "amount": 1000.0},
                ]
            )

    fake = TencentOnlyAkshare()
    monkeypatch.setenv("A_SHARE_HISTORY_PROVIDER", "tx")
    monkeypatch.setattr(data_loader_akshare, "ak", fake)

    result = data_loader_akshare.fetch_stock_daily_bar("000001", "平安银行", "银行", "20240101", "20240102")

    assert fake.tx_calls == ["sz000001"]
    assert fake.hist_calls == 0
    assert result.loc[0, "symbol"] == "000001"
    assert result.loc[0, "close"] == 10.0


def test_fetch_stock_daily_does_not_prefix_300_codes(monkeypatch) -> None:
    fake = _FakeAkshare()
    monkeypatch.setattr(data_loader_akshare, "ak", fake)

    data_loader_akshare.fetch_stock_daily("300750", "20240101", "20240102")

    assert fake.symbols == ["300750"]


def test_fetch_index_daily_uses_market_prefixed_index_code(monkeypatch) -> None:
    fake = _FakeAkshare()
    monkeypatch.setattr(data_loader_akshare, "ak", fake)

    result = data_loader_akshare.fetch_index_daily("000300", "沪深300", "20240101", "20240102")

    assert fake.symbols == ["sh000300"]
    assert list(result.columns) == ["date", "index_name", "index_code", "close"]
    assert result.iloc[-1]["index_name"] == "沪深300"
    assert result.iloc[-1]["index_code"] == "000300"


def test_fetch_index_daily_uses_sz_prefix_for_399_codes(monkeypatch) -> None:
    fake = _FakeAkshare()
    monkeypatch.setattr(data_loader_akshare, "ak", fake)

    data_loader_akshare.fetch_index_daily("399006", "创业板指", "20240101", "20240102")

    assert fake.symbols == ["sz399006"]


def test_build_price_cache_can_write_daily_bar_cache(tmp_path, monkeypatch) -> None:
    fake = _FakeAkshare()
    monkeypatch.setattr(data_loader_akshare, "ak", fake)
    monkeypatch.setattr(data_loader_akshare.time, "sleep", lambda seconds: None)
    universe = pd.DataFrame({"symbol": ["600519"], "name": ["贵州茅台"], "industry": ["食品饮料"]})

    prices = data_loader_akshare.build_price_cache(
        universe,
        {"start_date": "20240101"},
        tmp_path / "prices.parquet",
        tmp_path / "cache" / "daily_bars.parquet",
    )

    daily_bars = pd.read_parquet(tmp_path / "cache" / "daily_bars.parquet")
    cached_prices = pd.read_parquet(tmp_path / "prices.parquet")
    assert list(prices.columns) == ["date", "symbol", "open", "high", "low", "close", "amount", "volume"]
    assert list(cached_prices.columns) == ["date", "symbol", "open", "high", "low", "close", "amount", "volume"]
    assert prices.loc[0, "open"] == 1.0
    assert prices.loc[0, "high"] == 1.0
    assert prices.loc[0, "low"] == 1.0
    assert daily_bars.loc[0, "name"] == "贵州茅台"
    assert daily_bars.loc[0, "industry"] == "食品饮料"
    assert daily_bars.loc[0, "open"] == 1.0


def test_backfill_price_cache_fetches_only_missing_symbols(tmp_path, monkeypatch) -> None:
    fake = _FakeAkshare()
    monkeypatch.setattr(data_loader_akshare, "ak", fake)
    monkeypatch.setattr(data_loader_akshare.time, "sleep", lambda seconds: None)
    existing_prices = pd.DataFrame(
        [
            {"date": pd.Timestamp("2024-01-01"), "symbol": "600519", "close": 10.0, "amount": 1000.0},
        ]
    )
    existing_daily = pd.DataFrame(
        [
            {
                "date": pd.Timestamp("2024-01-01"),
                "symbol": "600519",
                "name": "贵州茅台",
                "industry": "食品饮料",
                "open": 1.0,
                "high": 1.0,
                "low": 1.0,
                "close": 10.0,
                "amount": 1000.0,
                "volume": 1.0,
                "source": "test",
                "adjust": "qfq",
                "updated_at": "2024-01-01T00:00:00+00:00",
            }
        ]
    )
    price_path = tmp_path / "prices.parquet"
    daily_path = tmp_path / "cache" / "daily_bars.parquet"
    existing_prices.to_parquet(price_path, index=False)
    data_loader_akshare.write_daily_bar_cache(existing_daily, daily_path)
    targets = pd.DataFrame(
        {
            "symbol": ["600519", "000001"],
            "name": ["贵州茅台", "平安银行"],
            "industry": ["食品饮料", "银行"],
        }
    )

    prices, daily_bars, failed = data_loader_akshare.backfill_price_cache(
        targets,
        {"start_date": "20230101"},
        price_path,
        daily_path,
    )

    assert failed == []
    assert fake.stock_calls == [
            {
                "symbol": "000001",
                "period": "daily",
                "start_date": "20230101",
                "end_date": fake.stock_calls[0]["end_date"],
                "adjust": "qfq",
            }
    ]
    assert set(prices["symbol"].astype(str).str.zfill(6)) == {"600519", "000001"}
    assert {"open", "high", "low", "volume"}.issubset(set(prices.columns))
    assert prices.loc[prices["symbol"].astype(str).eq("000001"), "open"].iloc[0] == 1.0
    assert set(daily_bars["symbol"].astype(str).str.zfill(6)) == {"600519", "000001"}
    assert daily_bars.loc[daily_bars["symbol"].astype(str).eq("000001"), "name"].iloc[0] == "平安银行"


def test_backfill_price_cache_refreshes_stale_existing_symbol(tmp_path, monkeypatch) -> None:
    fake = _FakeAkshare()
    monkeypatch.setattr(data_loader_akshare, "ak", fake)
    monkeypatch.setattr(data_loader_akshare.time, "sleep", lambda seconds: None)
    existing_prices = pd.DataFrame(
        [
            {"date": pd.Timestamp("2024-01-01"), "symbol": "600519", "close": 10.0, "amount": 1000.0},
        ]
    )
    existing_daily = pd.DataFrame(
        [
            {
                "date": pd.Timestamp("2024-01-01"),
                "symbol": "600519",
                "name": "贵州茅台",
                "industry": "食品饮料",
                "open": 1.0,
                "high": 1.0,
                "low": 1.0,
                "close": 10.0,
                "amount": 1000.0,
                "volume": 1.0,
                "source": "test",
                "adjust": "qfq",
                "updated_at": "2024-01-01T00:00:00+00:00",
            }
        ]
    )
    price_path = tmp_path / "prices.parquet"
    daily_path = tmp_path / "cache" / "daily_bars.parquet"
    existing_prices.to_parquet(price_path, index=False)
    data_loader_akshare.write_daily_bar_cache(existing_daily, daily_path)
    targets = pd.DataFrame(
        {
            "symbol": ["600519"],
            "name": ["贵州茅台"],
            "industry": ["食品饮料"],
            "trade_date": ["2024-01-02"],
        }
    )

    prices, daily_bars, failed = data_loader_akshare.backfill_price_cache(
        targets,
        {"start_date": "20240101"},
        price_path,
        daily_path,
    )

    assert failed == []
    assert fake.stock_calls == [
            {
                "symbol": "600519",
                "period": "daily",
                "start_date": "20240101",
                "end_date": fake.stock_calls[0]["end_date"],
                "adjust": "qfq",
            }
    ]
    stock_prices = prices.loc[prices["symbol"].astype(str).str.zfill(6).eq("600519")]
    assert stock_prices["date"].astype(str).max().startswith("2024-01-02")
    stock_daily = daily_bars.loc[daily_bars["symbol"].astype(str).str.zfill(6).eq("600519")]
    assert stock_daily["date"].astype(str).max().startswith("2024-01-02")


def test_backfill_price_cache_bounds_missing_limit_up_history_window(tmp_path, monkeypatch) -> None:
    fake = _FakeAkshare()
    monkeypatch.setattr(data_loader_akshare, "ak", fake)
    monkeypatch.setattr(data_loader_akshare.time, "sleep", lambda seconds: None)
    price_path = tmp_path / "prices.parquet"
    daily_path = tmp_path / "cache" / "daily_bars.parquet"
    targets = pd.DataFrame(
        {
            "symbol": ["603538"],
            "name": ["美诺华"],
            "industry": ["化学制药"],
            "trade_date": ["2026-07-20"],
        }
    )

    data_loader_akshare.backfill_price_cache(
        targets,
        {"start_date": "20180101"},
        price_path,
        daily_path,
    )

    assert fake.stock_calls[0]["symbol"] == "603538"
    assert fake.stock_calls[0]["start_date"] == "20250720"


def test_backfill_price_cache_reports_failed_symbols_without_dropping_existing_cache(tmp_path, monkeypatch) -> None:
    class FailingAkshare:
        def stock_zh_a_hist(self, **kwargs):
            raise ConnectionError("remote disconnected")

    monkeypatch.setattr(data_loader_akshare, "ak", FailingAkshare())
    monkeypatch.setattr(data_loader_akshare, "fetch_stock_hist_eastmoney", lambda **kwargs: (_ for _ in ()).throw(RuntimeError("fallback failed")))
    monkeypatch.setattr(data_loader_akshare.time, "sleep", lambda seconds: None)
    existing_prices = pd.DataFrame(
        [
            {"date": pd.Timestamp("2024-01-01"), "symbol": "600519", "close": 10.0, "amount": 1000.0},
        ]
    )
    price_path = tmp_path / "prices.parquet"
    daily_path = tmp_path / "cache" / "daily_bars.parquet"
    existing_prices.to_parquet(price_path, index=False)
    targets = pd.DataFrame({"symbol": ["000001"], "name": ["平安银行"], "industry": ["银行"]})

    prices, daily_bars, failed = data_loader_akshare.backfill_price_cache(
        targets,
        {"start_date": "20240101"},
        price_path,
        daily_path,
    )

    assert failed == ["000001"]
    assert prices["symbol"].astype(str).str.zfill(6).tolist() == ["600519"]
    assert daily_bars.empty


def test_backfill_price_cache_records_failure_and_preserves_last_known_good_rows(tmp_path, monkeypatch) -> None:
    price_path = tmp_path / "prices.parquet"
    daily_path = tmp_path / "cache" / "daily_bars.parquet"
    pd.DataFrame(
        [
            {"date": pd.Timestamp("2026-07-20"), "symbol": "603538", "close": 30.0, "amount": 1000.0},
        ]
    ).to_parquet(price_path, index=False)
    monkeypatch.setattr(
        data_loader_akshare,
        "fetch_stock_daily_bar",
        lambda *args, **kwargs: (_ for _ in ()).throw(TimeoutError("history request timed out")),
    )
    attempts: list[dict] = []

    prices, _daily_bars, failed = data_loader_akshare.backfill_price_cache(
        pd.DataFrame(
            {
                "symbol": ["603538"],
                "name": ["美诺华"],
                "industry": ["化学制药"],
                "trade_date": ["2026-07-21"],
            }
        ),
        {"start_date": "20250101"},
        price_path,
        daily_path,
        sleep_seconds=0,
        refresh_attempts=attempts,
    )

    assert failed == ["603538"]
    assert prices["symbol"].astype(str).str.zfill(6).tolist() == ["603538"]
    assert attempts[0]["state"] == "REFRESH_FAILED"
    assert attempts[0]["reason"].startswith("TimeoutError:")


def test_build_price_cache_uses_latest_cached_date_for_incremental_fetch(tmp_path, monkeypatch) -> None:
    fake = _FakeAkshare()
    monkeypatch.setattr(data_loader_akshare, "ak", fake)
    monkeypatch.setattr(data_loader_akshare.time, "sleep", lambda seconds: None)
    price_path = tmp_path / "prices.parquet"
    pd.DataFrame(
        [
            {"date": pd.Timestamp("2024-01-02"), "symbol": "600519", "close": 10.0, "amount": 1000.0},
        ]
    ).to_parquet(price_path, index=False)

    data_loader_akshare.build_price_cache(
        pd.DataFrame(
            {
                "symbol": ["600519", "000001"],
                "name": ["贵州茅台", "平安银行"],
                "industry": ["食品饮料", "银行"],
            }
        ),
        {"start_date": "20230101"},
        price_path,
        tmp_path / "cache" / "daily_bars.parquet",
    )

    calls = {call["symbol"]: call for call in fake.stock_calls}
    assert calls["600519"]["start_date"] == "20240102"
    assert calls["000001"]["start_date"] == "20230101"


def test_build_price_cache_continues_when_one_symbol_fails(tmp_path, monkeypatch) -> None:
    class PartiallyFailingAkshare:
        def stock_zh_a_hist(self, symbol: str, **kwargs):
            if symbol == "000001":
                raise ConnectionError("synthetic symbol failure")
            return pd.DataFrame(
                [
                    {"日期": "2024-01-01", "开盘": 1.0, "最高": 1.0, "最低": 1.0, "收盘": 10.0, "成交额": 1000.0},
                ]
            )

        def stock_zh_a_hist_tx(self, **kwargs):
            raise RuntimeError("tencent fallback failed")

    monkeypatch.setattr(data_loader_akshare, "ak", PartiallyFailingAkshare())
    monkeypatch.setattr(
        data_loader_akshare,
        "fetch_stock_hist_eastmoney",
        lambda **kwargs: (_ for _ in ()).throw(RuntimeError("eastmoney fallback failed")),
    )
    monkeypatch.setattr(data_loader_akshare.time, "sleep", lambda seconds: None)
    universe = pd.DataFrame(
        {
            "symbol": ["600519", "000001"],
            "name": ["贵州茅台", "平安银行"],
            "industry": ["食品饮料", "银行"],
        }
    )
    failed_symbols: list[str] = []

    prices = data_loader_akshare.build_price_cache(
        universe,
        {"start_date": "20240101"},
        tmp_path / "prices.parquet",
        tmp_path / "cache" / "daily_bars.parquet",
        failed_symbols=failed_symbols,
    )

    assert failed_symbols == ["000001"]
    assert prices["symbol"].astype(str).str.zfill(6).tolist() == ["600519"]
    daily_bars = pd.read_parquet(tmp_path / "cache" / "daily_bars.parquet")
    assert daily_bars["symbol"].astype(str).str.zfill(6).tolist() == ["600519"]


def test_build_price_cache_merges_partial_refresh_with_existing_cache(tmp_path, monkeypatch) -> None:
    class PartiallyFailingAkshare:
        def stock_zh_a_hist(self, symbol: str, **kwargs):
            if symbol == "000001":
                raise ConnectionError("synthetic symbol failure")
            return pd.DataFrame(
                [
                    {"日期": "2024-01-02", "开盘": 1.0, "最高": 1.0, "最低": 1.0, "收盘": 10.0, "成交额": 1000.0},
                ]
            )

        def stock_zh_a_hist_tx(self, **kwargs):
            raise RuntimeError("tencent fallback failed")

    monkeypatch.setattr(data_loader_akshare, "ak", PartiallyFailingAkshare())
    monkeypatch.setattr(
        data_loader_akshare,
        "fetch_stock_hist_eastmoney",
        lambda **kwargs: (_ for _ in ()).throw(RuntimeError("eastmoney fallback failed")),
    )
    monkeypatch.setattr(data_loader_akshare.time, "sleep", lambda seconds: None)
    price_path = tmp_path / "prices.parquet"
    daily_path = tmp_path / "cache" / "daily_bars.parquet"
    pd.DataFrame(
        [
            {"date": pd.Timestamp("2024-01-01"), "symbol": "603538", "close": 9.0, "amount": 900.0},
        ]
    ).to_parquet(price_path, index=False)
    data_loader_akshare.write_daily_bar_cache(
        pd.DataFrame(
            [
                {
                    "date": pd.Timestamp("2024-01-01"),
                    "symbol": "603538",
                    "name": "美诺华",
                    "industry": "化学制药",
                    "open": 9.0,
                    "high": 9.0,
                    "low": 9.0,
                    "close": 9.0,
                    "amount": 900.0,
                    "volume": 1.0,
                    "source": "existing",
                    "adjust": "qfq",
                    "updated_at": "2024-01-01T00:00:00+00:00",
                }
            ]
        ),
        daily_path,
    )
    failed_symbols: list[str] = []

    prices = data_loader_akshare.build_price_cache(
        pd.DataFrame(
            {
                "symbol": ["600519", "000001"],
                "name": ["贵州茅台", "平安银行"],
                "industry": ["食品饮料", "银行"],
            }
        ),
        {"start_date": "20240101"},
        price_path,
        daily_path,
        failed_symbols=failed_symbols,
    )

    assert failed_symbols == ["000001"]
    assert set(prices["symbol"].astype(str).str.zfill(6)) == {"600519", "603538"}
    cached_prices = pd.read_parquet(price_path)
    assert set(cached_prices["symbol"].astype(str).str.zfill(6)) == {"600519", "603538"}
    daily_bars = pd.read_parquet(daily_path)
    assert set(daily_bars["symbol"].astype(str).str.zfill(6)) == {"600519", "603538"}
