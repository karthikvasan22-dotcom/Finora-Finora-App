import { initializePage } from "./pages.js?v=20261216";

const authScreen = document.querySelector("#auth-screen");
const appShell = document.querySelector("#app-shell");
const authForm = document.querySelector("#auth-form");
const authError = document.querySelector("#auth-error");
const dashboardError = document.querySelector("#dashboard-error");
const monthPicker = document.querySelector("#month-picker");
const metricGrid = document.querySelector("#metric-grid");
const chartGrid = document.querySelector("#chart-grid");
const expenseDialog = document.querySelector("#expense-dialog");
const expenseForm = document.querySelector("#expense-form");
const expenseError = document.querySelector("#expense-error");
const charts = new Map();
const countedMetrics = new Set();
let csrfToken = "";
let authMode = "login";
let passwordResetToken = new URLSearchParams(location.hash.slice(1)).get("reset_token") || "";
let currency = "USD";
let installPrompt = null;

const pageNames = {
  dashboard: "Dashboard",
  transactions: "Transactions",
  loans: "Loans & EMI",
  budgets: "Budgets",
  savings: "Savings",
  settings: "Settings",
};

const monthPickerButton = document.querySelector("#month-picker-button");
const monthPickerPopover = document.querySelector("#month-picker-popover");
const monthPickerLabel = document.querySelector("#month-picker-label");
const monthPickerYear = document.querySelector("#month-picker-year");
const monthPickerGrid = document.querySelector("#month-picker-grid");
const monthNames = [
  "Jan", "Feb", "Mar", "Apr", "May", "Jun",
  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
];
let calendarYear = new Date().getFullYear();

function formatPickerMonth(value) {
  if (!value) return "Choose month";
  const [year, month] = value.split("-").map(Number);
  return `${new Intl.DateTimeFormat(undefined, { month: "long" }).format(
    new Date(year, month - 1, 1),
  )} ${year}`;
}

function updatePickerLabel() {
  monthPickerLabel.textContent = formatPickerMonth(monthPicker.value);
}

function closeMonthPicker() {
  monthPickerPopover.hidden = true;
  monthPickerButton.setAttribute("aria-expanded", "false");
}

function selectPickerMonth(monthNumber) {
  const month = `${calendarYear}-${String(monthNumber).padStart(2, "0")}`;
  monthPicker.value = month;
  updatePickerLabel();
  closeMonthPicker();
  monthPicker.dispatchEvent(new Event("change", { bubbles: true }));
}

function renderMonthPicker() {
  const selected = monthPicker.value;
  const now = new Date();
  const currentMonth = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
  monthPickerYear.textContent = calendarYear;
  monthPickerGrid.replaceChildren();

  monthNames.forEach((name, index) => {
    const monthNumber = index + 1;
    const value = `${calendarYear}-${String(monthNumber).padStart(2, "0")}`;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "month-picker-month";
    button.textContent = name;
    button.setAttribute("aria-label", formatPickerMonth(value));
    button.classList.toggle("is-current", value === currentMonth);
    button.classList.toggle("is-selected", value === selected);
    button.setAttribute("aria-selected", String(value === selected));
    button.addEventListener("click", () => selectPickerMonth(monthNumber));
    monthPickerGrid.append(button);
  });
  window.lucide?.createIcons();
}

function setupMonthPicker() {
  monthPickerButton.addEventListener("click", () => {
    const opening = monthPickerPopover.hidden;
    if (opening) {
      const [year] = monthPicker.value.split("-").map(Number);
      calendarYear = year || new Date().getFullYear();
      renderMonthPicker();
      monthPickerPopover.hidden = false;
      monthPickerButton.setAttribute("aria-expanded", "true");
      monthPickerGrid.querySelector(".is-selected")?.focus();
    } else {
      closeMonthPicker();
    }
  });

  document.querySelector("#month-picker-prev").addEventListener("click", () => {
    calendarYear -= 1;
    renderMonthPicker();
  });
  document.querySelector("#month-picker-next").addEventListener("click", () => {
    calendarYear += 1;
    renderMonthPicker();
  });
  document.querySelector("#month-picker-today").addEventListener("click", () => {
    const now = new Date();
    calendarYear = now.getFullYear();
    selectPickerMonth(now.getMonth() + 1);
  });

  document.addEventListener("click", (event) => {
    if (!event.target.closest(".month-picker")) closeMonthPicker();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      closeMonthPicker();
      monthPickerButton.focus();
    }
  });
  monthPicker.addEventListener("change", updatePickerLabel);
  updatePickerLabel();
}

