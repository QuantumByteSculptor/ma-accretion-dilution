"use strict";

const byId = (id) => document.getElementById(id);
const form = byId("inputs");
const content = byId("result-content");
const statusMessage = byId("status");
const retryButton = byId("retry");
const exportButton = byId("export");
const mixError = byId("mix-error");
const nativeDashboard = window.webkit?.messageHandlers?.dashboard;

const number = new Intl.NumberFormat("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const shortNumber = new Intl.NumberFormat("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 6 });
const scientific = new Intl.NumberFormat("en-GB", { notation: "scientific", maximumFractionDigits: 3 });
const scenarioNames = ["debt", "stock", "mix"];
const statusLabels = { accretive: "Accretive", dilutive: "Dilutive", neutral: "Neutral" };
const mixFields = ["cash", "debt", "stock"];

let pendingRequest;
let debounceTimer;
let nativeAnalysis;
let exportInputs;
let exporting = false;

function format(value, unit, { signed = false, precise = false } = {}) {
  if (value === null) return "—";

  const formatter = value !== 0 && Math.abs(value) < (precise ? 0.0000005 : 0.005)
    ? scientific : precise ? shortNumber : number;
  const sign = signed && value > 0 ? "+" : "";
  const amount = formatter.format(Math.abs(value));
  const prefix = value < 0 ? "-" : sign;
  if (unit === "€" || unit === "€m") return `${prefix}€${amount}${unit === "€m" ? "m" : ""}`;
  return `${prefix}${amount}${unit}`;
}

function showStatus(message, { error = false, retry = false } = {}) {
  statusMessage.textContent = message;
  statusMessage.classList.toggle("error", error);
  retryButton.hidden = !retry;
}

function updateExportButton() {
  exportButton.disabled = !exportInputs || exporting;
}

function clearFieldErrors() {
  for (const field of form.querySelectorAll("[aria-invalid]")) {
    field.removeAttribute("aria-invalid");
    field.removeAttribute("aria-describedby");
  }
  form.querySelector("#field-error")?.remove();
  mixError.hidden = true;
}

function markFields(fields, message, group = false) {
  const inputs = fields.map((name) => form.elements.namedItem(name)).filter(Boolean);
  if (!inputs.length) return;
  const hint = group ? mixError : document.createElement("span");
  if (!group) {
    hint.id = "field-error";
    hint.className = "field-error";
    inputs[0].after(hint);
    const section = inputs[0].closest?.("details");
    if (section) section.open = true;
  }
  hint.textContent = message;
  hint.hidden = false;
  for (const input of inputs) {
    input.setAttribute("aria-invalid", "true");
    input.setAttribute("aria-describedby", hint.id);
  }
}

function heading(text, scope) {
  const cell = document.createElement("th");
  cell.scope = scope;
  cell.textContent = text;
  return cell;
}

function renderRows(body, scenarios, rows) {
  body.replaceChildren(...rows.map(([label, cellText, kind]) => {
    const row = document.createElement("tr");
    row.classList.toggle("primary", kind === "primary");
    row.append(heading(label, "row"));

    for (const name of scenarioNames) {
      const scenario = scenarios[name];
      const cell = row.insertCell();
      cell.textContent = scenario ? cellText(scenario) : "—";
      if (scenario && kind === "status") cell.dataset.status = scenario.status;
      if (scenario && kind === "warning" && scenario.warnings.length) cell.classList.add("credit-warning");
    }
    return row;
  }));
}

function thresholdText(threshold, unit) {
  if (threshold.kind === "value") return format(threshold.value, unit, { precise: true });
  if (threshold.kind === "all") return "All admissible values";
  if (threshold.kind === "outside") return "Outside model bounds";
  return "No admissible value";
}

function renderSensitivity(sensitivity, epsBefore) {
  byId("sensitivity").hidden = !sensitivity;
  if (!sensitivity) return;

  byId("price-threshold").textContent = thresholdText(sensitivity.price_threshold, "€m");
  byId("rate-threshold").textContent = thresholdText(sensitivity.rate_threshold, "%");
  const metric = epsBefore ? "Percentage change in EPS" : "EPS change in euros per share";
  const rateNote = sensitivity.rate_has_effect ? "" : " The debt rate has no effect on EPS for this mix.";
  byId("sensitivity-note").textContent =
    `${metric}. Columns show the offer price. Rows show the pre-tax debt rate.${rateNote}${sensitivity.rows.some((row) => row.includes(null))
      ? " Offers below fair-value net identifiable assets are unavailable." : ""}`;

  renderSensitivityTable(byId("sensitivity-table"), sensitivity.rows, {
    corner: "Rate / Price",
    columns: sensitivity.prices.map((price) => format(price, "€m", { precise: true })),
    rows: sensitivity.rates.map((rate) => format(rate, "%", { precise: true })),
    base: [sensitivity.base_rate_index, sensitivity.base_price_index],
    epsBefore,
  });
}

