let api;
let transactionTab = "expense";
let period = "monthly";
let handlersBound = false;

const byId = (id) => document.getElementById(id);

function localDate() {
  const date = new Date();
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

function currentMonth() {
  return localDate().slice(0, 7);
}

function setError(id, message) {
  const element = byId(id);
  element.textContent = message || "";
  element.hidden = !message;
}

function formatDate(value, options = { month: "short", day: "numeric", year: "numeric" }) {
  if (!value) return "No date set";
  return new Intl.DateTimeFormat(undefined, options).format(
    new Date(`${value}T12:00:00`),
  );
}

function makeElement(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function option(value, text) {
  const item = document.createElement("option");
  item.value = value;
  item.textContent = text;
  return item;
}

async function setCategoryOptions(select, type = null, includeAll = false) {
  const result = await api.requestJson("/api/categories");
  select.replaceChildren();
  select.append(
    option(
      "",
      includeAll ? "All categories" : type === "expense" ? "No category" : "No category",
    ),
  );
  result.categories
    .filter((category) => !type || category.type === "both" || category.type === type)
    .forEach((category) => {
      select.append(option(category.id, category.name));
    });
  return result.categories;
}

function updateTransactionTab(tab) {
  transactionTab = tab;
  document.querySelectorAll("[data-transaction-tab]").forEach((button) => {
    const active = button.dataset.transactionTab === tab;
    button.classList.toggle("active", active);
    button.setAttribute("aria-selected", String(active));
  });
  const recurring = tab === "recurring";
  byId("transaction-filters").hidden = recurring;
  byId("period-summary").hidden = recurring;
  byId("transaction-table-wrap").hidden = recurring;
  byId("recurring-list-card").hidden = !recurring;
  byId("transaction-list-title").textContent = recurring
    ? "Recurring items"
    : tab === "income"
      ? "Recent income"
      : "Recent expenses";
  byId("transaction-list-caption").textContent = recurring
    ? "Monthly entries are added once for each active month."
    : "Your transactions, newest first.";
  byId("new-transaction-button").querySelector("span")?.remove();
  const button = byId("new-transaction-button");
  button.replaceChildren();
  const icon = document.createElement("i");
  icon.dataset.lucide = "plus";
  button.append(icon, document.createTextNode(recurring ? "Add recurring item" : "Add transaction"));
  window.lucide?.createIcons();
  loadTransactions();
}

async function loadTransactions() {
  setError("transactions-error", "");
  const loading = byId("transactions-loading");
  loading.hidden = false;
  try {
    if (transactionTab === "recurring") {
      const month = currentMonth();
      await api.requestJson(`/api/recurring/generate?month=${month}`, {
        method: "POST",
      });
      const result = await api.requestJson("/api/recurring");
      renderRecurring(result.recurring);
      return;
    }

    const parameters = new URLSearchParams({
      type: transactionTab,
      sort: byId("transaction-sort").value,
    });
    const search = byId("transaction-search").value.trim();
    const categoryId = byId("transaction-category-filter").value;
    const month = byId("transaction-month-filter").value;
    if (search) parameters.set("search", search);
    if (categoryId) parameters.set("category_id", categoryId);
    if (month) {
      const [year, monthNumber] = month.split("-").map(Number);
      parameters.set("start", `${month}-01`);
      parameters.set(
        "end",
        `${month}-${String(new Date(year, monthNumber, 0).getDate()).padStart(2, "0")}`,
      );
    }
    const [result, summary] = await Promise.all([
      api.requestJson(`/api/transactions?${parameters.toString()}`),
      api.requestJson(
        `/api/transactions/summary?period=${period}&date=${byId("summary-date").value}`,
      ),
    ]);
    renderTransactions(result.transactions);
    renderTransactionSummary(summary);
  } catch (error) {
    setError("transactions-error", error.message);
  } finally {
    loading.hidden = true;
  }
}

function renderTransactionSummary(summary) {
  byId("period-income").textContent = api.formatCurrency(summary.income);
  byId("period-expenses").textContent = api.formatCurrency(summary.expenses);
  byId("period-net").textContent = api.formatCurrency(summary.net);
  const labels = {
    daily: "That day",
    weekly: "That week",
    monthly: "That month",
  };
  byId("summary-range-label").textContent = labels[summary.period];
}

function renderTransactions(transactions) {
  const body = byId("transaction-rows");
  body.replaceChildren();
  byId("transaction-count").textContent =
    `${transactions.length} ${transactions.length === 1 ? "item" : "items"}`;
  byId("transactions-empty").hidden = transactions.length > 0;
  byId("transaction-table-wrap").hidden = transactions.length === 0;
  byId("transactions-empty-title").textContent =
    transactionTab === "income" ? "No income recorded yet." : "Nothing recorded here yet.";
  byId("transactions-empty-copy").textContent =
    transactionTab === "income"
      ? "Add your first income entry to see money coming in."
      : "Add your first expense to start seeing patterns.";
  byId("empty-add-transaction").textContent =
    transactionTab === "income" ? "Add income" : "Add expense";

  transactions.forEach((transaction) => {
    const row = document.createElement("tr");
    const dateCell = makeElement("td", "", formatDate(transaction.date, {
      month: "short",
      day: "numeric",
    }));
    const descriptionCell = makeElement("td");
    const description = makeElement("div", "transaction-description");
    description.append(
      makeElement("strong", "", transaction.description),
      makeElement(
        "small",
        "",
        transaction.recurring ? "Recurring entry" : transaction.type === "income" ? "Income" : "Expense",
      ),
    );
    descriptionCell.append(description);
    const categoryCell = makeElement("td");
    categoryCell.append(
      makeElement("span", "category-label", transaction.category || "Uncategorized"),
    );
    const amountCell = makeElement(
      "td",
      `transaction-amount ${transaction.type}`,
      `${transaction.type === "income" ? "+" : "−"}${api.formatCurrency(transaction.amount)}`,
    );
    const actions = makeElement("td");
    const actionGroup = makeElement("div", "row-actions");
    const edit = makeElement("button", "icon-button");
    edit.type = "button";
    edit.setAttribute("aria-label", `Edit ${transaction.description}`);
    edit.title = "Edit transaction";
    edit.innerHTML = '<i data-lucide="pencil"></i>';
    edit.addEventListener("click", () => openTransactionDialog(transaction));
    const remove = makeElement("button", "icon-button");
    remove.type = "button";
    remove.setAttribute("aria-label", `Delete ${transaction.description}`);
    remove.title = "Delete transaction";
    remove.innerHTML = '<i data-lucide="trash-2"></i>';
    remove.addEventListener("click", async () => {
      if (!window.confirm(`Delete “${transaction.description}”?`)) return;
      try {
        await api.requestJson(`/api/transactions/${transaction.id}`, {
          method: "DELETE",
        });
        await loadTransactions();
        await api.refreshDashboard();
      } catch (error) {
        setError("transactions-error", error.message);
      }
    });
    actionGroup.append(edit, remove);
    actions.append(actionGroup);
    row.append(dateCell, descriptionCell, categoryCell, amountCell, actions);
    body.append(row);
  });
  window.lucide?.createIcons();
}

function renderRecurring(items) {
  const container = byId("recurring-rows");
  container.replaceChildren();
  const empty = byId("recurring-empty");
  empty.hidden = items.length > 0;
  byId("transaction-table-wrap").hidden = true;
  byId("recurring-list-card").hidden = items.length === 0;
  byId("transactions-empty").hidden = items.length > 0;
  byId("transactions-empty-title").textContent = "No recurring items yet.";
  byId("transactions-empty-copy").textContent =
    "Add salary, rent or a bill, then Finora can add its monthly entry for you.";
  byId("empty-add-transaction").textContent = "Add recurring item";
  byId("transaction-count").textContent =
    `${items.length} ${items.length === 1 ? "item" : "items"}`;

  items.forEach((item) => {
    const row = makeElement("div", "recurring-row");
    const details = makeElement("div");
    details.append(
      makeElement("strong", "", item.name),
      makeElement(
        "small",
        "",
        `${item.payment_type[0].toUpperCase()}${item.payment_type.slice(1)} · ${item.type} · day ${item.payment_day} · ${item.active ? "Active" : "Paused"}`,
      ),
    );
    const amount = makeElement(
      "b",
      item.type === "income" ? "income-text" : "",
      `${item.type === "income" ? "+" : "−"}${api.formatCurrency(item.amount)}`,
    );
    const actions = makeElement("div", "recurring-actions");
    const edit = makeElement("button", "icon-button");
    edit.type = "button";
    edit.setAttribute("aria-label", `Edit recurring item ${item.name}`);
    edit.title = "Edit recurring item";
    edit.innerHTML = '<i data-lucide="pencil"></i>';
    edit.addEventListener("click", () => openRecurringDialog(item));
    const toggle = makeElement("button", "button button-secondary button-small", item.active ? "Pause" : "Resume");
    toggle.type = "button";
    toggle.addEventListener("click", async () => {
      try {
        await api.requestJson(`/api/recurring/${item.id}`, {
          method: "PATCH",
          body: JSON.stringify({ active: !item.active }),
        });
        await loadTransactions();
      } catch (error) {
        setError("transactions-error", error.message);
      }
    });
    const remove = makeElement("button", "icon-button");
    remove.type = "button";
    remove.setAttribute("aria-label", `Delete ${item.name}`);
    remove.innerHTML = '<i data-lucide="trash-2"></i>';
    remove.addEventListener("click", async () => {
      if (!window.confirm(`Delete recurring item “${item.name}”?`)) return;
      try {
        await api.requestJson(`/api/recurring/${item.id}`, { method: "DELETE" });
        await loadTransactions();
      } catch (error) {
        setError("transactions-error", error.message);
      }
    });
    actions.append(edit, toggle, remove);
    row.append(details, amount, actions);
    container.append(row);
  });
  window.lucide?.createIcons();
}

async function openTransactionDialog(transaction = null, type = "expense") {
  const dialog = byId("transaction-dialog");
  const form = byId("transaction-form");
  form.reset();
  byId("transaction-id").value = transaction?.id || "";
  byId("transaction-type").value = transaction?.type || type;
  byId("transaction-amount").value = transaction?.amount || "";
  byId("transaction-description").value = transaction?.description || "";
  byId("transaction-date").value = transaction?.date || localDate();
  byId("transaction-dialog-title").textContent = transaction
    ? "Edit transaction"
    : "Add a transaction";
  setError("transaction-form-error", "");
  try {
    await setCategoryOptions(byId("transaction-category"), byId("transaction-type").value);
    byId("transaction-category").value = transaction?.category_id || "";
  } catch (error) {
    setError("transaction-form-error", error.message);
  }
  dialog.showModal();
  byId("transaction-amount").focus();
}

async function openRecurringDialog(item = null) {
  byId("recurring-form").reset();
  byId("recurring-id").value = item?.id || "";
  byId("recurring-name").value = item?.name || "";
  byId("recurring-type").value = item?.type || "income";
  byId("recurring-kind").value = item?.payment_type || "salary";
  byId("recurring-amount").value = item?.amount || "";
  byId("recurring-day").value = item?.payment_day || 1;
  byId("recurring-starts").value = item?.starts_on || localDate();
  byId("recurring-ends").value = item?.ends_on || "";
  byId("recurring-dialog-title").textContent = item
    ? "Edit recurring item"
    : "Add recurring item";
  byId("recurring-form").querySelector('button[type="submit"]').textContent = item
    ? "Save changes"
    : "Save recurring item";
  setError("recurring-form-error", "");
  try {
    const categories = await api.requestJson("/api/categories");
    const select = byId("recurring-category");
    select.replaceChildren(option("", "No category"));
    categories.categories.forEach((category) => {
      select.append(option(category.id, category.name));
    });
    select.value = item?.category_id || "";
  } catch (error) {
    setError("recurring-form-error", error.message);
  }
  byId("recurring-dialog").showModal();
}

async function loadLoans() {
  setError("loans-error", "");
  byId("loans-loading").hidden = false;
  byId("loans-empty").hidden = true;
  try {
    const result = await api.requestJson("/api/loans");
    byId("loans-total-principal").textContent = api.formatCurrency(result.summary.principal);
    byId("loans-outstanding").textContent = api.formatCurrency(
      result.summary.outstanding_principal,
    );
    byId("loans-monthly-emi").textContent = api.formatCurrency(
      result.summary.monthly_emi,
    );
    const container = byId("loan-list");
    container.replaceChildren();
    byId("loans-empty").hidden = result.loans.length > 0;
    for (const loan of result.loans) {
      const payments = await api.requestJson(`/api/loans/${loan.id}/emis`);
      container.append(renderLoan(loan, payments.emis));
    }
    window.lucide?.createIcons();
  } catch (error) {
    setError("loans-error", error.message);
  } finally {
    byId("loans-loading").hidden = true;
  }
}

function renderLoan(loan, payments) {
  const card = makeElement("article", "loan-card");
  const top = makeElement("div", "loan-card-top");
  const titleGroup = makeElement("div", "loan-title-group");
  const mark = makeElement("span", "loan-mark");
  mark.innerHTML = '<i data-lucide="landmark"></i>';
  const title = makeElement("div");
  title.append(
    makeElement("h3", "", loan.name),
    makeElement("p", "", loan.lender),
  );
  titleGroup.append(mark, title);
  const emi = makeElement("div", "loan-emi");
  emi.append(
    makeElement("strong", "", api.formatCurrency(loan.emi_amount)),
    makeElement("span", "", "per month"),
  );
  top.append(titleGroup, emi);
  const progress = makeElement("div", "budget-progress");
  const progressBar = makeElement("span");
  progressBar.style.width = `${Math.min(Number(loan.paid_percent), 100)}%`;
  progress.append(progressBar);
  const progressHeading = makeElement("div", "budget-item-bottom");
  progressHeading.append(
    makeElement("span", "", `${loan.paid_installments} of ${loan.term_months} payments made`),
    makeElement("span", "", `${Number(loan.paid_percent).toFixed(0)}%`),
  );
  const details = makeElement("div", "loan-details");
  [
    ["Original amount", api.formatCurrency(loan.principal)],
    ["Remaining principal", api.formatCurrency(loan.outstanding_principal)],
    ["Annual rate", `${loan.annual_interest_rate}%`],
    ["Projected finish", formatDate(loan.completion_date, { month: "short", year: "numeric" })],
  ].forEach(([label, value]) => {
    const cell = makeElement("div");
    cell.append(makeElement("span", "", label), makeElement("strong", "", value));
    details.append(cell);
  });
  const emiList = makeElement("div", "emi-list");
  const upcoming = payments
    .filter((payment) => payment.status === "due")
    .slice(0, 3);
  if (!upcoming.length) {
    emiList.append(makeElement("p", "quiet-empty", "All scheduled payments are marked paid."));
  }
  upcoming.forEach((payment) => {
    const row = makeElement("div", "emi-row");
    const dateLabel = makeElement("div");
    dateLabel.append(
      makeElement("strong", "", `Due ${formatDate(payment.due_date)}`),
      makeElement("small", "", payment.status === "paid" ? "Paid" : "Scheduled"),
    );
    const right = makeElement("div");
    right.append(makeElement("b", "", api.formatCurrency(payment.amount)));
    const paid = makeElement(
      "button",
      "button button-primary button-small",
      "Mark paid",
    );
    paid.type = "button";
    paid.addEventListener("click", async () => {
      paid.disabled = true;
      try {
        await api.requestJson(
          `/api/loans/${loan.id}/emis/${payment.due_month}/pay`,
          { method: "POST" },
        );
        await loadLoans();
        await api.refreshDashboard();
      } catch (error) {
        setError("loans-error", error.message);
        paid.disabled = false;
      }
    });
    right.append(paid);
    row.append(dateLabel, right);
    emiList.append(row);
  });
  card.append(top, progress, progressHeading, details, emiList);
  return card;
}

async function loadBudgets() {
  setError("budgets-error", "");
  byId("budgets-loading").hidden = false;
  const month = byId("budget-month").value || currentMonth();
  byId("budget-month").value = month;
  byId("budgets-empty").hidden = true;
  try {
    const [result, overview, emis] = await Promise.all([
      api.requestJson(`/api/budgets?month=${month}`),
      api.requestJson(`/api/dashboard?month=${month}`),
      api.requestJson(`/api/emis?month=${month}`),
    ]);
    renderBudgets(result.budgets);
    byId("budget-spending").textContent = api.formatCurrency(overview.totals.expenses);
    const change = overview.totals.expense_change_percent;
    const changeAmount = overview.totals.expense_change_amount;
    byId("budget-change").textContent = change === null
      ? "New spending this month"
      : Number(changeAmount) > 0
        ? `${api.formatCurrency(changeAmount)} more than last month (${Number(change).toFixed(1)}%).`
        : Number(changeAmount) < 0
          ? `${api.formatCurrency(String(changeAmount).slice(1))} less than last month (${Number(change).toFixed(1)}%).`
          : "Spending is unchanged from last month.";
    renderUpcomingEmis(emis.emis);
  } catch (error) {
    setError("budgets-error", error.message);
  } finally {
    byId("budgets-loading").hidden = true;
  }
}

function renderBudgets(budgets) {
  const container = byId("budget-list");
  container.replaceChildren();
  byId("budgets-empty").hidden = budgets.length > 0;
  budgets.forEach((budget) => {
    const card = makeElement("article", "budget-item");
    const top = makeElement("div", "budget-item-top");
    top.append(
      makeElement("strong", "", budget.category),
      makeElement("span", "", `${Number(budget.used_percent).toFixed(0)}% used`),
    );
    const bar = makeElement("div", "budget-progress");
    const fill = makeElement("span");
    const usage = Number(budget.used_percent);
    fill.style.width = `${Math.min(usage, 100)}%`;
    if (usage >= 100) bar.classList.add("exceeded");
    else if (usage >= 80) bar.classList.add("warning");
    bar.append(fill);
    const bottom = makeElement("div", "budget-item-bottom");
    bottom.append(
      makeElement("span", "", `${api.formatCurrency(budget.spent)} spent`),
      makeElement("span", "", `of ${api.formatCurrency(budget.amount)}`),
    );
    card.append(top, bar, bottom);
    if (usage >= 100) {
      card.append(
        makeElement(
          "span",
          "budget-warning exceeded",
          `Spending is ${api.formatCurrency(budget.over_amount)} over this budget.`,
        ),
      );
    } else if (usage >= 80) {
      card.append(
        makeElement("span", "budget-warning", "You have used at least 80% of this budget."),
      );
    }
    container.append(card);
  });
}

function renderUpcomingEmis(emis) {
  const container = byId("upcoming-emis");
  container.replaceChildren();
  const remaining = emis.filter((payment) => payment.status === "due");
  byId("upcoming-empty").hidden = remaining.length > 0;
  remaining.slice(0, 3).forEach((payment) => {
    const row = makeElement("div", "upcoming-row");
    row.append(
      makeElement("span", "", `${payment.loan_name} · ${formatDate(payment.due_date, { month: "short", day: "numeric" })}`),
      makeElement("strong", "", api.formatCurrency(payment.amount)),
    );
    container.append(row);
  });
}

async function loadGoals() {
  setError("savings-error", "");
  byId("goals-loading").hidden = false;
  try {
    const result = await api.requestJson("/api/savings-goals");
    const container = byId("goal-list");
    container.replaceChildren();
    byId("goals-empty").hidden = result.goals.length > 0;
    result.goals.forEach((goal) => container.append(renderGoal(goal)));
    window.lucide?.createIcons();
  } catch (error) {
    setError("savings-error", error.message);
  } finally {
    byId("goals-loading").hidden = true;
  }
}

function renderGoal(goal) {
  const card = makeElement("article", "goal-card");
  const top = makeElement("div", "goal-card-top");
  const titleGroup = makeElement("div", "goal-title-group");
  const mark = makeElement("span", "goal-mark");
  mark.innerHTML = '<i data-lucide="target"></i>';
  const title = makeElement("div");
  title.append(
    makeElement("h3", "", goal.name),
    makeElement(
      "p",
      "",
      goal.target_date
        ? `Target ${formatDate(goal.target_date, { month: "long", year: "numeric" })}`
        : "No target month set",
    ),
  );
  titleGroup.append(mark, title);
  top.append(titleGroup);
  const progressGroup = makeElement("div", "goal-card-progress");
  const heading = makeElement("div", "goal-progress-heading");
  heading.append(
    makeElement("strong", "", api.formatCurrency(goal.current_amount)),
    makeElement("span", "", `${Number(goal.progress_percent).toFixed(0)}% of ${api.formatCurrency(goal.target_amount)}`),
  );
  const progress = makeElement("div", "goal-progress");
  const fill = makeElement("span");
  fill.style.width = `${Math.min(Number(goal.progress_percent), 100)}%`;
  progress.append(fill);
  progressGroup.append(heading, progress);
  const footer = makeElement("div", "goal-card-footer");
  footer.append(
    makeElement(
      "span",
      "",
    `${api.formatCurrency(goal.remaining_amount)} to go`,
    ),
  );
  const form = document.createElement("form");
  form.className = "goal-contribution-form";
  const input = document.createElement("input");
  input.type = "number";
  input.min = "0";
  input.step = "0.01";
  input.required = true;
  input.value = goal.current_amount;
  input.setAttribute("aria-label", `Update saved amount for ${goal.name}`);
  const save = makeElement("button", "button button-secondary button-small", "Update");
  save.type = "submit";
  form.append(input, save);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      await api.requestJson(`/api/savings-goals/${goal.id}`, {
        method: "PATCH",
        body: JSON.stringify({ current_amount: input.value }),
      });
      await loadGoals();
    } catch (error) {
      setError("savings-error", error.message);
    }
  });
  footer.append(form);
  const actions = makeElement("div", "goal-actions");
  const edit = makeElement("button", "icon-button");
  edit.type = "button";
  edit.setAttribute("aria-label", `Edit savings goal ${goal.name}`);
  edit.title = "Edit goal";
  edit.innerHTML = '<i data-lucide="pencil"></i>';
  edit.addEventListener("click", () => openGoalDialog(goal));
  const remove = makeElement("button", "icon-button");
  remove.type = "button";
  remove.setAttribute("aria-label", `Delete savings goal ${goal.name}`);
  remove.title = "Delete goal";
  remove.innerHTML = '<i data-lucide="trash-2"></i>';
  remove.addEventListener("click", async () => {
    if (!window.confirm(`Delete savings goal “${goal.name}”?`)) return;
    try {
      await api.requestJson(`/api/savings-goals/${goal.id}`, { method: "DELETE" });
      await loadGoals();
    } catch (error) {
      setError("savings-error", error.message);
    }
  });
  actions.append(edit, remove);
  card.append(top, progressGroup, footer, actions);
  return card;
}

