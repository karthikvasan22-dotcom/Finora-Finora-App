# Finora
#### Video Demo:  <URL HERE>
#### Description:

I built Finora for people who are new to tracking money. It brings income, expenses, savings, recurring payments, loans, EMIs, budgets, and goals together, then explains monthly activity in plain English rather than asking users to interpret a pile of numbers. It describes recorded activity; it does not give personal financial advice.

The dashboard lets me choose a month and review income, expenses, savings, EMI obligations, available balance, and changes from the previous month. A plain-English health panel and charts show monthly totals, categories, daily spending, and scheduled EMIs. A zero income makes the savings rate unavailable; a zero previous-month value shows “New.” Deficits remain negative and visible. Yearly savings is identified as this month’s savings multiplied by twelve, not a forecast.

Transactions can be searched, filtered, sorted, edited, and deleted, with income and recurring tabs and daily, weekly, or monthly totals. Loans show payment schedules, remaining principal, and projected completion dates; an EMI can be marked paid only once. Budgets warn at 80% and when spending exceeds a limit. Savings goals show updateable progress. Settings cover profile, currency, password, theme, ZIP export with a CSV and placeholder image, and account deletion.

I organized the backend around Flask’s application factory. `app.py` is the development entry point; `config.py` reads `DATABASE_URL` and `SECRET_KEY`. `app/__init__.py` creates the app, initializes extensions, enables SQLite foreign keys, and registers blueprints. `app/extensions.py` holds SQLAlchemy, Flask-Login, and CSRF instances, while `app/web.py` serves the dashboard. `app/models.py` defines the eight data models and their relationships, constraints, and indexes.

`app/api/__init__.py` marks the API package. `auth.py` handles registration, sessions, CSRF tokens, password hashing, and failed-login throttling; `routes.py` provides authenticated JSON endpoints. `utils.py` validates amounts, dates, months, and category ownership, and formats responses. The calculation code is independent of Flask: `app/services/__init__.py` identifies the package, and `app/services/calculations.py` provides pure Decimal functions for savings, balances, monthly changes, EMI, amortization, annualized savings, and health indicators.

I use Python `Decimal` and database `NUMERIC(12,2)` because binary floating-point can introduce money rounding errors; input validation rejects more than two decimal places. One `transactions` table holds income and expenses, including recurring entries. Its unique `(source_recurring_id, recurring_month)` key makes monthly generation repeat-safe. EMI obligations and paid status exist only in `emi_payments`, preventing double-counted expenses. Foreign keys and user-scoped queries isolate accounts.

`schema.sql` documents every table, index, and constraint, plus example queries for monthly totals, category totals, and EMIs due. SQLite is the local default; setting `DATABASE_URL` switches the ORM app to PostgreSQL using the included psycopg driver and URL normalization. `requirements.txt` lists Flask, its extensions, psycopg, and pytest. `.gitignore` excludes virtual environments, caches, and local databases.

The dashboard health labels use named thresholds in `calculations.py`. Savings rate is Healthy at 20% or above, Needs Attention from 10% up to 20%, and High Spending below 10%. EMI burden is Healthy up to 30%, Needs Attention above 30% through 40%, and High Spending above 40%. Budget use is Healthy up to 80%, Needs Attention above 80% through 100%, and High Spending above 100%. Expense-to-income is Healthy up to 70%, Needs Attention above 70% through 90%, and High Spending above 90%. The overall label is the most severe of the four. If income or a budget is missing, the related comparison is unavailable and is labeled Needs Attention with an explanation.

I designed a calm, spacious interface for desktop and phone. Finora is also an installable Progressive Web App: `app/static/manifest.json` describes its standalone Android app presentation, while `app/static/manifest.webmanifest` remains available as a compatibility alias. `app/static/service-worker.js` caches the non-sensitive app shell for offline startup without caching API responses or financial data. The 192x192 and 512x512 PNG icons in `app/static/icons/` support Android installation and the iOS home screen. `app/web.py` serves the manifest and service worker at the root paths browsers expect. On iPhone or iPad, I can install it from Safari’s Share menu using “Add to Home Screen”; Android browsers offer “Install app” or “Add to Home Screen.” Installing requires a secure HTTPS deployment, except for local development on localhost.

`app/templates/dashboard.html` contains the accessible page shell, forms, navigation, and dialogs. `app/static/css/styles.css` defines the cards, light and dark tokens, responsive navigation, focus states, and reduced-motion behavior. `app/static/js/app.js` handles authentication, dashboard, charts, theme, service-worker registration, and the shared Add Expense sheet; `app/static/js/pages.js` drives the remaining screens. Chart.js and Lucide load from CDNs; there is no build step.

`seed.py` creates tables and repeatable demo data. `tests/test_calculations.py` covers financial formulas and edge cases; `tests/test_api.py` checks isolation, duplicate EMI protection, recurring generation, validation, and totals. `tests/test_seed.py` checks idempotent seeding, and `tests/conftest.py` provides the isolated test app and database. These tests check money and ownership rules as well as page behavior.

## How to run

From the `project` folder in PowerShell:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:SECRET_KEY = (py -3 -c "import secrets; print(secrets.token_hex(32))")
python seed.py
python app.py
```

Open `http://127.0.0.1:5000`. SQLite is used when `DATABASE_URL` is not set. The seeded demo login is `demo@finora.app` with password `FinoraDemo2026!`. Run the tests with `python -m pytest -q`.

## Render deployment

Render should use the `render.yaml` Blueprint in this project. Set `DATABASE_URL`
to a persistent PostgreSQL database in the Render dashboard. Do not use the
local SQLite file as Render's database because Render's filesystem is ephemeral.
The Blueprint keeps `DATABASE_URL` unset until you provide it, and it does not
copy or overwrite the existing local SQLite database.

The Blueprint generates `SECRET_KEY` and expects SMTP settings to be supplied
as environment variables when password recovery is needed. A complete list of
local environment variable names is available in `.env.example`.

The web service runs `gunicorn --bind 0.0.0.0:$PORT wsgi:app`. The direct
development entry point also listens on `0.0.0.0` and uses Render's `PORT`
environment variable when present.

To install on a phone, deploy the app over HTTPS and open its URL in the browser. On Android, choose “Install app” from the browser prompt or menu. On iPhone or iPad, open the URL in Safari, tap Share, then choose “Add to Home Screen.” The app shell can open offline after it has been visited, but account data and finance actions require a connection.

Password recovery sends a signed, single-use link that expires after 30 minutes. To enable it, configure an SMTP account and the public app URL before starting Flask. For local testing, use your mail provider's SMTP host and an app-specific password:

```powershell
$env:SECRET_KEY = (py -3 -c "import secrets; print(secrets.token_hex(32))")
$env:MAIL_SERVER = "smtp.example.com"
$env:MAIL_PORT = "587"
$env:MAIL_USERNAME = "your-smtp-username"
$env:MAIL_PASSWORD = "your-smtp-app-password"
$env:MAIL_DEFAULT_SENDER = "Finora <no-reply@example.com>"
$env:PUBLIC_BASE_URL = "http://127.0.0.1:5000"
```

Port 587 uses STARTTLS by default. For production, set `PUBLIC_BASE_URL` to the app's HTTPS origin and use the SMTP settings provided by your email service. Do not commit mail credentials or `SECRET_KEY`. If mail is not configured, the recovery form reports that explicitly instead of claiming an email was sent.