function renderStockSynergySensitivity(grid, epsBefore) {
  byId("stock-synergy-sensitivity").hidden = !grid;
  if (!grid) return;

  const cash = format(grid.residual_cash_pct, "%", { precise: true });
  const debt = format(grid.residual_debt_pct, "%", { precise: true });
  const change = epsBefore ? "percentage EPS change" : "EPS change in euros per share";
  byId("stock-synergy-note").textContent =
    `Each cell shows post-deal EPS and ${change}. Non-stock funding is ${cash} cash and ${debt} debt. Synergies are annual and before tax.`;
  renderSensitivityTable(byId("stock-synergy-table"), grid.rows, {
    corner: "Synergies / Stock",
    columns: grid.stock_shares.map((share) => format(share, "%", { precise: true })),
    rows: grid.synergy_levels.map((synergies) => format(synergies, "€m", { precise: true })),
    base: [grid.base_synergy_index, grid.base_stock_index],
    epsBefore,
    showEps: true,
  });
}

function renderSensitivityTable(table, scenariosByRow, { corner, columns, rows, base, epsBefore, showEps }) {
  const head = document.createElement("thead");
  const header = head.insertRow();
  header.append(heading(corner, "col"));
  for (const column of columns) header.append(heading(column, "col"));
  const body = document.createElement("tbody");

  scenariosByRow.forEach((scenarios, rowIndex) => {
    const row = body.insertRow();
    row.append(heading(rows[rowIndex], "row"));
    scenarios.forEach((scenario, columnIndex) => {
      const cell = row.insertCell();
      if (!scenario) {
        cell.textContent = "Unavailable";
        cell.title = "The offer is below fair-value net identifiable assets.";
        return;
      }
      const value = epsBefore ? scenario.change_pct : scenario.eps_change;
      const change = format(value, epsBefore ? "%" : "€", { signed: true });
      cell.dataset.status = scenario.status;
      if (showEps) {
        const eps = format(scenario.eps_after, "€");
        cell.textContent = eps;
        const detail = document.createElement("small");
        detail.className = "cell-change";
        detail.textContent = change;
        cell.append(detail);
        cell.setAttribute("aria-label", `${eps} EPS, ${change} change, ${statusLabels[scenario.status]}`);
      } else {
        cell.textContent = change;
      }
      if (rowIndex === base[0] && columnIndex === base[1]) {
        cell.classList.add("base-case");
        const label = document.createElement("small");
        label.textContent = "Base case";
        cell.append(label);
        if (showEps) cell.setAttribute("aria-label", `${cell.getAttribute("aria-label")}, base case`);
      }
    });
  });
  table.replaceChildren(head, body);
}

function renderAllocation(allocation) {
  byId("allocation").hidden = !allocation;
  if (!allocation) return;

  const rows = [
    ["Equity offer price", allocation.identifiable_net_assets + allocation.goodwill],
    ["Target book net assets", allocation.book_net_assets],
    ["Identifiable asset fair-value uplift", allocation.asset_step_up],
    ["Deferred tax liability", -allocation.deferred_tax_liability],
    ["Fair-value net identifiable assets", allocation.identifiable_net_assets],
    ["Residual goodwill", allocation.goodwill],
    ["Annual asset amortization before tax", allocation.annual_amortization],
  ];
  byId("allocation-body").replaceChildren(...rows.map(([label, amount]) => {
    const row = document.createElement("tr");
    row.append(heading(label, "row"));
    row.insertCell().textContent = format(amount, "€m");
    row.classList.toggle("primary", label === "Residual goodwill");
    return row;
  }));
}

