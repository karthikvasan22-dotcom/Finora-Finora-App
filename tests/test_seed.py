from app.models import Budget, Category, EmiPayment, Loan, RecurringPayment, SavingsGoal, Transaction, User
from seed import seed_database


def test_seed_can_run_more_than_once_without_duplicates(app):
    with app.app_context():
        seed_database()
        counts = {
            "users": User.query.count(),
            "categories": Category.query.count(),
            "transactions": Transaction.query.count(),
            "recurring": RecurringPayment.query.count(),
            "loans": Loan.query.count(),
            "emis": EmiPayment.query.count(),
            "budgets": Budget.query.count(),
            "goals": SavingsGoal.query.count(),
        }
        seed_database()
        assert counts == {
            "users": User.query.count(),
            "categories": Category.query.count(),
            "transactions": Transaction.query.count(),
            "recurring": RecurringPayment.query.count(),
            "loans": Loan.query.count(),
            "emis": EmiPayment.query.count(),
            "budgets": Budget.query.count(),
            "goals": SavingsGoal.query.count(),
        }