const healthNames = {
  savings_rate: "Savings rate",
  emi_burden: "EMI burden",
  budget_usage: "Budget use",
  expense_ratio: "Expense ratio",
};

function csrfHeaders() {
  return csrfToken ? { "X-CSRFToken": csrfToken } : {};
}

async function requestJson(url, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (options.body) headers["Content-Type"] = "application/json";
  if (options.method && options.method !== "GET") {
    Object.assign(headers, csrfHeaders());
  }
  let response;
  try {
    response = await fetch(url, { ...options, headers });
  } catch {
    throw new Error("Unable to reach Finora. Check your connection and try again.");
  }
  let payload = {};
  try {
    payload = await response.json();
  } catch {
    if (!response.ok) throw new Error("Something went wrong. Please try again.");
  }
  if (!response.ok) {
    throw new Error(payload.error || "Something went wrong. Please try again.");
  }
  return payload;
}

async function refreshCsrfToken() {
  const csrf = await requestJson("/api/auth/csrf");
  csrfToken = csrf.csrf_token;
}

async function postAuthJson(url, payload) {
  await refreshCsrfToken();
  const options = { method: "POST" };
  if (payload !== undefined) options.body = JSON.stringify(payload);
  return requestJson(url, options);
}

function formatCurrency(value) {
  const amount = Number(value || 0);
  return new Intl.NumberFormat(undefined, {
    style: "currency",
    currency,
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(Number.isFinite(amount) ? amount : 0);
}

function countUp(element, value, key) {
  if (
    countedMetrics.has(key) ||
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  ) {
    element.textContent = formatCurrency(value);
    countedMetrics.add(key);
    return;
  }
  countedMetrics.add(key);
  const target = Number(value || 0);
  const start = performance.now();
  const duration = 650;
  const frame = (now) => {
    const progress = Math.min((now - start) / duration, 1);
    const eased = 1 - (1 - progress) ** 3;
    element.textContent = formatCurrency(target * eased);
    if (progress < 1) requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
}

function setTheme(theme) {
  if (theme === "system") {
    document.documentElement.removeAttribute("data-theme");
  } else {
    document.documentElement.dataset.theme = theme;
  }
  const icon = document.querySelector("#theme-toggle i");
  if (icon) {
    icon.setAttribute("data-lucide", theme === "dark" ? "sun" : "moon");
    window.lucide?.createIcons();
  }
}

function updateProfile(user) {
  currency = user.currency || "USD";
  const name = user.username || "friend";
  const initial = name.trim().charAt(0).toUpperCase() || "F";
  document.querySelector("#profile-name").textContent = name;
  document.querySelector("#profile-avatar").textContent = initial;
  document.querySelector("#topbar-avatar").textContent = initial;
  document.querySelector("#mobile-avatar").textContent = initial;
  document.querySelector("#account-menu-avatar").textContent = initial;
  document.querySelector("#account-menu-name").textContent = name;
  document.querySelector("#currency-prefix").textContent =
    new Intl.NumberFormat(undefined, {
      style: "currency",
      currency,
      minimumFractionDigits: 0,
      maximumFractionDigits: 0,
    })
      .formatToParts(0)
      .find((part) => part.type === "currency")?.value || currency;
  setTheme(user.theme || "system");
}

function setupPwaInstall() {
  const installButton = document.querySelector("#install-app-button");
  const installStatus = document.querySelector("#install-status");
  const isInstalled =
    window.matchMedia("(display-mode: standalone)").matches ||
    window.navigator.standalone === true;

  if (isInstalled) {
    installButton.hidden = true;
    installStatus.textContent = "Finora is installed on this device.";
    installStatus.hidden = false;
  }

  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    installPrompt = event;
  });

  window.addEventListener("appinstalled", () => {
    installPrompt = null;
    installButton.hidden = true;
    installStatus.textContent = "Finora is installed on this device.";
    installStatus.hidden = false;
  });

  installButton.addEventListener("click", async () => {
    if (installPrompt) {
      const prompt = installPrompt;
      installPrompt = null;
      await prompt.prompt();
      const choice = await prompt.userChoice;
      if (choice.outcome === "accepted") {
        installStatus.textContent = "Finora is being added to your home screen.";
        installStatus.hidden = false;
      }
      return;
    }

    const isIos =
      /iphone|ipad|ipod/i.test(navigator.userAgent) ||
      (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
    installStatus.textContent = isIos
      ? "In Safari, tap Share, then Add to Home Screen."
      : "Open your browser menu and choose Install app or Add to Home Screen.";
    installStatus.hidden = false;
  });

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker
      .register("/service-worker.js", { scope: "/" })
      .then((registration) => registration.update())
      .catch((error) => {
        console.warn("Finora could not enable its offline app shell.", error);
      });
  }
}

function setAuthMode(mode) {
  authMode = mode;
  const registering = mode === "register";
  const recovering = mode === "forgot";
  const resetting = mode === "reset";
  document.querySelector("#auth-title").textContent = resetting
    ? "Choose a new password."
    : recovering
      ? "Reset your password."
      : registering
        ? "Let’s get started."
        : "Welcome back.";
  document.querySelector("#auth-copy").textContent = resetting
    ? "Choose a strong password you have not used here before."
    : recovering
      ? "Enter your account email and we’ll send a secure reset link."
      : registering
        ? "Create your account and make sense of your money."
        : "Sign in to see your monthly picture.";
  document.querySelector("#identity-label").textContent = registering
    ? "Your name"
    : "Email or username";
  document.querySelector("#auth-identity").autocomplete = registering
    ? "username"
    : "username";
  document.querySelector("#auth-identity").hidden = recovering || resetting;
  document.querySelector("#auth-identity").required = !recovering && !resetting;
  document.querySelector("#identity-label").hidden = recovering || resetting;
  document.querySelector("#email-label").hidden = !registering && !recovering;
  document.querySelector("#auth-email").hidden = !registering && !recovering;
  document.querySelector("#auth-email").required = registering || recovering;
  document.querySelector("#password-label-row").hidden = recovering;
  document.querySelector("#password-input-wrap").hidden = recovering;
  document.querySelector("#auth-password").required = !recovering;
  document.querySelector("#auth-password-label").textContent = resetting
    ? "New password"
    : "Password";
  document.querySelector("#forgot-password-button").hidden = registering || resetting;
  document.querySelector("#auth-confirm-password-label").hidden = !resetting;
  document.querySelector("#auth-confirm-password").hidden = !resetting;
  document.querySelector("#auth-confirm-password").required = resetting;
  document.querySelector("#auth-submit").textContent = resetting
    ? "Update password"
    : recovering
      ? "Send reset link"
      : registering
        ? "Create account"
        : "Sign in";
  document.querySelector("#auth-switch").innerHTML = recovering || resetting
    ? 'Remembered your password? <button class="text-button" type="button" id="auth-switch-button">Back to sign in</button>'
    : registering
    ? 'Already have an account? <button class="text-button" type="button" id="auth-switch-button">Sign in</button>'
    : 'New to Finora? <button class="text-button" type="button" id="auth-switch-button">Create an account</button>';
  document.querySelector("#auth-password").autocomplete = registering
    || resetting
    ? "new-password"
    : "current-password";
  document.querySelector("#auth-password").value = "";
  document.querySelector("#auth-confirm-password").value = "";
  document.querySelector("#auth-error").hidden = true;
  document.querySelector("#auth-success").hidden = true;
  document.querySelector("#auth-switch-button").addEventListener(
    "click",
    () => setAuthMode(recovering || resetting || registering ? "login" : "register"),
    { once: true },
  );
}

function showAuthenticated(user) {
  updateProfile(user);
  authScreen.hidden = true;
  appShell.hidden = false;
  setPage("dashboard");
}

function showSignIn() {
  appShell.hidden = true;
  authScreen.hidden = false;
  setAuthMode("login");
  document.querySelector("#auth-identity").focus();
}

document.querySelector("#forgot-password-button").addEventListener("click", () => {
  setAuthMode("forgot");
  document.querySelector("#auth-email").focus();
});

document.querySelector("#password-toggle").addEventListener("click", () => {
  const password = document.querySelector("#auth-password");
  const showing = password.type === "text";
  password.type = showing ? "password" : "text";
  document.querySelector("#password-toggle").setAttribute(
    "aria-label",
    showing ? "Show password" : "Hide password",
  );
  document.querySelector("#password-toggle").innerHTML =
    `<i data-lucide="${showing ? "eye" : "eye-off"}"></i>`;
  window.lucide?.createIcons();
});

function changeLabel(value) {
  if (value === null || value === undefined) {
    return { text: "New", direction: "neutral" };
  }
  const change = Number(value);
  const sign = change > 0 ? "+" : "";
  return {
    text: `${sign}${change.toFixed(1)}%`,
    direction: change === 0 ? "neutral" : change > 0 ? "positive" : "negative",
  };
}

function setChange(selector, value, inverse = false) {
  const element = document.querySelector(selector);
  const change = changeLabel(value);
  element.textContent = change.text;
  element.classList.remove("positive", "negative");
  if (change.direction !== "neutral") {
    const isPositive = change.direction === "positive";
    element.classList.add((isPositive !== inverse) ? "positive" : "negative");
  }
}

function renderMetrics(totals) {
  const metrics = {
    income: totals.income,
    expenses: totals.expenses,
    savings: totals.savings,
    emi: totals.emi_obligation,
  };
  Object.entries(metrics).forEach(([key, value]) => {
    const element = document.querySelector(`[data-metric="${key}"]`);
    countUp(element, value, key);
  });
  setChange('[data-change="income"]', totals.income_change_percent);
  setChange('[data-change="expenses"]', totals.expense_change_percent, true);
  setChange('[data-change="savings"]', totals.savings_change_percent);
  setChange('[data-change="emi"]', totals.emi_change_percent, true);
  document.querySelector("#available-balance").textContent = formatCurrency(
    totals.available_balance,
  );
  document.querySelector("#yearly-savings").textContent = formatCurrency(
    totals.yearly_savings,
  );
  document.querySelector("#yearly-assumption").textContent =
    totals.yearly_savings_assumption;
}

function labelClass(label) {
  if (label === "Healthy") return "status-healthy";
  if (label === "Needs Attention") return "status-attention";
  if (label === "High Spending") return "status-high";
  return "status-neutral";
}

function renderHealth(health) {
  const overall = document.querySelector("#health-overall");
  overall.textContent = health.overall;
  overall.className = `health-status ${labelClass(health.overall)}`;
  const container = document.querySelector("#health-indicators");
  container.replaceChildren();
  Object.entries(healthNames).forEach(([key, title]) => {
    const item = health[key];
    const row = document.createElement("div");
    row.className = "health-indicator";
    const dot = document.createElement("span");
    dot.className = `health-dot ${item.label === "Needs Attention" ? "attention" : item.label === "High Spending" ? "high" : ""}`;
    dot.setAttribute("aria-hidden", "true");
    const content = document.createElement("div");
    const name = document.createElement("strong");
    name.textContent = title;
    const reason = document.createElement("p");
    reason.textContent = item.reason;
    content.append(name, reason);
    const value = document.createElement("b");
    value.textContent = item.value === null ? "—" : `${item.value}%`;
    row.append(dot, content, value);
    container.append(row);
  });
}

function chartColors() {
  const styles = getComputedStyle(document.documentElement);
  return {
    accent: styles.getPropertyValue("--accent").trim(),
    text: styles.getPropertyValue("--secondary").trim(),
    strongText: styles.getPropertyValue("--text").trim(),
    surface: styles.getPropertyValue("--surface").trim(),
    border: styles.getPropertyValue("--border").trim(),
    tints: [1, 2, 3, 4, 5, 6].map((step) =>
      styles.getPropertyValue(`--chart-tint-${step}`).trim(),
    ),
  };
}

function baseChartOptions(currencyFormat = true) {
  const colors = chartColors();
  return {
    responsive: true,
    maintainAspectRatio: false,
    animation: window.matchMedia("(prefers-reduced-motion: reduce)").matches
      ? false
      : { duration: 450 },
    plugins: {
      legend: {
        labels: {
          usePointStyle: true,
          boxWidth: 7,
          boxHeight: 7,
          color: colors.text,
          padding: 16,
          font: { size: 11 },
        },
      },
      tooltip: {
        backgroundColor: colors.surface,
        titleColor: colors.strongText,
        bodyColor: colors.strongText,
        borderColor: colors.border,
        borderWidth: 1,
        cornerRadius: 12,
        displayColors: false,
        padding: 12,
        callbacks: {
          label(context) {
            const label = context.dataset.label || context.label || "";
            const amount = context.parsed?.y ?? context.parsed?.x ?? context.raw;
            return `${label}: ${currencyFormat ? formatCurrency(amount) : amount}`;
          },
        },
      },
    },
  };
}

function destroyChart(id) {
  if (charts.has(id)) {
    charts.get(id).destroy();
    charts.delete(id);
  }
}

function hasChartData(id, values, canvas) {
  const empty = canvas.parentElement.querySelector(".chart-empty");
  const hasData = values.some((value) => Number(value) !== 0);
  if (empty) empty.hidden = hasData;
  canvas.hidden = !hasData;
  return hasData;
}

function renderCharts(data) {
  if (!window.Chart) return;
  const colors = chartColors();
  window.Chart.defaults.color = colors.text;
  window.Chart.defaults.font.family =
    '-apple-system, BlinkMacSystemFont, "SF Pro Text", system-ui, sans-serif';
  window.Chart.defaults.font.size = 11;

  const incomeCanvas = document.querySelector("#income-chart");
  destroyChart("income");
  charts.set(
    "income",
    new window.Chart(incomeCanvas, {
      type: "bar",
      data: {
        labels: data.income_expenses.labels,
        datasets: [
          {
            label: "Income",
            data: data.income_expenses.income.map(Number),
            backgroundColor: colors.accent,
            borderRadius: 7,
            maxBarThickness: 26,
          },
          {
            label: "Expenses",
            data: data.income_expenses.expenses.map(Number),
            backgroundColor: colors.tints[3],
            borderRadius: 8,
            borderSkipped: false,
            maxBarThickness: 26,
          },
        ],
      },
      options: {
        ...baseChartOptions(),
        scales: {
          x: { grid: { display: false }, border: { display: false } },
          y: {
            beginAtZero: true,
            grid: { color: colors.border, drawTicks: false, lineWidth: 0.6 },
            border: { display: false },
            ticks: {
              maxTicksLimit: 5,
              padding: 8,
              callback: (value) => formatCompact(value),
            },
          },
        },
      },
    }),
  );

  const categoryCanvas = document.querySelector("#category-chart");
  const categoryValues = data.expense_categories.values.map(Number);
  destroyChart("category");
  if (
    hasChartData(
      "category",
      categoryValues,
      categoryCanvas,
    )
  ) {
    charts.set(
      "category",
      new window.Chart(categoryCanvas, {
        type: "doughnut",
        data: {
          labels: data.expense_categories.labels,
          datasets: [
            {
              data: categoryValues,
              backgroundColor: categoryValues.map(
                (_, index) => colors.tints[index % colors.tints.length],
              ),
              borderWidth: 0,
              hoverOffset: 3,
              spacing: 2,
            },
          ],
        },
        options: {
          ...baseChartOptions(),
          cutout: "70%",
          plugins: {
            ...baseChartOptions().plugins,
            legend: {
              position: "right",
              labels: { ...baseChartOptions().plugins.legend.labels, padding: 14 },
            },
          },
        },
      }),
    );
  }

  const dailyCanvas = document.querySelector("#daily-chart");
  destroyChart("daily");
  charts.set(
    "daily",
    new window.Chart(dailyCanvas, {
      type: "bar",
      data: {
        labels: data.daily_spending.labels,
        datasets: [
          {
            label: "Expenses",
            data: data.daily_spending.values.map(Number),
            backgroundColor: colors.tints[2],
            borderRadius: 7,
            borderSkipped: false,
            maxBarThickness: 15,
          },
        ],
      },
      options: {
        ...baseChartOptions(),
        plugins: {
          ...baseChartOptions().plugins,
          legend: { display: false },
        },
        scales: {
          x: {
            grid: { display: false },
            border: { display: false },
            ticks: { maxTicksLimit: 8, maxRotation: 0 },
          },
          y: {
            beginAtZero: true,
            grid: { color: colors.border, drawTicks: false, lineWidth: 0.6 },
            border: { display: false },
            ticks: {
              maxTicksLimit: 4,
              padding: 8,
              callback: (value) => formatCompact(value),
            },
          },
        },
      },
    }),
  );

  const emiCanvas = document.querySelector("#emi-chart");
  const emiValues = data.emi_by_loan.values.map(Number);
  destroyChart("emi");
  if (hasChartData("emi", emiValues, emiCanvas)) {
    charts.set(
      "emi",
      new window.Chart(emiCanvas, {
        type: "bar",
        data: {
          labels: data.emi_by_loan.labels,
          datasets: [
            {
              label: "Scheduled EMI",
              data: emiValues,
              backgroundColor: emiValues.map(
                (_, index) => colors.tints[index % colors.tints.length],
              ),
              borderRadius: 8,
              borderSkipped: false,
              maxBarThickness: 24,
            },
          ],
        },
        options: {
          ...baseChartOptions(),
          indexAxis: "y",
          plugins: {
            ...baseChartOptions().plugins,
            legend: { display: false },
          },
          scales: {
            x: {
              beginAtZero: true,
              grid: { color: colors.border, drawTicks: false },
              border: { display: false },
              ticks: {
                maxTicksLimit: 4,
                callback: (value) => formatCompact(value),
              },
            },
            y: { grid: { display: false }, border: { display: false } },
          },
        },
      }),
    );
  }
}

function formatCompact(value) {
  return new Intl.NumberFormat(undefined, {
    style: "currency",
    currency,
    notation: "compact",
    maximumFractionDigits: 1,
  }).format(value);
}

function localDateValue() {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}

async function loadDashboard() {
  const month = monthPicker.value;
  metricGrid.classList.add("is-loading");
  chartGrid.classList.add("is-loading");
  metricGrid.setAttribute("aria-busy", "true");
  chartGrid.setAttribute("aria-busy", "true");
  dashboardError.hidden = true;
  try {
    if (month <= localDateValue().slice(0, 7)) {
      await requestJson(`/api/recurring/generate?month=${month}`, {
        method: "POST",
      });
    }
    const summary = await requestJson(
      `/api/dashboard?month=${encodeURIComponent(month)}`,
    );
    renderMetrics(summary.totals);
    renderHealth(summary.health);
    renderCharts(summary.charts);
  } catch (error) {
    dashboardError.textContent = error.message;
    dashboardError.hidden = false;
  } finally {
    metricGrid.classList.remove("is-loading");
    chartGrid.classList.remove("is-loading");
    metricGrid.setAttribute("aria-busy", "false");
    chartGrid.setAttribute("aria-busy", "false");
  }
}

function setPage(page) {
  document.querySelectorAll("[data-page-view]").forEach((view) => {
    view.hidden = view.dataset.pageView !== page;
  });
  document.querySelector("#page-breadcrumb").textContent =
    pageNames[page] || pageNames.dashboard;
  document.querySelectorAll("[data-page]").forEach((button) => {
    button.classList.toggle("active", button.dataset.page === page);
  });
  if (page === "dashboard") {
    loadDashboard();
  } else {
    initializePage(page, {
      requestJson,
      formatCurrency,
      refreshDashboard: loadDashboard,
      setTheme,
      updateProfile,
      updateCurrency(value) {
        currency = value;
      },
      onSignedOut: showSignIn,
    });
  }
}

async function showExpenseSheet() {
  expenseError.hidden = true;
  expenseForm.reset();
  document.querySelector("#expense-date").value = localDateValue();
  document.querySelector("#expense-category-id").value = "";
  try {
    const result = await requestJson("/api/categories");
    const chips = document.querySelector("#category-chips");
    chips.replaceChildren();
    result.categories
      .filter((category) => category.type !== "income")
      .forEach((category) => {
        const chip = document.createElement("button");
        chip.type = "button";
        chip.className = "category-chip";
        chip.textContent = category.name;
        chip.addEventListener("click", () => {
          chips
            .querySelectorAll(".category-chip")
            .forEach((item) => item.classList.remove("selected"));
          chip.classList.add("selected");
          document.querySelector("#expense-category-id").value = category.id;
        });
        chips.append(chip);
      });
    if (!result.categories.length) {
      const empty = document.createElement("p");
      empty.className = "section-copy";
      empty.textContent = "You can save this expense without a category.";
      chips.append(empty);
    }
  } catch (error) {
    expenseError.textContent = error.message;
    expenseError.hidden = false;
  }
  expenseDialog.showModal();
  document.querySelector("#expense-amount").focus();
}

async function initialize() {
  const now = new Date();
  monthPicker.value = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
  setupMonthPicker();
  calendarYear = now.getFullYear();
  document.querySelector("#today-label").textContent = now
    .toLocaleDateString(undefined, { month: "long", year: "numeric" })
    .toUpperCase();
  window.lucide?.createIcons();

  try {
    await refreshCsrfToken();
    if (passwordResetToken) {
      appShell.hidden = true;
      authScreen.hidden = false;
      setAuthMode("reset");
      document.querySelector("#auth-password").focus();
      return;
    }
    const result = await requestJson("/api/auth/me");
    if (result.user) {
      showAuthenticated(result.user);
    } else {
      showSignIn();
    }
  } catch (error) {
    showSignIn();
    authError.textContent = error.message;
    authError.hidden = false;
  }
}

authForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  authError.hidden = true;
  document.querySelector("#auth-success").hidden = true;
  if (authMode === "forgot") {
    const email = document.querySelector("#auth-email").value.trim();
    try {
      const result = await postAuthJson("/api/auth/password-reset", { email });
      document.querySelector("#auth-success").textContent = result.message;
      document.querySelector("#auth-success").hidden = false;
    } catch (error) {
      authError.textContent = error.message;
      authError.hidden = false;
    }
    return;
  }
  if (authMode === "reset") {
    const password = document.querySelector("#auth-password").value;
    const confirmation = document.querySelector("#auth-confirm-password").value;
    if (password !== confirmation) {
      authError.textContent = "The passwords do not match.";
      authError.hidden = false;
      return;
    }
    try {
      const result = await postAuthJson("/api/auth/password-reset/confirm", {
        token: passwordResetToken,
        password,
      });
      passwordResetToken = "";
      history.replaceState(null, "", `${location.pathname}${location.search}`);
      setAuthMode("login");
      document.querySelector("#auth-success").textContent = result.message;
      document.querySelector("#auth-success").hidden = false;
      document.querySelector("#auth-identity").focus();
    } catch (error) {
      authError.textContent = error.message;
      authError.hidden = false;
    }
    return;
  }
  const identity = document.querySelector("#auth-identity").value.trim();
  const password = document.querySelector("#auth-password").value;
  const payload =
    authMode === "register"
      ? {
          username: identity,
          email: document.querySelector("#auth-email").value.trim(),
          password,
        }
      : { identity, password };
  try {
    const result = await postAuthJson(`/api/auth/${authMode}`, payload);
    showAuthenticated(result.user);
  } catch (error) {
    authError.textContent = error.message;
    authError.hidden = false;
  }
});

