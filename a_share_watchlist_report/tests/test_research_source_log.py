from src.research.source_log import SourceEntry, SourceLog


def test_source_log_records_success_and_failure() -> None:
    log = SourceLog()

    log.add(
        SourceEntry(
            name="limit_up_pool",
            source_type="csv",
            path="output/limit_up_pool.csv",
            as_of="2026-07-10",
            fields=["symbol", "name", "trade_date"],
            row_count=3,
            is_cached=True,
        )
    )
    log.add_error("price_history", "HISTORY_GAP")

    payload = log.to_dict()

    assert payload["ok"] is False
    assert payload["sources"][0]["name"] == "limit_up_pool"
    assert payload["sources"][0]["is_cached"] is True
    assert payload["sources"][0]["row_count"] == 3
    assert payload["errors"] == [{"name": "price_history", "message": "HISTORY_GAP"}]
