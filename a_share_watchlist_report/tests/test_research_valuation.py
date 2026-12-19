import pytest

from src.research.valuation import calculate_dcf, calculate_reverse_dcf


def test_calculate_dcf_returns_value_per_share_and_assumptions() -> None:
    result = calculate_dcf(
        free_cash_flow=1_000_000_000,
        shares_outstanding=100_000_000,
        net_cash=500_000_000,
        discount_rate=0.10,
        growth_rate=0.05,
        terminal_growth_rate=0.02,
        years=5,
    )

    assert result["value_per_share"] > 100
    assert result["equity_value"] > result["present_value_cash_flows"]
    assert result["assumptions"]["terminal_growth_rate"] == 0.02


def test_calculate_reverse_dcf_estimates_implied_growth() -> None:
    result = calculate_reverse_dcf(
        current_price=160,
        free_cash_flow=1_000_000_000,
        shares_outstanding=100_000_000,
        net_cash=500_000_000,
        discount_rate=0.10,
        terminal_growth_rate=0.02,
        years=5,
    )

    assert 0 < result["implied_growth_rate"] < 0.2
    assert result["model_price"] == pytest.approx(160, rel=0.01)


def test_dcf_rejects_invalid_terminal_assumptions() -> None:
    with pytest.raises(ValueError):
        calculate_dcf(
            free_cash_flow=1,
            shares_outstanding=1,
            discount_rate=0.02,
            growth_rate=0.01,
            terminal_growth_rate=0.02,
        )