const accountMenu = document.querySelector("#account-menu");
const accountMenuTriggers = [
  document.querySelector("#sidebar-account-button"),
  document.querySelector("#topbar-avatar"),
  document.querySelector("#mobile-account-button"),
];
let accountMenuOpener = null;

function closeAccountMenu() {
  accountMenu.hidden = true;
  accountMenuTriggers.forEach((trigger) =>
    trigger.setAttribute("aria-expanded", "false"),
  );
}

accountMenuTriggers.forEach((trigger) => {
  trigger.addEventListener("click", () => {
    const opening = accountMenu.hidden;
    closeAccountMenu();
    if (opening) {
      accountMenu.hidden = false;
      accountMenuOpener = trigger;
      trigger.setAttribute("aria-expanded", "true");
    }
  });
});

document.querySelector("#account-settings-button").addEventListener("click", () => {
  closeAccountMenu();
  setPage("settings");
});

document.querySelector("#switch-account-button").addEventListener("click", async () => {
  try {
    await postAuthJson("/api/auth/logout");
    closeAccountMenu();
    showSignIn();
    document.querySelector("#auth-identity").value = "";
    document.querySelector("#auth-title").textContent = "Sign in to another account.";
    document.querySelector("#auth-copy").textContent =
      "Enter the username or email for the account you want to use.";
  } catch (error) {
    dashboardError.textContent = error.message;
    dashboardError.hidden = false;
  }
});

