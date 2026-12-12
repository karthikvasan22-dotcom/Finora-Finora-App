CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    username VARCHAR(80) NOT NULL UNIQUE,
    email VARCHAR(255) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    currency CHAR(3) NOT NULL DEFAULT 'USD',
    theme VARCHAR(10) NOT NULL DEFAULT 'system'
        CHECK (theme IN ('system', 'light', 'dark')),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE categories (
    id INTEGER PRIMARY KEY,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    name VARCHAR(80) NOT NULL,
    transaction_type VARCHAR(10) NOT NULL DEFAULT 'both'
        CHECK (transaction_type IN ('income', 'expense', 'both')),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE recurring_payments (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    payment_type VARCHAR(20) NOT NULL
        CHECK (payment_type IN ('salary', 'rent', 'subscription', 'bill')),
    transaction_type VARCHAR(10) NOT NULL DEFAULT 'expense'
        CHECK (transaction_type IN ('income', 'expense')),
    name VARCHAR(120) NOT NULL,
    amount NUMERIC(12, 2) NOT NULL CHECK (amount > 0),
    payment_day INTEGER NOT NULL CHECK (payment_day BETWEEN 1 AND 28),
    starts_on DATE NOT NULL,
    ends_on DATE,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE transactions (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    source_recurring_id INTEGER REFERENCES recurring_payments(id) ON DELETE SET NULL,
    recurring_month DATE,
    transaction_type VARCHAR(10) NOT NULL
        CHECK (transaction_type IN ('income', 'expense')),
    description VARCHAR(160) NOT NULL,
    amount NUMERIC(12, 2) NOT NULL CHECK (amount > 0),
    transaction_date DATE NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_transactions_recurring_month
        UNIQUE (source_recurring_id, recurring_month)
);

CREATE TABLE loans (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    lender VARCHAR(120) NOT NULL,
    name VARCHAR(120) NOT NULL,
    principal NUMERIC(12, 2) NOT NULL CHECK (principal > 0),
    annual_interest_rate NUMERIC(7, 4) NOT NULL
        CHECK (annual_interest_rate >= 0),
    term_months INTEGER NOT NULL CHECK (term_months > 0),
    emi_amount NUMERIC(12, 2) NOT NULL CHECK (emi_amount > 0),
    start_date DATE NOT NULL,
    due_day INTEGER NOT NULL CHECK (due_day BETWEEN 1 AND 28),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE emi_payments (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    loan_id INTEGER NOT NULL REFERENCES loans(id) ON DELETE CASCADE,
    due_month DATE NOT NULL,
    due_date DATE NOT NULL,
    amount NUMERIC(12, 2) NOT NULL CHECK (amount > 0),
    status VARCHAR(10) NOT NULL DEFAULT 'due'
        CHECK (status IN ('due', 'paid')),
    paid_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_emi_loan_due_month UNIQUE (loan_id, due_month)
);

CREATE TABLE budgets (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    month DATE NOT NULL,
    amount NUMERIC(12, 2) NOT NULL CHECK (amount > 0),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE savings_goals (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name VARCHAR(120) NOT NULL,
    target_amount NUMERIC(12, 2) NOT NULL CHECK (target_amount > 0),
    current_amount NUMERIC(12, 2) NOT NULL DEFAULT 0
        CHECK (current_amount >= 0),
    target_date DATE,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX ix_transactions_user_date
    ON transactions(user_id, transaction_date);
CREATE INDEX ix_transactions_user_type
    ON transactions(user_id, transaction_type);
CREATE INDEX ix_emi_payments_user_due
    ON emi_payments(user_id, due_date);
CREATE INDEX ix_budgets_user_month
    ON budgets(user_id, month);
CREATE INDEX ix_recurring_payments_user_active
    ON recurring_payments(user_id, active);
CREATE INDEX ix_loans_user
    ON loans(user_id);
CREATE INDEX ix_savings_goals_user
    ON savings_goals(user_id);

-- Monthly income and expense totals for one user.
SELECT transaction_type, SUM(amount) AS total
FROM transactions
WHERE user_id = :user_id
  AND transaction_date >= :month_start
  AND transaction_date < :next_month_start
GROUP BY transaction_type;

-- Expense totals by category for one user and month.
SELECT c.name, SUM(t.amount) AS total
FROM transactions AS t
LEFT JOIN categories AS c ON c.id = t.category_id
WHERE t.user_id = :user_id
  AND t.transaction_type = 'expense'
  AND t.transaction_date >= :month_start
  AND t.transaction_date < :next_month_start
GROUP BY c.id, c.name
ORDER BY total DESC;

-- Unpaid EMIs due during a selected month.
SELECT l.name AS loan, e.due_date, e.amount
FROM emi_payments AS e
JOIN loans AS l ON l.id = e.loan_id
WHERE e.user_id = :user_id
  AND e.status = 'due'
  AND e.due_date >= :month_start
  AND e.due_date < :next_month_start
ORDER BY e.due_date;