async function loadSettings() {
  setError("settings-error", "");
  byId("settings-loading").hidden = false;
  try {
    const result = await api.requestJson("/api/settings");
    byId("settings-username").value = result.username;
    byId("settings-email").value = result.email;
    byId("settings-currency").value = result.currency;
    byId("settings-theme").value = result.theme;
  } catch (error) {
    setError("settings-error", error.message);
  } finally {
    byId("settings-loading").hidden = true;
  }
}

function openDialog(id) {
  const dialog = byId(id);
  dialog.showModal();
}

function openGoalDialog(goal = null) {
  const form = byId("goal-form");
  form.reset();
  byId("goal-id").value = goal?.id || "";
  byId("goal-name").value = goal?.name || "";
  byId("goal-target").value = goal?.target_amount || "";
  byId("goal-current").value = goal?.current_amount || "0.00";
  byId("goal-month").value = goal?.target_date ? goal.target_date.slice(0, 7) : "";
  byId("goal-dialog-title").textContent = goal ? "Edit savings goal" : "Add a savings goal";
  form.querySelector('button[type="submit"]').textContent = goal
    ? "Save changes"
    : "Save goal";
  setError("goal-form-error", "");
  openDialog("goal-dialog");
}

async function exportTransactions() {
  setError("settings-error", "");
  try {
    const response = await fetch("/api/export.zip");
    if (!response.ok) {
      throw new Error("We could not export your transactions. Please try again.");
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "finora-transactions.zip";
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 0);
  } catch (error) {
    setError("settings-error", error.message);
  }
}