function renderCredit(credit) {
  const hasCredit = Object.keys(credit).length > 0;
  byId("credit-results").hidden = !hasCredit;
  byId("credit-empty").hidden = hasCredit;
  if (!hasCredit) return;
  renderRows(byId("credit-body"), credit, [
    ["Pro forma net debt", (s) => format(s.net_debt, "€m")],
    ["Pro forma EBITDA", (s) => format(s.ebitda, "€m")],
    ["Pro forma cash interest", (s) => format(s.interest, "€m")],
    ["Net debt / EBITDA", (s) => format(s.leverage, "×"), "primary"],
    ["Interest coverage", (s) => s.ebitda > 0 && s.interest === 0 ? "No cash interest" : format(s.coverage, "×")],
    ["Credit warnings", (s) => s.warnings.join(" ") || "—", "warning"],
  ]);
}

function renderFunding(funding) {
  renderRows(byId("sources-body"), funding, [
    ["Cash used for equity purchase", (s) => format(s.cash_for_offer, "€m")],
    ["Cash used for financing fees", (s) => format(s.cash_for_fees, "€m")],
    ["New debt proceeds", (s) => format(s.new_debt, "€m")],
    ["New stock issued (offer value)", (s) => format(s.stock_issued, "€m")],
    ["Total sources", (s) => format(s.total_sources, "€m"), "primary"],
  ]);
  renderRows(byId("uses-body"), funding, [
    ["Equity purchase consideration", (s) => format(s.equity_consideration, "€m")],
    ["Upfront financing fees", (s) => format(s.financing_fees, "€m")],
    ["Total uses", (s) => format(s.total_uses, "€m"), "primary"],
    ["Funding check", () => "Balanced"],
  ]);
}

function renderMix(mix) {
  const total = mix.total === null ? "—" : `${mix.total}%`;
  byId("mix-total").textContent = total;
  if (!mix.error) return;
  let remaining = "";
  if (mix.remaining && mix.remaining !== "0") {
    const excess = mix.remaining.startsWith("-");
    const amount = mix.remaining.replace(/^-/, "");
    const label = excess ? "Over by" : "Unallocated";
    remaining = ` ${label} ${amount} pp.`;
  }
  markFields(mix.fields, mix.error + remaining, true);
}

function render(result) {
  clearFieldErrors();
  renderMix(result.mix);
  byId("eps-before").textContent = format(result.eps_before, "€");
  byId("target-yield").textContent = format(result.target_yield_pct, "%");
  byId("after-tax-synergies").textContent = format(result.synergies_after_tax, "€m");

  const signed = { signed: true };
  renderRows(byId("results-body"), result.scenarios, [
    ["Post-deal EPS", (s) => format(s.eps_after, "€"), "primary"],
    ["EPS change (€ per share)", (s) => format(s.eps_change, "€", signed), "status"],
    ["EPS change (%)", (s) => format(s.change_pct, "%", signed), "status"],
    ["EPS impact", (s) => statusLabels[s.status], "status"],
    ["Total break-even synergies after tax", (s) => format(s.breakeven_total, "€m")],
    ["Additional synergies after tax", (s) => format(s.breakeven_additional, "€m")],
    ["New shares issued", (s) => format(s.new_shares, "m")],
    ["After-tax interest", (s) => format(s.interest_after_tax, "€m")],
    ["Cash opportunity cost", (s) => format(s.cash_cost_after_tax, "€m")],
    ["Incremental asset amortization after tax", (s) => format(s.asset_amortization_after_tax, "€m")],
    ["Upfront financing fee", (s) => format(s.financing_fee, "€m")],
    ["Financing fee amortization after tax", (s) => format(s.fee_amortization_after_tax, "€m")],
    ["EPS financing hurdle", (s) => format(s.financing_cost_pct, "%")],
  ]);
  renderRows(byId("bridge-body"), result.scenarios, [
    ["Standalone EPS", () => format(result.eps_before, "€")],
    ["Target net income", (s) => format(s.bridge.target, "€", signed)],
    ["After-tax interest", (s) => format(s.bridge.interest, "€", signed)],
    ["Cash opportunity cost", (s) => format(s.bridge.cash, "€", signed)],
    ["After-tax synergies", (s) => format(s.bridge.synergies, "€", signed)],
    ["Incremental asset amortization after tax", (s) => format(s.bridge.asset_amortization, "€", signed)],
    ["Financing fee amortization after tax", (s) => format(s.bridge.financing_fee_amortization, "€", signed)],
    ["Impact of new shares", (s) => format(s.bridge.dilution, "€", signed)],
    ["Post-deal EPS", (s) => format(s.eps_after, "€"), "primary"],
  ]);

  byId("zero-eps").hidden = result.eps_before !== 0;
  byId("unreachable").hidden = !Object.values(result.scenarios).some((s) => s.additional_synergies_unreachable);
  renderAllocation(result.allocation);
  renderCredit(result.credit);
  renderFunding(result.sources_and_uses);
  renderSensitivity(result.sensitivity, result.eps_before);
  renderStockSynergySensitivity(result.stock_synergy_sensitivity, result.eps_before);
  content.hidden = false;
}

