"use strict";

const byId = (id) => document.getElementById(id);
const form = byId("inputs");
const content = byId("result-content");
const statusMessage = byId("status");
const retryButton = byId("retry");
const exportButton = byId("export");
const mixError = byId("mix-error");
const nativeDashboard = window.webkit?.messageHandlers?.dashboard;

const number = new Intl.NumberFormat("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const shortNumber = new Intl.NumberFormat("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 6 });
const scientific = new Intl.NumberFormat("fr-FR", { notation: "scientific", maximumFractionDigits: 3 });
const scenarioNames = ["debt", "stock", "mix"];
const statusLabels = { accretive: "Accrétif", dilutive: "Dilutif", neutral: "Neutre" };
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
  return `${sign}${formatter.format(value)}\u00a0${unit}`;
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
    }
    return row;
  }));
}

function thresholdText(threshold, unit) {
  if (threshold.kind === "value") return format(threshold.value, unit, { precise: true });
  if (threshold.kind === "all") return "Toutes les valeurs admissibles";
  if (threshold.kind === "outside") return "Hors des bornes du modèle";
  return "Aucune valeur admissible";
}

function renderSensitivity(sensitivity, epsBefore) {
  byId("sensitivity").hidden = !sensitivity;
  if (!sensitivity) return;

  byId("price-threshold").textContent = thresholdText(sensitivity.price_threshold, "M€");
  byId("rate-threshold").textContent = thresholdText(sensitivity.rate_threshold, "%");
  const metric = epsBefore ? "Écart de BPA en %" : "Écart de BPA en €/action";
  const rateNote = sensitivity.rate_has_effect ? "" : " Le taux de dette est sans effet dans ce mix.";
  byId("sensitivity-note").textContent =
    `${metric}. Prix offert en colonnes, taux de dette avant impôt en lignes.${rateNote}`;

  const table = byId("sensitivity-table");
  const head = document.createElement("thead");
  const header = head.insertRow();
  header.append(heading("Taux / Prix", "col"));
  for (const price of sensitivity.prices) header.append(heading(format(price, "M€", { precise: true }), "col"));
  const body = document.createElement("tbody");

  sensitivity.rows.forEach((scenarios, rowIndex) => {
    const row = body.insertRow();
    row.append(heading(format(sensitivity.rates[rowIndex], "%", { precise: true }), "row"));
    scenarios.forEach((scenario, columnIndex) => {
      const cell = row.insertCell();
      const value = epsBefore ? scenario.change_pct : scenario.eps_change;
      cell.textContent = format(value, epsBefore ? "%" : "€", { signed: true });
      cell.dataset.status = scenario.status;
      if (rowIndex === sensitivity.base_rate_index && columnIndex === sensitivity.base_price_index) {
        cell.classList.add("base-case");
        const label = document.createElement("small");
        label.textContent = "Cas saisi";
        cell.append(label);
      }
    });
  });
  table.replaceChildren(head, body);
}

function renderMix(mix) {
  const total = mix.total === null ? "—" : `${mix.total.replace(".", ",")}\u00a0%`;
  byId("mix-total").textContent = total;
  if (!mix.error) return;
  let remaining = "";
  if (mix.remaining && mix.remaining !== "0") {
    const excess = mix.remaining.startsWith("-");
    const amount = mix.remaining.replace(/^-/, "").replace(".", ",");
    const label = excess ? "Excédent" : "Reste à répartir";
    remaining = ` ${label} : ${amount} pt.`;
  }
  markFields(mix.fields, mix.error + remaining, true);
}

function render(result) {
  clearFieldErrors();
  renderMix(result.mix);
  byId("eps-before").textContent = format(result.eps_before, "€");
  byId("target-yield").textContent = format(result.target_yield_pct, "%");
  byId("after-tax-synergies").textContent = format(result.synergies_after_tax, "M€");

  const signed = { signed: true };
  renderRows(byId("results-body"), result.scenarios, [
    ["BPA après opération", (s) => format(s.eps_after, "€"), "primary"],
    ["Écart de BPA (€/action)", (s) => format(s.eps_change, "€", signed), "status"],
    ["Écart de BPA (%)", (s) => format(s.change_pct, "%", signed), "status"],
    ["Effet sur le BPA", (s) => statusLabels[s.status], "status"],
    ["Seuil total de synergies nettes", (s) => format(s.breakeven_total, "M€")],
    ["Synergies nettes additionnelles", (s) => format(s.breakeven_additional, "M€")],
    ["Nouvelles actions", (s) => format(s.new_shares, "M")],
    ["Intérêts après impôt", (s) => format(s.interest_after_tax, "M€")],
    ["Coût de la trésorerie", (s) => format(s.cash_cost_after_tax, "M€")],
    ["Seuil de financement pour le BPA", (s) => format(s.financing_cost_pct, "%")],
  ]);
  renderRows(byId("bridge-body"), result.scenarios, [
    ["BPA initial", () => format(result.eps_before, "€")],
    ["Résultat de la cible", (s) => format(s.bridge.target, "€", signed)],
    ["Intérêts nets", (s) => format(s.bridge.interest, "€", signed)],
    ["Trésorerie utilisée", (s) => format(s.bridge.cash, "€", signed)],
    ["Synergies nettes", (s) => format(s.bridge.synergies, "€", signed)],
    ["Effet des nouvelles actions", (s) => format(s.bridge.dilution, "€", signed)],
    ["BPA après opération", (s) => format(s.eps_after, "€"), "primary"],
  ]);

  byId("zero-eps").hidden = result.eps_before !== 0;
  byId("unreachable").hidden = !Object.values(result.scenarios).some((s) => s.additional_synergies_unreachable);
  renderSensitivity(result.sensitivity, result.eps_before);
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
      showStatus(result.mix.error ? "Mix à corriger. Les deux scénarios de référence sont à jour." : "Résultats à jour.");
    }
  } catch {
    if (!signal.aborted) {
      showStatus("Le calcul a échoué. Les résultats précédents sont masqués.", { error: true, retry: true });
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
  const missing = Object.keys(inputs).find((key) => inputs[key] === "" && !mixFields.includes(key));
  if (missing) {
    const message = "Renseignez ce champ pour afficher la comparaison.";
    markFields([missing], message);
    showStatus(message, { error: true });
    content.removeAttribute("aria-busy");
    return;
  }

  showStatus("Recalcul en cours…");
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
      link.download = "simulation-ma.csv";
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }
    if (exportInputs === inputs && (!nativeDashboard || result)) showStatus("CSV exporté.");
  } catch {
    if (exportInputs === inputs) showStatus("Impossible d’exporter le CSV. Réessayez.", { error: true });
  } finally {
    exporting = false;
    updateExportButton();
  }
}

async function initialize() {
  showStatus("Chargement de l’exemple…");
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
    showStatus("Impossible de charger l’exemple.", { error: true, retry: true });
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
