from datetime import date, datetime, timezone
from decimal import Decimal

from werkzeug.security import generate_password_hash

from app import create_app
from app.extensions import db
from app.models import (
    Budget,
    Category,
    EmiPayment,
    Loan,
    RecurringPayment,
    SavingsGoal,
    Transaction,
    User,
)
from app.services.calculations import amortization_schedule, calculate_emi

DEMO_USERNAME = "demo"
DEMO_EMAIL = "demo@finora.app"
DEMO_PASSWORD = "FinoraDemo2026!"

DEFAULT_CATEGORIES = {
    "Food & dining": "expense",
    "Housing": "expense",
    "Transport": "expense",
    "Utilities": "expense",
    "Health": "expense",
    "Shopping": "expense",
    "Personal": "expense",
    "Salary": "income",
}


def previous_month(month):
    if month.month == 1:
        return date(month.year - 1, 12, 1)
    return date(month.year, month.month - 1, 1)


def next_month(month):
    if month.month == 12:
        return date(month.year + 1, 1, 1)
    return date(month.year, month.month + 1, 1)


def seed_database():
    db.create_all()
    categories = {}
    for name, kind in DEFAULT_CATEGORIES.items():
        category = Category.query.filter_by(user_id=None, name=name).first()
        if category is None:
            category = Category(
                user_id=None, name=name, transaction_type=kind
            )
            db.session.add(category)
        else:
            category.transaction_type = kind
        categories[name] = category
    db.session.flush()

    user = User.query.filter_by(email=DEMO_EMAIL).first()
    if user is None:
        user = User(
            username=DEMO_USERNAME,
            email=DEMO_EMAIL,
            password_hash=generate_password_hash(DEMO_PASSWORD),
            currency="USD",
            theme="system",
        )
        db.session.add(user)
        db.session.flush()

    current_month = date.today().replace(day=1)
    prior_month = previous_month(current_month)
    two_months_ago = previous_month(prior_month)

    recurring_specs = [
        {
            "name": "Monthly salary",
            "type": "income",
            "payment_type": "salary",
            "amount": Decimal("5200.00"),
            "day": 1,
            "category": categories["Salary"],
        },
        {
            "name": "Apartment rent",
            "type": "expense",
            "payment_type": "rent",
            "amount": Decimal("1650.00"),
            "day": 1,
            "category": categories["Housing"],
        },
    ]
    recurring_items = []
    for spec in recurring_specs:
        item = RecurringPayment.query.filter_by(
            user_id=user.id, name=spec["name"]
        ).first()
        if item is None:
            item = RecurringPayment(
                user_id=user.id,
                name=spec["name"],
                transaction_type=spec["type"],
                payment_type=spec["payment_type"],
                amount=spec["amount"],
                payment_day=spec["day"],
                category=spec["category"],
                starts_on=prior_month,
                active=True,
            )
            db.session.add(item)
            db.session.flush()
        recurring_items.append(item)

    for item in recurring_items:
        for month in (prior_month, current_month):
            exists = Transaction.query.filter_by(
                user_id=user.id,
                source_recurring_id=item.id,
                recurring_month=month,
            ).first()
            if exists is None:
                db.session.add(
                    Transaction(
                        user_id=user.id,
                        category_id=item.category_id,
                        source_recurring_id=item.id,
                        recurring_month=month,
                        transaction_type=item.transaction_type,
                        description=item.name,
                        amount=item.amount,
                        transaction_date=date(
                            month.year, month.month, item.payment_day
                        ),
                    )
                )

    sample_transactions = [
        (prior_month, 6, "Weekly groceries", "Food & dining", "expense", "126.40"),
        (prior_month, 14, "Transit pass", "Transport", "expense", "88.00"),
        (prior_month, 21, "Electric bill", "Utilities", "expense", "94.35"),
        (current_month, 3, "Groceries", "Food & dining", "expense", "84.60"),
        (current_month, 3, "Coffee with a friend", "Food & dining", "expense", "18.50"),
        (current_month, 4, "Transit pass", "Transport", "expense", "88.00"),
    ]
    for month, day, description, category, kind, amount in sample_transactions:
        transaction_date = date(month.year, month.month, min(day, date.today().day)) if month == current_month else date(month.year, month.month, day)
        exists = Transaction.query.filter_by(
            user_id=user.id,
            description=description,
            transaction_date=transaction_date,
        ).first()
        if exists is None:
            db.session.add(
                Transaction(
                    user_id=user.id,
                    category=categories[category],
                    transaction_type=kind,
                    description=description,
                    amount=Decimal(amount),
                    transaction_date=transaction_date,
                )
            )

    loan = Loan.query.filter_by(user_id=user.id, name="Personal loan").first()
    if loan is None:
        principal = Decimal("8500.00")
        annual_rate = Decimal("7.5")
        term_months = 24
        loan = Loan(
            user_id=user.id,
            name="Personal loan",
            lender="Northstar Credit",
            principal=principal,
            annual_interest_rate=annual_rate,
            term_months=term_months,
            emi_amount=calculate_emi(principal, annual_rate, term_months),
            start_date=two_months_ago,
            due_day=12,
        )
        db.session.add(loan)
        db.session.flush()
        due_month = next_month(two_months_ago)
        schedule = amortization_schedule(principal, annual_rate, term_months)
        for index, installment in enumerate(schedule):
            due_date = date(due_month.year, due_month.month, loan.due_day)
            paid = index == 0
            db.session.add(
                EmiPayment(
                    user_id=user.id,
                    loan_id=loan.id,
                    due_month=due_month,
                    due_date=due_date,
                    amount=installment["payment"],
                    status="paid" if paid else "due",
                    paid_at=datetime.now(timezone.utc) if paid else None,
                )
            )
            due_month = next_month(due_month)

    budgets = [
        (None, Decimal("3200.00")),
        (categories["Housing"], Decimal("1850.00")),
        (categories["Food & dining"], Decimal("600.00")),
        (categories["Transport"], Decimal("220.00")),
    ]
    for category, amount in budgets:
        budget = Budget.query.filter_by(
            user_id=user.id,
            month=current_month,
            category_id=category.id if category else None,
        ).first()
        if budget is None:
            db.session.add(
                Budget(
                    user_id=user.id,
                    category=category,
                    month=current_month,
                    amount=amount,
                )
            )

    goal = SavingsGoal.query.filter_by(
        user_id=user.id, name="Emergency reserve"
    ).first()
    if goal is None:
        db.session.add(
            SavingsGoal(
                user_id=user.id,
                name="Emergency reserve",
                target_amount=Decimal("6000.00"),
                current_amount=Decimal("2250.00"),
                target_date=None,
            )
        )

    db.session.commit()
    return user


if __name__ == "__main__":
    application = create_app()
    with application.app_context():
        seed_database()
        print(f"Seeded Finora demo account: {DEMO_EMAIL}")
        print(f"Demo password: {DEMO_PASSWORD}")