async function request(path, inputs, signal) {
  if (nativeDashboard) return nativeDashboard.postMessage({ path, ...(inputs && { inputs }) });

  const options = inputs && {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(inputs),
    signal,
  };
  const response = await fetch(path, options);
  const data = await response.json();
  return response.ok ? { result: data } : data;
}

async function requestAnalysis(inputs, signal) {
  if (!nativeDashboard) return request("/api/analyze", inputs, signal);

  while (nativeAnalysis) {
    // Let the running calculation finish and only start the latest pending request.
    await nativeAnalysis.catch(() => {});
    if (signal.aborted) return {};
  }
  nativeAnalysis = request("/api/analyze", inputs, signal);
  try {
    return await nativeAnalysis;
  } finally {
    nativeAnalysis = undefined;
  }
}

async function requestComparison(inputs, signal) {
  try {
    const { result, error, fields = [] } = await requestAnalysis(inputs, signal);
    if (signal.aborted) return;
    if (error) {
      content.hidden = true;
      markFields(fields, error);
      showStatus(error, { error: true });
    } else {
      render(result);
      exportInputs = result.mix.error ? undefined : inputs;
      showStatus(result.mix.error ? "Check the financing mix. Both reference scenarios are up to date." : "Results up to date.");
    }
  } catch {
    if (!signal.aborted) {
      showStatus("The calculation failed. Try again.", { error: true, retry: true });
    }
  } finally {
    if (!signal.aborted) {
      content.removeAttribute("aria-busy");
      updateExportButton();
    }
  }
}

function update(delay) {
  clearTimeout(debounceTimer);
  pendingRequest?.abort();
  clearFieldErrors();
  exportInputs = undefined;
  updateExportButton();
  content.hidden = true;
  byId("mix-total").textContent = "—";

  const inputs = Object.fromEntries(new FormData(form));
  const missing = Object.keys(inputs).find((key) =>
    inputs[key] === "" && form.elements.namedItem(key).required && !mixFields.includes(key));
  if (missing) {
    const message = "Enter a value to see the comparison.";
    markFields([missing], message);
    showStatus(message, { error: true });
    content.removeAttribute("aria-busy");
    return;
  }

  showStatus("Recalculating…");
  content.setAttribute("aria-busy", "true");
  const controller = new AbortController();
  pendingRequest = controller;
  debounceTimer = setTimeout(() => requestComparison(inputs, controller.signal), delay);
}

async function exportResults() {
  if (!exportInputs || exporting) return;
  const inputs = exportInputs;
  exporting = true;
  updateExportButton();
  try {
    const { result, error } = await request("/api/export", inputs);
    if (error) throw new Error(error);
    if (!nativeDashboard) {
      const url = URL.createObjectURL(new Blob([result], { type: "text/csv;charset=utf-8" }));
      const link = document.createElement("a");
      link.href = url;
      link.download = "ma-simulation.csv";
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }
    if (exportInputs === inputs && (!nativeDashboard || result)) showStatus("CSV exported.");
  } catch {
    if (exportInputs === inputs) showStatus("Could not export the CSV. Try again.", { error: true });
  } finally {
    exporting = false;
    updateExportButton();
  }
}

async function initialize() {
  showStatus("Loading example…");
  try {
    const { result } = await request("/api/defaults");
    if (!result) throw new Error();
    for (const [name, value] of Object.entries(result)) {
      const input = form.elements.namedItem(name);
      input.defaultValue = value;
      input.value = value;
    }
    form.inert = false;
    update(0);
  } catch {
    showStatus("Could not load the example.", { error: true, retry: true });
  }
}

form.addEventListener("input", () => update(150));
form.addEventListener("submit", (event) => {
  event.preventDefault();
  update(0);
});
form.addEventListener("reset", () => setTimeout(() => update(0), 0));
retryButton.addEventListener("click", () => form.inert ? initialize() : update(0));
exportButton.addEventListener("click", exportResults);
initialize();
