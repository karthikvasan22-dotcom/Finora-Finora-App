"""Money calculations shared by the API and dashboard."""

from decimal import Decimal, ROUND_HALF_UP

CENT = Decimal("0.01")
ZERO = Decimal("0.00")
ONE_HUNDRED = Decimal("100")

SAVINGS_RATE_HEALTHY = Decimal("20")
SAVINGS_RATE_ATTENTION = Decimal("10")
EMI_BURDEN_HEALTHY = Decimal("30")
EMI_BURDEN_ATTENTION = Decimal("40")
BUDGET_USAGE_HEALTHY = Decimal("80")
EXPENSE_RATIO_HEALTHY = Decimal("70")
EXPENSE_RATIO_ATTENTION = Decimal("90")

_LABEL_SEVERITY = {
    "Healthy": 0,
    "Needs Attention": 1,
    "High Spending": 2,
}


def _decimal(value):
    if isinstance(value, float):
        raise TypeError("Pass money values as Decimal, string, or integer, not float.")
    if not isinstance(value, (Decimal, str, int)):
        raise TypeError("Value must be Decimal, string, or integer.")
    return Decimal(value)


def money(value):
    """Convert an exact numeric input to currency precision."""
    return _decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def calculate_emi(principal, annual_interest_rate, term_months):
    """Return the fixed monthly payment, rounded to the nearest cent."""
    principal = money(principal)
    annual_interest_rate = _decimal(annual_interest_rate)
    if principal <= ZERO:
        raise ValueError("Principal must be greater than zero.")
    if annual_interest_rate < 0:
        raise ValueError("Annual interest rate cannot be negative.")
    if not isinstance(term_months, int) or isinstance(term_months, bool):
        raise TypeError("Term in months must be an integer.")
    if term_months <= 0:
        raise ValueError("Term in months must be greater than zero.")

    if annual_interest_rate == 0:
        return money(principal / term_months)

    monthly_rate = annual_interest_rate / Decimal("1200")
    growth = (Decimal("1") + monthly_rate) ** term_months
    payment = principal * monthly_rate * growth / (growth - Decimal("1"))
    return money(payment)


def amortization_schedule(principal, annual_interest_rate, term_months):
    """Return monthly payment details, adjusting the final payment to clear the balance."""
    principal = money(principal)
    payment = calculate_emi(principal, annual_interest_rate, term_months)
    monthly_rate = _decimal(annual_interest_rate) / Decimal("1200")
    balance = principal
    schedule = []

    for month in range(1, term_months + 1):
        interest = money(balance * monthly_rate)
        regular_payment = payment
        if month == term_months:
            regular_payment = money(balance + interest)
        principal_paid = money(regular_payment - interest)
        balance = money(balance - principal_paid)
        if balance < ZERO:
            principal_paid = money(principal_paid + balance)
            regular_payment = money(interest + principal_paid)
            balance = ZERO
        schedule.append(
            {
                "month": month,
                "payment": regular_payment,
                "principal": principal_paid,
                "interest": interest,
                "balance": balance,
            }
        )
        if balance == ZERO:
            break

    return schedule


def savings(income, expenses, emi_obligation):
    """Calculate savings after expenses and the month's EMI obligation."""
    return money(money(income) - money(expenses) - money(emi_obligation))


def savings_rate(savings_amount, income):
    """Return savings as a percentage of income, or None when income is zero."""
    income = money(income)
    if income == ZERO:
        return None
    return (money(savings_amount) / income * ONE_HUNDRED).quantize(
        CENT, rounding=ROUND_HALF_UP
    )


def available_balance(income_received, expenses_to_date, emis_paid):
    """Calculate cash available using only EMIs marked paid."""
    return money(
        money(income_received) - money(expenses_to_date) - money(emis_paid)
    )


def month_over_month_change(current, previous):
    """Return percentage change, or None if the previous month had no value."""
    current = money(current)
    previous = money(previous)
    if previous == ZERO:
        return None
    return ((current - previous) / abs(previous) * ONE_HUNDRED).quantize(
        CENT, rounding=ROUND_HALF_UP
    )


def yearly_savings(monthly_savings):
    """Project a year by multiplying this month's savings by twelve."""
    return money(money(monthly_savings) * 12)


def _indicator(value, label, reason):
    return {"value": value, "label": label, "reason": reason}


def health_indicators(income, expenses, emi_obligation, budget_amount):
    """Describe four monthly financial-health indicators without giving advice."""
    income = money(income)
    expenses = money(expenses)
    emi_obligation = money(emi_obligation)
    budget_amount = money(budget_amount)

    if income == ZERO:
        savings_indicator = _indicator(
            None, "Needs Attention", "No income is recorded for this month."
        )
        emi_indicator = _indicator(
            None, "Needs Attention", "EMI burden cannot be compared without income."
        )
        expense_indicator = _indicator(
            None, "Needs Attention", "Expenses cannot be compared without income."
        )
    else:
        savings_percent = savings_rate(
            savings(income, expenses, emi_obligation), income
        )
        if savings_percent >= SAVINGS_RATE_HEALTHY:
            savings_label = "Healthy"
        elif savings_percent >= SAVINGS_RATE_ATTENTION:
            savings_label = "Needs Attention"
        else:
            savings_label = "High Spending"
        savings_indicator = _indicator(
            savings_percent,
            savings_label,
            f"Savings after expenses and EMIs are {savings_percent}% of income.",
        )

        emi_percent = (emi_obligation / income * ONE_HUNDRED).quantize(
            CENT, rounding=ROUND_HALF_UP
        )
        if emi_percent <= EMI_BURDEN_HEALTHY:
            emi_label = "Healthy"
        elif emi_percent <= EMI_BURDEN_ATTENTION:
            emi_label = "Needs Attention"
        else:
            emi_label = "High Spending"
        emi_indicator = _indicator(
            emi_percent,
            emi_label,
            f"EMI obligations are {emi_percent}% of income.",
        )

        expense_percent = (expenses / income * ONE_HUNDRED).quantize(
            CENT, rounding=ROUND_HALF_UP
        )
        if expense_percent <= EXPENSE_RATIO_HEALTHY:
            expense_label = "Healthy"
        elif expense_percent <= EXPENSE_RATIO_ATTENTION:
            expense_label = "Needs Attention"
        else:
            expense_label = "High Spending"
        expense_indicator = _indicator(
            expense_percent,
            expense_label,
            f"Recorded expenses are {expense_percent}% of income.",
        )

    if budget_amount <= ZERO:
        budget_indicator = _indicator(
            None, "Needs Attention", "No monthly budget is recorded for comparison."
        )
    else:
        budget_percent = (expenses / budget_amount * ONE_HUNDRED).quantize(
            CENT, rounding=ROUND_HALF_UP
        )
        if budget_percent <= BUDGET_USAGE_HEALTHY:
            budget_label = "Healthy"
        elif budget_percent <= ONE_HUNDRED:
            budget_label = "Needs Attention"
        else:
            budget_label = "High Spending"
        budget_indicator = _indicator(
            budget_percent,
            budget_label,
            f"Recorded expenses use {budget_percent}% of the monthly budget.",
        )

    indicators = {
        "savings_rate": savings_indicator,
        "emi_burden": emi_indicator,
        "budget_usage": budget_indicator,
        "expense_ratio": expense_indicator,
    }
    indicators["overall"] = max(
        (indicator["label"] for indicator in indicators.values()),
        key=_LABEL_SEVERITY.__getitem__,
    )
    return indicators
