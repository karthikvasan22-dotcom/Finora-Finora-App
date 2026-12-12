from decimal import Decimal

import pytest

from app.services.calculations import (
    amortization_schedule,
    available_balance,
    calculate_emi,
    health_indicators,
    month_over_month_change,
    savings,
    savings_rate,
    yearly_savings,
)


def test_zero_percent_emi_divides_principal_evenly():
    assert calculate_emi(Decimal("1200.00"), Decimal("0"), 12) == Decimal("100.00")


def test_amortization_final_payment_clears_balance():
    schedule = amortization_schedule(Decimal("1000.00"), Decimal("12"), 12)
    assert len(schedule) == 12
    assert schedule[-1]["balance"] == Decimal("0.00")
    assert sum(row["principal"] for row in schedule) == Decimal("1000.00")


def test_savings_rate_is_null_when_income_is_zero():
    assert savings_rate(Decimal("0"), Decimal("0")) is None


def test_month_over_month_change_is_null_when_previous_is_zero():
    assert month_over_month_change(Decimal("50"), Decimal("0")) is None


def test_deficit_is_negative_and_health_label_is_high_spending():
    result = savings(Decimal("1000"), Decimal("1200"), Decimal("100"))
    indicators = health_indicators(
        Decimal("1000"), Decimal("1200"), Decimal("100"), Decimal("1000")
    )
    assert result == Decimal("-300.00")
    assert indicators["overall"] == "High Spending"
    assert indicators["savings_rate"]["value"] == Decimal("-30.00")


def test_available_balance_deducts_paid_emi_and_yearly_savings_is_monthly_times_12():
    assert available_balance(
        Decimal("3000"), Decimal("900"), Decimal("500")
    ) == Decimal("1600.00")
    assert yearly_savings(Decimal("-25.00")) == Decimal("-300.00")


def test_money_calculations_reject_float_inputs():
    with pytest.raises(TypeError):
        calculate_emi(100.0, Decimal("0"), 12)
