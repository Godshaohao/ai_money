from typing import Any


def calculate_dcf(
    *,
    free_cash_flow: float,
    shares_outstanding: float,
    discount_rate: float,
    growth_rate: float,
    terminal_growth_rate: float,
    years: int = 5,
    net_cash: float = 0.0,
) -> dict[str, Any]:
    _validate_inputs(free_cash_flow, shares_outstanding, discount_rate, terminal_growth_rate, years)

    present_value_cash_flows = 0.0
    cash_flow = float(free_cash_flow)
    for year in range(1, years + 1):
        cash_flow *= 1 + growth_rate
        present_value_cash_flows += cash_flow / ((1 + discount_rate) ** year)

    terminal_value = cash_flow * (1 + terminal_growth_rate) / (discount_rate - terminal_growth_rate)
    present_value_terminal = terminal_value / ((1 + discount_rate) ** years)
    enterprise_value = present_value_cash_flows + present_value_terminal
    equity_value = enterprise_value + net_cash
    value_per_share = equity_value / shares_outstanding
    return {
        "value_per_share": round(value_per_share, 4),
        "equity_value": round(equity_value, 4),
        "enterprise_value": round(enterprise_value, 4),
        "present_value_cash_flows": round(present_value_cash_flows, 4),
        "present_value_terminal": round(present_value_terminal, 4),
        "assumptions": {
            "free_cash_flow": free_cash_flow,
            "shares_outstanding": shares_outstanding,
            "net_cash": net_cash,
            "discount_rate": discount_rate,
            "growth_rate": growth_rate,
            "terminal_growth_rate": terminal_growth_rate,
            "years": years,
        },
        "usage": "仅用于投研复核的假设压力测试。",
    }


def calculate_reverse_dcf(
    *,
    current_price: float,
    free_cash_flow: float,
    shares_outstanding: float,
    discount_rate: float,
    terminal_growth_rate: float,
    years: int = 5,
    net_cash: float = 0.0,
) -> dict[str, Any]:
    _validate_inputs(free_cash_flow, shares_outstanding, discount_rate, terminal_growth_rate, years)
    if current_price <= 0:
        raise ValueError("current_price must be positive")

    low = -0.5
    high = 0.5
    model_price = 0.0
    midpoint = 0.0
    for _ in range(80):
        midpoint = (low + high) / 2
        model_price = calculate_dcf(
            free_cash_flow=free_cash_flow,
            shares_outstanding=shares_outstanding,
            net_cash=net_cash,
            discount_rate=discount_rate,
            growth_rate=midpoint,
            terminal_growth_rate=terminal_growth_rate,
            years=years,
        )["value_per_share"]
        if model_price < current_price:
            low = midpoint
        else:
            high = midpoint

    return {
        "implied_growth_rate": round(midpoint, 6),
        "model_price": round(model_price, 4),
        "current_price": current_price,
        "assumptions": {
            "free_cash_flow": free_cash_flow,
            "shares_outstanding": shares_outstanding,
            "net_cash": net_cash,
            "discount_rate": discount_rate,
            "terminal_growth_rate": terminal_growth_rate,
            "years": years,
        },
        "usage": "仅用于投研复核的隐含增长假设估算。",
    }


def _validate_inputs(
    free_cash_flow: float,
    shares_outstanding: float,
    discount_rate: float,
    terminal_growth_rate: float,
    years: int,
) -> None:
    if shares_outstanding <= 0:
        raise ValueError("shares_outstanding must be positive")
    if years <= 0:
        raise ValueError("years must be positive")
    if discount_rate <= terminal_growth_rate:
        raise ValueError("discount_rate must be greater than terminal_growth_rate")
    if free_cash_flow == 0:
        raise ValueError("free_cash_flow must not be zero")
