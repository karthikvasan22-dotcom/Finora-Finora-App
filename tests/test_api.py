import io
import zipfile


def register(client, username, email):
    response = client.post(
        "/api/auth/register",
        json={"username": username, "email": email, "password": "secure-pass-123"},
    )
    assert response.status_code == 201


def test_transaction_export_zip_includes_csv_and_placeholder_image(client):
    register(client, "exportuser", "export@example.com")
    client.post(
        "/api/transactions",
        json={
            "type": "expense",
            "description": "Lunch",
            "amount": "12.50",
            "date": "2026-12-01",
        },
    )

    response = client.get("/api/export.zip")

    assert response.status_code == 200
    assert response.mimetype == "application/zip"
    with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
        assert set(archive.namelist()) == {"transactions.csv", "json.png"}
        assert b"Lunch" in archive.read("transactions.csv")
        assert archive.read("json.png").startswith(b"\x89PNG")


def test_user_cannot_access_another_users_transaction(client):
    register(client, "alice", "alice@example.com")
    created = client.post(
        "/api/transactions",
        json={
            "type": "expense",
            "description": "Lunch",
            "amount": "12.50",
            "date": "2026-12-01",
        },
    )
    transaction_id = created.get_json()["transaction"]["id"]
    client.post("/api/auth/logout")

    register(client, "bob", "bob@example.com")
    response = client.patch(
        f"/api/transactions/{transaction_id}", json={"amount": "1.00"}
    )
    assert response.status_code == 404


def test_duplicate_emi_payment_returns_conflict(client):
    register(client, "loanuser", "loanuser@example.com")
    created = client.post(
        "/api/loans",
        json={
            "name": "Car loan",
            "lender": "Example Bank",
            "principal": "1200.00",
            "annual_interest_rate": "0",
            "term_months": 3,
            "start_date": "2026-10-15",
            "due_day": 10,
        },
    )
    assert created.status_code == 201
    loan_id = created.get_json()["loan"]["id"]

    first = client.post(f"/api/loans/{loan_id}/emis/2026-11/pay")
    second = client.post(f"/api/loans/{loan_id}/emis/2026-11/pay")

    assert first.status_code == 200
    assert second.status_code == 409
    loan_summary = client.get("/api/loans").get_json()
    assert loan_summary["summary"]["monthly_emi"] == "400.00"
    assert loan_summary["loans"][0]["outstanding_principal"] == "800.00"
    assert client.get("/api/emis?month=2026-11").get_json()["emis"][0]["status"] == "paid"


def test_recurring_generation_is_idempotent(client):
    register(client, "repeatuser", "repeatuser@example.com")
    created = client.post(
        "/api/recurring",
        json={
            "name": "Monthly salary",
            "type": "income",
            "payment_type": "salary",
            "amount": "2500.00",
            "payment_day": 1,
            "starts_on": "2026-01-01",
        },
    )
    assert created.status_code == 201
    skipped = client.post(
        "/api/recurring",
        json={
            "name": "Starts after the payment day",
            "type": "expense",
            "payment_type": "bill",
            "amount": "40.00",
            "payment_day": 1,
            "starts_on": "2026-12-31",
        },
    )
    assert skipped.status_code == 201

    first = client.post("/api/recurring/generate?month=2026-12")
    second = client.post("/api/recurring/generate?month=2026-12")

    assert first.get_json()["generated"] == 1
    assert second.get_json()["generated"] == 0
    assert len(client.get("/api/transactions").get_json()["transactions"]) == 1


def test_transaction_rejects_fractional_cents_and_impossible_dates(client):
    register(client, "validationuser", "validation@example.com")
    invalid_amount = client.post(
        "/api/transactions",
        json={
            "type": "expense",
            "description": "Too precise",
            "amount": "1.001",
            "date": "2026-12-01",
        },
    )
    invalid_date = client.post(
        "/api/transactions",
        json={
            "type": "expense",
            "description": "Not a date",
            "amount": "1.00",
            "date": "2026-02-30",
        },
    )
    assert invalid_amount.status_code == 400
    assert invalid_date.status_code == 400


def test_dashboard_returns_zero_income_as_null_savings_rate(client):
    register(client, "dashboarduser", "dashboard@example.com")
    response = client.get("/api/dashboard?month=2026-12")
    result = response.get_json()
    assert response.status_code == 200
    assert result["totals"]["savings_rate"] is None
    assert result["totals"]["available_balance"] == "0.00"
    assert result["health"]["overall"] == "Needs Attention"
    assert set(result["charts"]) == {
        "income_expenses",
        "expense_categories",
        "daily_spending",
        "emi_by_loan",
    }


def test_homepage_serves_the_dashboard_and_auth_shell(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"Finora" in response.data
    assert b"Add an expense" in response.data


def test_transaction_period_summary_uses_selected_calendar_month(client):
    register(client, "summaryuser", "summary@example.com")
    client.post(
        "/api/transactions",
        json={
            "type": "income",
            "description": "Pay",
            "amount": "1000.00",
            "date": "2026-12-01",
        },
    )
    client.post(
        "/api/transactions",
        json={
            "type": "expense",
            "description": "Food",
            "amount": "125.25",
            "date": "2026-12-02",
        },
    )
    result = client.get(
        "/api/transactions/summary?period=monthly&date=2026-12-04"
    ).get_json()
    assert result["income"] == "1000.00"
    assert result["expenses"] == "125.25"
    assert result["net"] == "874.75"


def test_budget_overage_and_savings_goal_remaining_are_exact(client):
    register(client, "budgetuser", "budget@example.com")
    client.post(
        "/api/transactions",
        json={
            "type": "expense",
            "description": "Clinic",
            "amount": "125.25",
            "date": "2026-12-02",
        },
    )
    client.post(
        "/api/budgets",
        json={"month": "2026-12", "amount": "100.00", "category_id": None},
    )
    budget = client.get("/api/budgets?month=2026-12").get_json()["budgets"][0]
    goal = client.post(
        "/api/savings-goals",
        json={"name": "Trip", "target_amount": "300.00", "current_amount": "25.50"},
    ).get_json()["goal"]
    assert budget["over_amount"] == "25.25"
    assert budget["used_percent"] == "125.25"
    assert goal["remaining_amount"] == "274.50"


def test_recurring_items_are_user_scoped_and_can_be_paused(client):
    register(client, "recurringowner", "recurring-owner@example.com")
    created = client.post(
        "/api/recurring",
        json={
            "name": "Internet",
            "type": "expense",
            "payment_type": "bill",
            "amount": "55.00",
            "payment_day": 10,
            "starts_on": "2026-01-01",
        },
    )
    recurring_id = created.get_json()["id"]
    paused = client.patch(
        f"/api/recurring/{recurring_id}", json={"active": False}
    )
    assert paused.status_code == 200
    assert client.get("/api/recurring").get_json()["recurring"][0]["active"] is False

    client.post("/api/auth/logout")
    register(client, "otherowner", "other-owner@example.com")
    assert client.get("/api/recurring").get_json()["recurring"] == []
    assert client.delete(f"/api/recurring/{recurring_id}").status_code == 404