document.addEventListener("click", (event) => {
  if (
    !accountMenu.hidden &&
    !accountMenu.contains(event.target) &&
    !accountMenuTriggers.some((trigger) => trigger.contains(event.target))
  ) {
    closeAccountMenu();
  }
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !accountMenu.hidden) {
    closeAccountMenu();
    accountMenuOpener?.focus();
    accountMenuOpener = null;
  }
});

document.querySelectorAll("[data-page]").forEach((button) => {
  button.addEventListener("click", () => setPage(button.dataset.page));
});

document.querySelector("#month-picker").addEventListener("change", loadDashboard);

document.querySelector("#theme-toggle").addEventListener("click", async () => {
  const nextTheme =
    document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  setTheme(nextTheme);
  try {
    await requestJson("/api/settings", {
      method: "PATCH",
      body: JSON.stringify({ theme: nextTheme }),
    });
    loadDashboard();
  } catch (error) {
    dashboardError.textContent = error.message;
    dashboardError.hidden = false;
  }
});

document
  .querySelector("#add-expense-button")
  .addEventListener("click", showExpenseSheet);
document.querySelectorAll("[data-open-expense]").forEach((button) => {
  button.addEventListener("click", showExpenseSheet);
});
document.querySelector("#close-expense").addEventListener("click", () => {
  expenseDialog.close();
});
expenseDialog.addEventListener("click", (event) => {
  if (event.target === expenseDialog) expenseDialog.close();
});

expenseForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  expenseError.hidden = true;
  const payload = {
    type: "expense",
    description: document.querySelector("#expense-description").value.trim(),
    amount: document.querySelector("#expense-amount").value,
    date: document.querySelector("#expense-date").value,
    category_id: document.querySelector("#expense-category-id").value || null,
  };
  try {
    await requestJson("/api/transactions", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    expenseDialog.close();
    await loadDashboard();
  } catch (error) {
    expenseError.textContent = error.message;
    expenseError.hidden = false;
  }
});

initialize();
setupPwaInstall();
