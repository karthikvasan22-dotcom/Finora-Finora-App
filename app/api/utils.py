import re
from datetime import date
from decimal import Decimal, InvalidOperation

from flask import request

from app.models import Category

_AMOUNT_PATTERN = re.compile(r"^(?:0|[1-9]\d*)(?:\.\d{1,2})?$")


def json_body():
    if not request.is_json:
        raise ValueError("Send request data as JSON.")
    data = request.get_json()
    if not isinstance(data, dict):
        raise ValueError("Request data must be a JSON object.")
    return data


def parse_amount(value, field="amount", allow_zero=False):
    if isinstance(value, bool):
        raise ValueError(f"{field.capitalize()} must be a positive amount.")
    text = str(value).strip()
    if not _AMOUNT_PATTERN.fullmatch(text):
        raise ValueError(f"{field.capitalize()} must have no more than 2 decimals.")
    try:
        amount = Decimal(text)
    except InvalidOperation as error:
        raise ValueError(f"{field.capitalize()} must be a valid amount.") from error
    if amount < 0 or (amount == 0 and not allow_zero):
        raise ValueError(f"{field.capitalize()} must be greater than zero.")
    return amount.quantize(Decimal("0.01"))


def parse_date(value, field="date", optional=False):
    if optional and value in (None, ""):
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field.capitalize()} must use YYYY-MM-DD format.")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as error:
        raise ValueError(f"{field.capitalize()} must be a real date in YYYY-MM-DD format.") from error
    if parsed.isoformat() != value:
        raise ValueError(f"{field.capitalize()} must use YYYY-MM-DD format.")
    return parsed


def parse_month(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}", value):
        raise ValueError("Month must use YYYY-MM format.")
    try:
        return date.fromisoformat(f"{value}-01")
    except ValueError as error:
        raise ValueError("Month must be a real calendar month.") from error


def category_for_user(category_id, user_id, transaction_type=None):
    if category_id in (None, ""):
        return None
    try:
        category_id = int(category_id)
    except (TypeError, ValueError) as error:
        raise ValueError("Choose a valid category.") from error
    category = Category.query.filter(
        Category.id == category_id,
        (Category.user_id == user_id) | (Category.user_id.is_(None)),
    ).first()
    if category is None:
        raise ValueError("Choose one of your categories.")
    if (
        transaction_type
        and category.transaction_type not in ("both", transaction_type)
    ):
        raise ValueError("That category is not available for this transaction type.")
    return category


def serialize_transaction(transaction):
    return {
        "id": transaction.id,
        "category_id": transaction.category_id,
        "category": transaction.category.name if transaction.category else None,
        "type": transaction.transaction_type,
        "description": transaction.description,
        "amount": str(transaction.amount),
        "date": transaction.transaction_date.isoformat(),
        "recurring": transaction.source_recurring_id is not None,
    }


def serialize_emi(payment):
    return {
        "id": payment.id,
        "loan_id": payment.loan_id,
        "due_month": payment.due_month.isoformat()[:7],
        "due_date": payment.due_date.isoformat(),
        "amount": str(payment.amount),
        "status": payment.status,
        "paid_at": payment.paid_at.isoformat() if payment.paid_at else None,
    }