function bindPageHandlers() {
  if (handlersBound) return;
  handlersBound = true;

  document.querySelectorAll("[data-transaction-tab]").forEach((button) => {
    button.addEventListener("click", () =>
      updateTransactionTab(button.dataset.transactionTab),
    );
  });
  ["transaction-search", "transaction-sort", "transaction-category-filter", "transaction-month-filter"].forEach((id) => {
    byId(id).addEventListener(
      id === "transaction-search" ? "input" : "change",
      loadTransactions,
    );
  });
  document.querySelectorAll("[data-period]").forEach((button) => {
    button.addEventListener("click", () => {
      period = button.dataset.period;
      document.querySelectorAll("[data-period]").forEach((item) => {
        item.classList.toggle("active", item === button);
      });
      loadTransactions();
    });
  });
  byId("summary-date").value = localDate();
  byId("summary-date").addEventListener("change", loadTransactions);
  byId("transaction-month-filter").value = currentMonth();
  byId("transaction-category-filter").addEventListener("focus", async () => {
    try {
      await setCategoryOptions(
        byId("transaction-category-filter"),
        transactionTab,
        true,
      );
    } catch (error) {
      setError("transactions-error", error.message);
    }
  }, { once: true });

  byId("new-transaction-button").addEventListener("click", () => {
    if (transactionTab === "recurring") openRecurringDialog();
    else openTransactionDialog(null, transactionTab);
  });
  byId("empty-add-transaction").addEventListener("click", () => {
    if (transactionTab === "recurring") openRecurringDialog();
    else openTransactionDialog(null, transactionTab);
  });
  byId("add-recurring-button").addEventListener("click", openRecurringDialog);
  byId("transaction-type").addEventListener("change", async () => {
    try {
      await setCategoryOptions(
        byId("transaction-category"),
        byId("transaction-type").value,
      );
    } catch (error) {
      setError("transaction-form-error", error.message);
    }
  });
  byId("transaction-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    setError("transaction-form-error", "");
    const id = byId("transaction-id").value;
    const payload = {
      type: byId("transaction-type").value,
      amount: byId("transaction-amount").value,
      description: byId("transaction-description").value.trim(),
      date: byId("transaction-date").value,
      category_id: byId("transaction-category").value || null,
    };
    try {
      await api.requestJson(
        id ? `/api/transactions/${id}` : "/api/transactions",
        {
          method: id ? "PATCH" : "POST",
          body: JSON.stringify(payload),
        },
      );
      byId("transaction-dialog").close();
      await loadTransactions();
      await api.refreshDashboard();
    } catch (error) {
      setError("transaction-form-error", error.message);
    }
  });

  byId("recurring-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    setError("recurring-form-error", "");
    const id = byId("recurring-id").value;
    const payload = {
      name: byId("recurring-name").value.trim(),
      type: byId("recurring-type").value,
      payment_type: byId("recurring-kind").value,
      amount: byId("recurring-amount").value,
      payment_day: byId("recurring-day").value,
      starts_on: byId("recurring-starts").value,
      ends_on: byId("recurring-ends").value || null,
      category_id: byId("recurring-category").value || null,
    };
    try {
      await api.requestJson(
        id ? `/api/recurring/${id}` : "/api/recurring",
        {
          method: id ? "PATCH" : "POST",
          body: JSON.stringify(payload),
        },
      );
      byId("recurring-dialog").close();
      await loadTransactions();
    } catch (error) {
      setError("recurring-form-error", error.message);
    }
  });

  byId("new-loan-button").addEventListener("click", () => {
    byId("loan-form").reset();
    byId("loan-start").value = localDate();
    setError("loan-form-error", "");
    openDialog("loan-dialog");
  });
  byId("empty-add-loan").addEventListener("click", () => byId("new-loan-button").click());
  byId("loan-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    setError("loan-form-error", "");
    const payload = {
      name: byId("loan-name").value.trim(),
      lender: byId("loan-lender").value.trim(),
      principal: byId("loan-principal").value,
      annual_interest_rate: byId("loan-rate").value,
      term_months: byId("loan-term").value,
      start_date: byId("loan-start").value,
      due_day: byId("loan-due-day").value,
    };
    try {
      await api.requestJson("/api/loans", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      byId("loan-dialog").close();
      await loadLoans();
      await api.refreshDashboard();
    } catch (error) {
      setError("loan-form-error", error.message);
    }
  });

  byId("budget-month").value = currentMonth();
  byId("budget-month").addEventListener("change", loadBudgets);
  byId("budget-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    setError("budgets-error", "");
    try {
      await api.requestJson("/api/budgets", {
        method: "POST",
        body: JSON.stringify({
          month: byId("budget-month").value,
          category_id: byId("budget-category").value || null,
          amount: byId("budget-amount").value,
        }),
      });
      byId("budget-form").reset();
      await loadBudgets();
    } catch (error) {
      setError("budgets-error", error.message);
    }
  });

  byId("new-goal-button").addEventListener("click", () => {
    openGoalDialog();
  });
  byId("empty-add-goal").addEventListener("click", () => byId("new-goal-button").click());
  byId("goal-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    setError("goal-form-error", "");
    const id = byId("goal-id").value;
    try {
      await api.requestJson(
        id ? `/api/savings-goals/${id}` : "/api/savings-goals",
        {
        method: id ? "PATCH" : "POST",
        body: JSON.stringify({
          name: byId("goal-name").value.trim(),
          target_amount: byId("goal-target").value,
          current_amount: byId("goal-current").value,
          target_date: byId("goal-month").value
            ? `${byId("goal-month").value}-01`
            : null,
        }),
        },
      );
      byId("goal-dialog").close();
      await loadGoals();
    } catch (error) {
      setError("goal-form-error", error.message);
    }
  });

  byId("profile-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    setError("settings-error", "");
    try {
      const result = await api.requestJson("/api/settings", {
        method: "PATCH",
        body: JSON.stringify({
          username: byId("settings-username").value.trim(),
          email: byId("settings-email").value.trim(),
          currency: byId("settings-currency").value,
          theme: byId("settings-theme").value,
        }),
      });
      api.updateProfile(result);
      byId("profile-name").textContent = result.username;
      await api.refreshDashboard();
    } catch (error) {
      setError("settings-error", error.message);
    }
  });
  byId("settings-theme").addEventListener("change", () => {
    api.setTheme(byId("settings-theme").value);
  });
  byId("settings-currency").addEventListener("change", () => {
    api.updateCurrency(byId("settings-currency").value);
  });
  byId("export-transactions-button").addEventListener("click", exportTransactions);
  byId("password-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    setError("settings-error", "");
    try {
      await api.requestJson("/api/settings", {
        method: "PATCH",
        body: JSON.stringify({ password: byId("settings-password").value }),
      });
      byId("password-form").reset();
      setError("settings-error", "Your password was updated.");
      byId("settings-error").classList.add("success-message");
    } catch (error) {
      byId("settings-error").classList.remove("success-message");
      setError("settings-error", error.message);
    }
  });
  byId("delete-account-button").addEventListener("click", async () => {
    if (!window.confirm("Permanently delete your account and all its finance records? This cannot be undone.")) return;
    try {
      await api.requestJson("/api/account", { method: "DELETE" });
      api.onSignedOut();
    } catch (error) {
      setError("settings-error", error.message);
    }
  });
  document.querySelectorAll("[data-close-dialog]").forEach((button) => {
    button.addEventListener("click", () => byId(button.dataset.closeDialog).close());
  });
}

export async function initializePage(page, helpers) {
  api = helpers;
  bindPageHandlers();
  if (page === "transactions") {
    await setCategoryOptions(
      byId("transaction-category-filter"),
      null,
      true,
    );
    await loadTransactions();
  } else if (page === "loans") {
    await loadLoans();
  } else if (page === "budgets") {
    await setCategoryOptions(byId("budget-category"), "expense");
    await loadBudgets();
  } else if (page === "savings") {
    await loadGoals();
  } else if (page === "settings") {
    await loadSettings();
  }
}
