import csv
import io
import re
import zipfile
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from flask import Blueprint, Response, current_app, jsonify, request
from flask_login import current_user, login_required, logout_user
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError

from app.api.utils import (
    category_for_user,
    json_body,
    parse_amount,
    parse_date,
    parse_month,
    serialize_emi,
    serialize_transaction,
)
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
from app.services.calculations import (
    amortization_schedule,
    available_balance,
    calculate_emi,
    health_indicators,
    money,
    month_over_month_change,
    savings,
    savings_rate,
    yearly_savings,
)

api_bp = Blueprint("api", __name__, url_prefix="/api")
_NAME_LIMIT = 120


def _error(message, status=400):
    return jsonify(error=message), status


def _record_or_404(model, record_id):
    record = model.query.filter_by(id=record_id, user_id=current_user.id).first()
    if record is None:
        from flask import abort

        abort(404)
    return record


def _month_end_exclusive(month):
    if month.month == 12:
        return date(month.year + 1, 1, 1)
    return date(month.year, month.month + 1, 1)


def _month_after(month):
    return _month_end_exclusive(month)


def _add_months(month, offset):
    month_number = month.year * 12 + month.month - 1 + offset
    return date(month_number // 12, month_number % 12 + 1, 1)


def _serialize_category(category):
    return {
        "id": category.id,
        "name": category.name,
        "type": category.transaction_type,
        "is_default": category.user_id is None,
    }


def _serialize_loan(loan):
    completion_month = _add_months(loan.start_date.replace(day=1), loan.term_months)
    schedule = amortization_schedule(
        loan.principal, loan.annual_interest_rate, loan.term_months
    )
    payments = EmiPayment.query.filter_by(
        user_id=loan.user_id, loan_id=loan.id, status="paid"
    ).all()
    paid_principal = Decimal("0.00")
    for payment in payments:
        installment = (
            (payment.due_month.year - loan.start_date.year) * 12
            + payment.due_month.month
            - loan.start_date.month
            - 1
        )
        if 0 <= installment < len(schedule):
            paid_principal += schedule[installment]["principal"]
    return {
        "id": loan.id,
        "name": loan.name,
        "lender": loan.lender,
        "principal": str(loan.principal),
        "annual_interest_rate": str(loan.annual_interest_rate),
        "term_months": loan.term_months,
        "emi_amount": str(loan.emi_amount),
        "start_date": loan.start_date.isoformat(),
        "due_day": loan.due_day,
        "completion_date": date(
            completion_month.year, completion_month.month, loan.due_day
        ).isoformat(),
        "outstanding_principal": str(max(Decimal("0.00"), loan.principal - paid_principal)),
        "paid_installments": len(payments),
        "paid_percent": str(
            (Decimal(len(payments)) / Decimal(loan.term_months) * 100).quantize(
                Decimal("0.01")
            )
        ),
        "paid_total": str(sum((payment.amount for payment in payments), Decimal("0.00"))),
    }


def _generate_emi_rows(loan):
    schedule = amortization_schedule(
        loan.principal, loan.annual_interest_rate, loan.term_months
    )
    due_month = _month_after(loan.start_date.replace(day=1))
    for entry in schedule:
        due_date = date(due_month.year, due_month.month, loan.due_day)
        db.session.add(
            EmiPayment(
                user_id=loan.user_id,
                loan_id=loan.id,
                due_month=due_month,
                due_date=due_date,
                amount=entry["payment"],
                status="due",
            )
        )
        due_month = _month_after(due_month)


def _serialize_goal(goal):
    return {
        "id": goal.id,
        "name": goal.name,
        "target_amount": str(goal.target_amount),
        "current_amount": str(goal.current_amount),
        "target_date": goal.target_date.isoformat() if goal.target_date else None,
        "progress_percent": str(
            (goal.current_amount / goal.target_amount * 100).quantize(
                Decimal("0.01")
            )
        ),
        "remaining_amount": str(
            max(Decimal("0.00"), goal.target_amount - goal.current_amount)
        ),
    }


def _month_transactions(user_id, month):
    return Transaction.query.filter(
        Transaction.user_id == user_id,
        Transaction.transaction_date >= month,
        Transaction.transaction_date < _month_end_exclusive(month),
    ).all()


@api_bp.get("/categories")
@login_required
def categories():
    records = Category.query.filter(
        or_(Category.user_id.is_(None), Category.user_id == current_user.id)
    ).order_by(Category.name).all()
    return jsonify(categories=[_serialize_category(category) for category in records])


@api_bp.post("/categories")
@login_required
def create_category():
    try:
        data = json_body()
        name = str(data.get("name", "")).strip()
        category_type = data.get("type", "both")
        if not name or len(name) > 80:
            raise ValueError("Category name must be between 1 and 80 characters.")
        if category_type not in ("income", "expense", "both"):
            raise ValueError("Choose income, expense, or both for the category type.")
        category = Category(
            user_id=current_user.id, name=name, transaction_type=category_type
        )
        db.session.add(category)
        db.session.commit()
        return jsonify(category=_serialize_category(category)), 201
    except ValueError as error:
        return _error(str(error))


@api_bp.get("/transactions")
@login_required
def transactions():
    query = Transaction.query.filter_by(user_id=current_user.id)
    kind = request.args.get("type")
    if kind:
        if kind not in ("income", "expense"):
            return _error("Type must be income or expense.")
        query = query.filter_by(transaction_type=kind)
    search = request.args.get("search", "").strip()
    if search:
        query = query.filter(Transaction.description.ilike(f"%{search[:100]}%"))
    category_id = request.args.get("category_id")
    if category_id:
        try:
            query = query.filter(Transaction.category_id == int(category_id))
        except ValueError:
            return _error("Choose a valid category.")
    start = request.args.get("start")
    end = request.args.get("end")
    try:
        if start:
            query = query.filter(
                Transaction.transaction_date >= parse_date(start, "start date")
            )
        if end:
            query = query.filter(
                Transaction.transaction_date <= parse_date(end, "end date")
            )
    except ValueError as error:
        return _error(str(error))
    order = request.args.get("sort", "newest")
    if order not in ("newest", "oldest", "amount"):
        return _error("Sort must be newest, oldest, or amount.")
    if order == "oldest":
        query = query.order_by(Transaction.transaction_date.asc(), Transaction.id.asc())
    elif order == "amount":
        query = query.order_by(Transaction.amount.desc(), Transaction.id.desc())
    else:
        query = query.order_by(Transaction.transaction_date.desc(), Transaction.id.desc())
    return jsonify(
        transactions=[serialize_transaction(item) for item in query.limit(500).all()]
    )


@api_bp.get("/transactions/summary")
@login_required
def transaction_summary():
    period = request.args.get("period", "monthly")
    if period not in ("daily", "weekly", "monthly"):
        return _error("Period must be daily, weekly, or monthly.")
    try:
        anchor = parse_date(
            request.args.get("date", date.today().isoformat()), "date"
        )
    except ValueError as error:
        return _error(str(error))
    if period == "daily":
        start = anchor
        end = start + timedelta(days=1)
    elif period == "weekly":
        start = anchor - timedelta(days=anchor.weekday())
        end = start + timedelta(days=7)
    else:
        start = anchor.replace(day=1)
        end = _month_end_exclusive(start)
    records = Transaction.query.filter(
        Transaction.user_id == current_user.id,
        Transaction.transaction_date >= start,
        Transaction.transaction_date < end,
    ).all()
    income = sum(
        (item.amount for item in records if item.transaction_type == "income"),
        Decimal("0.00"),
    )
    expenses = sum(
        (item.amount for item in records if item.transaction_type == "expense"),
        Decimal("0.00"),
    )
    return jsonify(
        period=period,
        start=start.isoformat(),
        end=(end - timedelta(days=1)).isoformat(),
        income=str(income),
        expenses=str(expenses),
        net=str(income - expenses),
        count=len(records),
    )


@api_bp.post("/transactions")
@login_required
def create_transaction():
    try:
        data = json_body()
        kind = data.get("type")
        if kind not in ("income", "expense"):
            raise ValueError("Type must be income or expense.")
        amount = parse_amount(data.get("amount"))
        transaction_date = parse_date(data.get("date"), "date")
        description = str(data.get("description", "")).strip()
        if not description or len(description) > 160:
            raise ValueError("Description must be between 1 and 160 characters.")
        category = category_for_user(data.get("category_id"), current_user.id, kind)
        transaction = Transaction(
            user_id=current_user.id,
            category=category,
            transaction_type=kind,
            description=description,
            amount=amount,
            transaction_date=transaction_date,
        )
        db.session.add(transaction)
        db.session.commit()
        return jsonify(transaction=serialize_transaction(transaction)), 201
    except ValueError as error:
        return _error(str(error))


@api_bp.patch("/transactions/<int:transaction_id>")
@login_required
def update_transaction(transaction_id):
    transaction = _record_or_404(Transaction, transaction_id)
    try:
        data = json_body()
        kind = data.get("type", transaction.transaction_type)
        if kind not in ("income", "expense"):
            raise ValueError("Type must be income or expense.")
        if "amount" in data:
            transaction.amount = parse_amount(data["amount"])
        if "date" in data:
            transaction.transaction_date = parse_date(data["date"], "date")
        if "description" in data:
            description = str(data["description"]).strip()
            if not description or len(description) > 160:
                raise ValueError("Description must be between 1 and 160 characters.")
            transaction.description = description
        if "category_id" in data or kind != transaction.transaction_type:
            category_id = data.get("category_id", transaction.category_id)
            transaction.category = category_for_user(category_id, current_user.id, kind)
        transaction.transaction_type = kind
        db.session.commit()
        return jsonify(transaction=serialize_transaction(transaction))
    except ValueError as error:
        db.session.rollback()
        return _error(str(error))


@api_bp.delete("/transactions/<int:transaction_id>")
@login_required
def delete_transaction(transaction_id):
    transaction = _record_or_404(Transaction, transaction_id)
    db.session.delete(transaction)
    db.session.commit()
    return jsonify(message="Transaction deleted.")


@api_bp.get("/recurring")
@login_required
def recurring_list():
    records = RecurringPayment.query.filter_by(user_id=current_user.id).order_by(
        RecurringPayment.name
    ).all()
    return jsonify(
        recurring=[
            {
                "id": item.id,
                "name": item.name,
                "type": item.transaction_type,
                "payment_type": item.payment_type,
                "amount": str(item.amount),
                "category_id": item.category_id,
                "payment_day": item.payment_day,
                "starts_on": item.starts_on.isoformat(),
                "ends_on": item.ends_on.isoformat() if item.ends_on else None,
                "active": item.active,
            }
            for item in records
        ]
    )


@api_bp.post("/recurring")
@login_required
def create_recurring():
    try:
        data = json_body()
        name = str(data.get("name", "")).strip()
        kind = data.get("type", "expense")
        payment_type = data.get("payment_type")
        if not name or len(name) > _NAME_LIMIT:
            raise ValueError("Name must be between 1 and 120 characters.")
        if kind not in ("income", "expense"):
            raise ValueError("Type must be income or expense.")
        if payment_type not in ("salary", "rent", "subscription", "bill"):
            raise ValueError("Choose salary, rent, subscription, or bill.")
        amount = parse_amount(data.get("amount"))
        day = int(data.get("payment_day", 1))
        if not 1 <= day <= 28:
            raise ValueError("Payment day must be between 1 and 28.")
        starts_on = parse_date(data.get("starts_on"), "start date")
        ends_on = parse_date(data.get("ends_on"), "end date", optional=True)
        if ends_on and ends_on < starts_on:
            raise ValueError("End date must be on or after the start date.")
        category = category_for_user(data.get("category_id"), current_user.id, kind)
        item = RecurringPayment(
            user_id=current_user.id,
            category=category,
            name=name,
            payment_type=payment_type,
            transaction_type=kind,
            amount=amount,
            payment_day=day,
            starts_on=starts_on,
            ends_on=ends_on,
            active=True,
        )
        db.session.add(item)
        db.session.commit()
        return jsonify(id=item.id, message="Recurring payment added."), 201
    except (ValueError, TypeError) as error:
        return _error(str(error))


@api_bp.patch("/recurring/<int:recurring_id>")
@login_required
def update_recurring(recurring_id):
    item = _record_or_404(RecurringPayment, recurring_id)
    try:
        data = json_body()
        if "name" in data:
            name = str(data["name"]).strip()
            if not name or len(name) > _NAME_LIMIT:
                raise ValueError("Name must be between 1 and 120 characters.")
            item.name = name
        if "amount" in data:
            item.amount = parse_amount(data["amount"])
        if "payment_day" in data:
            day = int(data["payment_day"])
            if not 1 <= day <= 28:
                raise ValueError("Payment day must be between 1 and 28.")
            item.payment_day = day
        if "starts_on" in data:
            item.starts_on = parse_date(data["starts_on"], "start date")
        if "ends_on" in data:
            item.ends_on = parse_date(data["ends_on"], "end date", optional=True)
        if item.ends_on and item.ends_on < item.starts_on:
            raise ValueError("End date must be on or after the start date.")
        if "type" in data:
            if data["type"] not in ("income", "expense"):
                raise ValueError("Type must be income or expense.")
            item.transaction_type = data["type"]
        if "payment_type" in data:
            if data["payment_type"] not in ("salary", "rent", "subscription", "bill"):
                raise ValueError("Choose salary, rent, subscription, or bill.")
            item.payment_type = data["payment_type"]
        if "category_id" in data:
            item.category = category_for_user(
                data["category_id"], current_user.id, item.transaction_type
            )
        if "active" in data:
            if not isinstance(data["active"], bool):
                raise ValueError("Active must be true or false.")
            item.active = data["active"]
        db.session.commit()
        return jsonify(id=item.id, message="Recurring payment updated.")
    except (ValueError, TypeError) as error:
        db.session.rollback()
        return _error(str(error))


@api_bp.delete("/recurring/<int:recurring_id>")
@login_required
def delete_recurring(recurring_id):
    db.session.delete(_record_or_404(RecurringPayment, recurring_id))
    db.session.commit()
    return jsonify(message="Recurring payment deleted.")


@api_bp.post("/recurring/generate")
@login_required
def generate_recurring():
    try:
        month = parse_month(request.args.get("month"))
        items = RecurringPayment.query.filter_by(
            user_id=current_user.id, active=True
        ).all()
        generated = 0
        for item in items:
            scheduled_date = date(month.year, month.month, item.payment_day)
            if (
                item.starts_on > scheduled_date
                or (item.ends_on is not None and item.ends_on < scheduled_date)
            ):
                continue
            existing = Transaction.query.filter_by(
                user_id=current_user.id,
                source_recurring_id=item.id,
                recurring_month=month,
            ).first()
            if existing:
                continue
            transaction = Transaction(
                user_id=current_user.id,
                category_id=item.category_id,
                source_recurring_id=item.id,
                recurring_month=month,
                transaction_type=item.transaction_type,
                description=item.name,
                amount=item.amount,
                transaction_date=scheduled_date,
            )
            db.session.add(transaction)
            generated += 1
        db.session.commit()
        return jsonify(month=month.isoformat()[:7], generated=generated)
    except ValueError as error:
        db.session.rollback()
        return _error(str(error))
    except IntegrityError:
        db.session.rollback()
        return _error("Recurring items were already generated for this month.", 409)


@api_bp.get("/loans")
@login_required
def loans():
    records = Loan.query.filter_by(user_id=current_user.id).order_by(Loan.id).all()
    serialized = [_serialize_loan(loan) for loan in records]
    return jsonify(
        loans=serialized,
        summary={
            "principal": str(
                sum((loan.principal for loan in records), Decimal("0.00"))
            ),
            "outstanding_principal": str(
                sum(
                    (
                        Decimal(loan["outstanding_principal"])
                        for loan in serialized
                    ),
                    Decimal("0.00"),
                )
            ),
            "monthly_emi": str(
                sum(
                    (
                        loan.emi_amount
                        for loan, details in zip(records, serialized)
                        if Decimal(details["outstanding_principal"]) > 0
                    ),
                    Decimal("0.00"),
                )
            ),
        },
    )


@api_bp.post("/loans")
@login_required
def create_loan():
    try:
        data = json_body()
        name = str(data.get("name", "")).strip()
        lender = str(data.get("lender", "")).strip()
        if not name or len(name) > _NAME_LIMIT:
            raise ValueError("Loan name must be between 1 and 120 characters.")
        if not lender or len(lender) > _NAME_LIMIT:
            raise ValueError("Lender must be between 1 and 120 characters.")
        principal = parse_amount(data.get("principal"), "principal")
        rate_text = str(data.get("annual_interest_rate", "0"))
        if not re.fullmatch(r"\d{1,3}(?:\.\d{1,4})?", rate_text):
            raise ValueError("Annual interest rate must have at most 4 decimals.")
        rate = Decimal(rate_text)
        if rate < 0 or rate > Decimal("999.9999"):
            raise ValueError("Annual interest rate must be between 0 and 999.9999%.")
        term = int(data.get("term_months", 0))
        if not 1 <= term <= 600:
            raise ValueError("Loan term must be between 1 and 600 months.")
        start_date = parse_date(data.get("start_date"), "start date")
        due_day = int(data.get("due_day", 1))
        if not 1 <= due_day <= 28:
            raise ValueError("EMI due day must be between 1 and 28.")
        emi = calculate_emi(principal, rate, term)
        loan = Loan(
            user_id=current_user.id,
            name=name,
            lender=lender,
            principal=principal,
            annual_interest_rate=rate,
            term_months=term,
            emi_amount=emi,
            start_date=start_date,
            due_day=due_day,
        )
        db.session.add(loan)
        db.session.flush()
        _generate_emi_rows(loan)
        db.session.commit()
        return jsonify(loan=_serialize_loan(loan)), 201
    except (ValueError, TypeError, ArithmeticError) as error:
        db.session.rollback()
        return _error(str(error))


@api_bp.get("/loans/<int:loan_id>/emis")
@login_required
def loan_emis(loan_id):
    loan = _record_or_404(Loan, loan_id)
    records = EmiPayment.query.filter_by(
        user_id=current_user.id, loan_id=loan.id
    ).order_by(EmiPayment.due_date).all()
    return jsonify(emis=[serialize_emi(payment) for payment in records])


@api_bp.get("/emis")
@login_required
def emis_for_month():
    try:
        month = parse_month(
            request.args.get("month", date.today().strftime("%Y-%m"))
        )
    except ValueError as error:
        return _error(str(error))
    records = EmiPayment.query.filter(
        EmiPayment.user_id == current_user.id,
        EmiPayment.due_date >= month,
        EmiPayment.due_date < _month_end_exclusive(month),
    ).order_by(EmiPayment.due_date).all()
    return jsonify(
        emis=[
            {**serialize_emi(payment), "loan_name": payment.loan.name}
            for payment in records
        ]
    )


@api_bp.post("/loans/<int:loan_id>/emis/<month>/pay")
@login_required
def pay_emi(loan_id, month):
    loan = _record_or_404(Loan, loan_id)
    try:
        due_month = parse_month(month)
    except ValueError as error:
        return _error(str(error))
    payment = EmiPayment.query.filter_by(
        user_id=current_user.id, loan_id=loan.id, due_month=due_month
    ).first()
    if payment is None:
        return _error("No EMI is scheduled for that month.", 404)
    if payment.status == "paid":
        return _error("This EMI has already been marked paid.", 409)
    paid_at = datetime.now(timezone.utc)
    changed = EmiPayment.query.filter_by(
        id=payment.id, user_id=current_user.id, status="due"
    ).update(
        {EmiPayment.status: "paid", EmiPayment.paid_at: paid_at},
        synchronize_session=False,
    )
    if changed != 1:
        db.session.rollback()
        return _error("This EMI has already been marked paid.", 409)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return _error("This EMI has already been marked paid.", 409)
    return jsonify(emi=serialize_emi(payment))


@api_bp.get("/budgets")
@login_required
def budgets():
    try:
        month = parse_month(request.args.get("month", date.today().strftime("%Y-%m")))
    except ValueError as error:
        return _error(str(error))
    records = Budget.query.filter_by(user_id=current_user.id, month=month).all()
    expenses = _month_transactions(current_user.id, month)
    output = []
    for budget in records:
        spent = sum(
            (
                item.amount
                for item in expenses
                if item.transaction_type == "expense"
                and (
                    budget.category_id is None
                    or item.category_id == budget.category_id
                )
            ),
            Decimal("0.00"),
        )
        output.append(
            {
                "id": budget.id,
                "category_id": budget.category_id,
                "category": budget.category.name if budget.category else "Total budget",
                "month": budget.month.isoformat()[:7],
                "amount": str(budget.amount),
                "spent": str(spent),
                "used_percent": str(
                    (spent / budget.amount * 100).quantize(Decimal("0.01"))
                ),
                "over_amount": str(
                    max(Decimal("0.00"), spent - budget.amount)
                ),
            }
        )
    return jsonify(budgets=output)


@api_bp.post("/budgets")
@login_required
def create_budget():
    try:
        data = json_body()
        month = parse_month(data.get("month"))
        amount = parse_amount(data.get("amount"))
        category = category_for_user(data.get("category_id"), current_user.id)
        existing = Budget.query.filter_by(
            user_id=current_user.id,
            month=month,
            category_id=category.id if category else None,
        ).first()
        if existing:
            existing.amount = amount
            db.session.commit()
            return jsonify(id=existing.id, message="Budget updated.")
        budget = Budget(
            user_id=current_user.id,
            category=category,
            month=month,
            amount=amount,
        )
        db.session.add(budget)
        db.session.commit()
        return jsonify(id=budget.id, message="Budget saved."), 201
    except ValueError as error:
        db.session.rollback()
        return _error(str(error))


@api_bp.get("/savings-goals")
@login_required
def savings_goals():
    records = SavingsGoal.query.filter_by(user_id=current_user.id).order_by(
        SavingsGoal.created_at.desc()
    ).all()
    return jsonify(goals=[_serialize_goal(goal) for goal in records])


@api_bp.post("/savings-goals")
@login_required
def create_savings_goal():
    try:
        data = json_body()
        name = str(data.get("name", "")).strip()
        if not name or len(name) > _NAME_LIMIT:
            raise ValueError("Goal name must be between 1 and 120 characters.")
        target = parse_amount(data.get("target_amount"), "target amount")
        current = parse_amount(
            data.get("current_amount", "0"), "current amount", allow_zero=True
        )
        target_date = parse_date(
            data.get("target_date"), "target date", optional=True
        )
        goal = SavingsGoal(
            user_id=current_user.id,
            name=name,
            target_amount=target,
            current_amount=current,
            target_date=target_date,
        )
        db.session.add(goal)
        db.session.commit()
        return jsonify(goal=_serialize_goal(goal)), 201
    except ValueError as error:
        return _error(str(error))


@api_bp.patch("/savings-goals/<int:goal_id>")
@login_required
def update_savings_goal(goal_id):
    goal = _record_or_404(SavingsGoal, goal_id)
    try:
        data = json_body()
        if "name" in data:
            name = str(data["name"]).strip()
            if not name or len(name) > _NAME_LIMIT:
                raise ValueError("Goal name must be between 1 and 120 characters.")
            goal.name = name
        if "target_amount" in data:
            goal.target_amount = parse_amount(data["target_amount"], "target amount")
        if "current_amount" in data:
            goal.current_amount = parse_amount(
                data["current_amount"], "current amount", allow_zero=True
            )
        if "target_date" in data:
            goal.target_date = parse_date(
                data["target_date"], "target date", optional=True
            )
        db.session.commit()
        return jsonify(goal=_serialize_goal(goal))
    except ValueError as error:
        db.session.rollback()
        return _error(str(error))


@api_bp.delete("/savings-goals/<int:goal_id>")
@login_required
def delete_savings_goal(goal_id):
    db.session.delete(_record_or_404(SavingsGoal, goal_id))
    db.session.commit()
    return jsonify(message="Savings goal deleted.")


@api_bp.get("/dashboard")
@login_required
def dashboard():
    try:
        month = parse_month(request.args.get("month", date.today().strftime("%Y-%m")))
    except ValueError as error:
        return _error(str(error))
    end = _month_end_exclusive(month)
    items = _month_transactions(current_user.id, month)
    income = sum(
        (item.amount for item in items if item.transaction_type == "income"),
        Decimal("0.00"),
    )
    expenses = sum(
        (item.amount for item in items if item.transaction_type == "expense"),
        Decimal("0.00"),
    )
    emi_rows = EmiPayment.query.filter(
        EmiPayment.user_id == current_user.id,
        EmiPayment.due_date >= month,
        EmiPayment.due_date < end,
    ).all()
    emi_obligation = sum((item.amount for item in emi_rows), Decimal("0.00"))
    emis_paid = sum(
        (item.amount for item in emi_rows if item.status == "paid"),
        Decimal("0.00"),
    )
    budgets = Budget.query.filter_by(user_id=current_user.id, month=month).all()
    total_budget = sum(
        (item.amount for item in budgets if item.category_id is None),
        Decimal("0.00"),
    )
    if total_budget == 0:
        total_budget = sum((item.amount for item in budgets), Decimal("0.00"))

    previous_month = date(month.year - 1, 12, 1) if month.month == 1 else date(
        month.year, month.month - 1, 1
    )
    previous_items = _month_transactions(current_user.id, previous_month)
    previous_income = sum(
        (item.amount for item in previous_items if item.transaction_type == "income"),
        Decimal("0.00"),
    )
    previous_expenses = sum(
        (item.amount for item in previous_items if item.transaction_type == "expense"),
        Decimal("0.00"),
    )
    previous_emi_rows = EmiPayment.query.filter(
        EmiPayment.user_id == current_user.id,
        EmiPayment.due_date >= previous_month,
        EmiPayment.due_date < month,
    ).all()
    previous_emi = sum(
        (item.amount for item in previous_emi_rows), Decimal("0.00")
    )
    previous_savings = savings(previous_income, previous_expenses, previous_emi)
    month_savings = savings(income, expenses, emi_obligation)
    today = date.today()
    cutoff = min(today, end - timedelta(days=1)) if month <= today.replace(day=1) else month - timedelta(days=1)
    to_date_transactions = Transaction.query.filter(
        Transaction.user_id == current_user.id,
        Transaction.transaction_date >= month,
        Transaction.transaction_date <= cutoff,
    ).all()
    received_to_date = sum(
        (item.amount for item in to_date_transactions if item.transaction_type == "income"),
        Decimal("0.00"),
    )
    spent_to_date = sum(
        (item.amount for item in to_date_transactions if item.transaction_type == "expense"),
        Decimal("0.00"),
    )
    health = health_indicators(income, expenses, emi_obligation, total_budget)
    expense_categories = {}
    daily_spending = {day: Decimal("0.00") for day in range(1, (end - month).days + 1)}
    for item in items:
        if item.transaction_type != "expense":
            continue
        category_name = item.category.name if item.category else "Uncategorized"
        expense_categories[category_name] = (
            expense_categories.get(category_name, Decimal("0.00")) + item.amount
        )
        daily_spending[item.transaction_date.day] += item.amount
    emi_by_loan = {}
    for item in emi_rows:
        loan_name = item.loan.name
        emi_by_loan[loan_name] = (
            emi_by_loan.get(loan_name, Decimal("0.00")) + item.amount
        )
    return jsonify(
        month=month.isoformat()[:7],
        totals={
            "income": str(income),
            "expenses": str(expenses),
            "emi_obligation": str(emi_obligation),
            "savings": str(month_savings),
            "savings_rate": (
                str(savings_rate(month_savings, income))
                if income != Decimal("0.00")
                else None
            ),
            "yearly_savings_assumption": "This month's savings multiplied by 12.",
            "yearly_savings": str(yearly_savings(month_savings)),
            "available_balance": str(
                available_balance(received_to_date, spent_to_date, emis_paid)
            ),
            "income_change_percent": (
                str(month_over_month_change(income, previous_income))
                if previous_income != 0
                else None
            ),
            "expense_change_percent": (
                str(month_over_month_change(expenses, previous_expenses))
                if previous_expenses != 0
                else None
            ),
            "expense_change_amount": (
                str(money(expenses - previous_expenses))
                if previous_expenses != 0
                else None
            ),
            "savings_change_percent": (
                str(month_over_month_change(month_savings, previous_savings))
                if previous_savings != 0
                else None
            ),
            "emi_change_percent": (
                str(month_over_month_change(emi_obligation, previous_emi))
                if previous_emi != 0
                else None
            ),
        },
        health=health,
        charts={
            "income_expenses": {
                "labels": ["Last month", "This month"],
                "income": [str(previous_income), str(income)],
                "expenses": [str(previous_expenses), str(expenses)],
            },
            "expense_categories": {
                "labels": list(expense_categories),
                "values": [str(value) for value in expense_categories.values()],
            },
            "daily_spending": {
                "labels": list(daily_spending),
                "values": [str(value) for value in daily_spending.values()],
            },
            "emi_by_loan": {
                "labels": list(emi_by_loan),
                "values": [str(value) for value in emi_by_loan.values()],
            },
        },
    )


@api_bp.get("/settings")
@login_required
def settings():
    return jsonify(
        username=current_user.username,
        email=current_user.email,
        currency=current_user.currency,
        theme=current_user.theme,
    )


@api_bp.patch("/settings")
@login_required
def update_settings():
    try:
        data = json_body()
        if "username" in data:
            username = str(data["username"]).strip()
            if not 2 <= len(username) <= 80:
                raise ValueError("Username must be between 2 and 80 characters.")
            current_user.username = username
        if "email" in data:
            email = str(data["email"]).strip().lower()
            if "@" not in email or len(email) > 255:
                raise ValueError("Enter a valid email address.")
            current_user.email = email
        if "currency" in data:
            currency = str(data["currency"]).upper()
            if not re.fullmatch(r"[A-Z]{3}", currency):
                raise ValueError("Currency must be a three-letter code.")
            current_user.currency = currency
        if "theme" in data:
            if data["theme"] not in ("system", "light", "dark"):
                raise ValueError("Theme must be system, light, or dark.")
            current_user.theme = data["theme"]
        if "password" in data:
            from werkzeug.security import generate_password_hash

            password = data["password"]
            if not isinstance(password, str) or len(password) < 8:
                raise ValueError("Password must be at least 8 characters.")
            current_user.password_hash = generate_password_hash(password)
        db.session.commit()
        return settings()
    except ValueError as error:
        db.session.rollback()
        return _error(str(error))
    except IntegrityError:
        db.session.rollback()
        return _error("That username or email is already in use.", 409)


@api_bp.get("/export.csv")
@login_required
def export_csv():
    return Response(
        _transaction_csv(),
        mimetype="text/csv",
        headers={"Content-Disposition": 'attachment; filename="finora-transactions.csv"'},
    )


def _transaction_csv():
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Date", "Type", "Description", "Category", "Amount"])
    records = Transaction.query.filter_by(user_id=current_user.id).order_by(
        Transaction.transaction_date.asc(), Transaction.id.asc()
    )
    for item in records:
        writer.writerow(
            [
                item.transaction_date.isoformat(),
                item.transaction_type,
                item.description,
                item.category.name if item.category else "",
                str(item.amount),
            ]
        )
    return output.getvalue()


@api_bp.get("/export.zip")
@login_required
def export_zip():
    output = io.BytesIO()
    image_path = Path(current_app.static_folder) / "icons" / "json.png"
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("transactions.csv", _transaction_csv())
        archive.write(image_path, arcname="json.png")
    return Response(
        output.getvalue(),
        mimetype="application/zip",
        headers={"Content-Disposition": 'attachment; filename="finora-transactions.zip"'},
    )


@api_bp.delete("/account")
@login_required
def delete_account():
    user = db.session.get(User, current_user.id)
    logout_user()
    db.session.delete(user)
    db.session.commit()
    return jsonify(message="Your account and its data have been deleted.")
