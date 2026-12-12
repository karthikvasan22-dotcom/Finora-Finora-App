from datetime import datetime, timezone
from decimal import Decimal

from flask_login import UserMixin
from sqlalchemy import CheckConstraint, Index, UniqueConstraint

from app.extensions import db


class User(UserMixin, db.Model):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("theme IN ('system', 'light', 'dark')", name="ck_users_theme"),
    )

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), nullable=False, unique=True)
    email = db.Column(db.String(255), nullable=False, unique=True)
    password_hash = db.Column(db.String(255), nullable=False)
    currency = db.Column(db.String(3), nullable=False, default="USD")
    theme = db.Column(db.String(10), nullable=False, default="system")
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    categories = db.relationship(
        "Category", back_populates="user", cascade="all, delete-orphan"
    )
    transactions = db.relationship(
        "Transaction", back_populates="user", cascade="all, delete-orphan"
    )
    recurring_payments = db.relationship(
        "RecurringPayment", back_populates="user", cascade="all, delete-orphan"
    )
    loans = db.relationship(
        "Loan", back_populates="user", cascade="all, delete-orphan"
    )
    emi_payments = db.relationship(
        "EmiPayment", back_populates="user", cascade="all, delete-orphan"
    )
    budgets = db.relationship(
        "Budget", back_populates="user", cascade="all, delete-orphan"
    )
    savings_goals = db.relationship(
        "SavingsGoal", back_populates="user", cascade="all, delete-orphan"
    )


class Category(db.Model):
    __tablename__ = "categories"
    __table_args__ = (
        CheckConstraint(
            "transaction_type IN ('income', 'expense', 'both')",
            name="ck_categories_transaction_type",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    name = db.Column(db.String(80), nullable=False)
    transaction_type = db.Column(db.String(10), nullable=False, default="both")
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    user = db.relationship("User", back_populates="categories")
    transactions = db.relationship("Transaction", back_populates="category")
    recurring_payments = db.relationship(
        "RecurringPayment", back_populates="category"
    )
    budgets = db.relationship("Budget", back_populates="category")


class Transaction(db.Model):
    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint(
            "transaction_type IN ('income', 'expense')",
            name="ck_transactions_type",
        ),
        CheckConstraint("amount > 0", name="ck_transactions_amount_positive"),
        UniqueConstraint(
            "source_recurring_id",
            "recurring_month",
            name="uq_transactions_recurring_month",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    category_id = db.Column(
        db.Integer, db.ForeignKey("categories.id", ondelete="SET NULL")
    )
    source_recurring_id = db.Column(
        db.Integer,
        db.ForeignKey("recurring_payments.id", ondelete="SET NULL"),
        nullable=True,
    )
    recurring_month = db.Column(db.Date, nullable=True)
    transaction_type = db.Column(db.String(10), nullable=False)
    description = db.Column(db.String(160), nullable=False)
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    transaction_date = db.Column(db.Date, nullable=False)
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    user = db.relationship("User", back_populates="transactions")
    category = db.relationship("Category", back_populates="transactions")
    source_recurring = db.relationship(
        "RecurringPayment", back_populates="generated_transactions"
    )


class RecurringPayment(db.Model):
    __tablename__ = "recurring_payments"
    __table_args__ = (
        CheckConstraint(
            "payment_type IN ('salary', 'rent', 'subscription', 'bill')",
            name="ck_recurring_payments_type",
        ),
        CheckConstraint("amount > 0", name="ck_recurring_payments_amount_positive"),
        CheckConstraint("payment_day BETWEEN 1 AND 28", name="ck_recurring_day"),
        CheckConstraint(
            "transaction_type IN ('income', 'expense')",
            name="ck_recurring_transaction_type",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    category_id = db.Column(
        db.Integer, db.ForeignKey("categories.id", ondelete="SET NULL")
    )
    payment_type = db.Column(db.String(20), nullable=False)
    transaction_type = db.Column(db.String(10), nullable=False, default="expense")
    name = db.Column(db.String(120), nullable=False)
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    payment_day = db.Column(db.Integer, nullable=False)
    starts_on = db.Column(db.Date, nullable=False)
    ends_on = db.Column(db.Date, nullable=True)
    active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    user = db.relationship("User", back_populates="recurring_payments")
    category = db.relationship("Category", back_populates="recurring_payments")
    generated_transactions = db.relationship(
        "Transaction", back_populates="source_recurring"
    )


class Loan(db.Model):
    __tablename__ = "loans"
    __table_args__ = (
        CheckConstraint("principal > 0", name="ck_loans_principal_positive"),
        CheckConstraint(
            "annual_interest_rate >= 0", name="ck_loans_rate_nonnegative"
        ),
        CheckConstraint("term_months > 0", name="ck_loans_term_positive"),
        CheckConstraint("emi_amount > 0", name="ck_loans_emi_positive"),
        CheckConstraint("due_day BETWEEN 1 AND 28", name="ck_loans_due_day"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    lender = db.Column(db.String(120), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    principal = db.Column(db.Numeric(12, 2), nullable=False)
    annual_interest_rate = db.Column(db.Numeric(7, 4), nullable=False)
    term_months = db.Column(db.Integer, nullable=False)
    emi_amount = db.Column(db.Numeric(12, 2), nullable=False)
    start_date = db.Column(db.Date, nullable=False)
    due_day = db.Column(db.Integer, nullable=False)
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    user = db.relationship("User", back_populates="loans")
    emi_payments = db.relationship(
        "EmiPayment", back_populates="loan", cascade="all, delete-orphan"
    )


class EmiPayment(db.Model):
    __tablename__ = "emi_payments"
    __table_args__ = (
        UniqueConstraint("loan_id", "due_month", name="uq_emi_loan_due_month"),
        CheckConstraint("amount > 0", name="ck_emi_amount_positive"),
        CheckConstraint(
            "status IN ('due', 'paid')", name="ck_emi_payment_status"
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    loan_id = db.Column(
        db.Integer, db.ForeignKey("loans.id", ondelete="CASCADE"), nullable=False
    )
    due_month = db.Column(db.Date, nullable=False)
    due_date = db.Column(db.Date, nullable=False)
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    status = db.Column(db.String(10), nullable=False, default="due")
    paid_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    user = db.relationship("User", back_populates="emi_payments")
    loan = db.relationship("Loan", back_populates="emi_payments")


class Budget(db.Model):
    __tablename__ = "budgets"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_budgets_amount_positive"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    category_id = db.Column(
        db.Integer, db.ForeignKey("categories.id", ondelete="SET NULL")
    )
    month = db.Column(db.Date, nullable=False)
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    user = db.relationship("User", back_populates="budgets")
    category = db.relationship("Category", back_populates="budgets")


class SavingsGoal(db.Model):
    __tablename__ = "savings_goals"
    __table_args__ = (
        CheckConstraint(
            "target_amount > 0", name="ck_savings_goals_target_positive"
        ),
        CheckConstraint(
            "current_amount >= 0", name="ck_savings_goals_current_nonnegative"
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name = db.Column(db.String(120), nullable=False)
    target_amount = db.Column(db.Numeric(12, 2), nullable=False)
    current_amount = db.Column(
        db.Numeric(12, 2), nullable=False, default=Decimal("0.00")
    )
    target_date = db.Column(db.Date, nullable=True)
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

    user = db.relationship("User", back_populates="savings_goals")


Index("ix_transactions_user_date", Transaction.user_id, Transaction.transaction_date)
Index("ix_transactions_user_type", Transaction.user_id, Transaction.transaction_type)
Index("ix_emi_payments_user_due", EmiPayment.user_id, EmiPayment.due_date)
Index("ix_budgets_user_month", Budget.user_id, Budget.month)
