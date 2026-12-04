"use strict";

const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const html = fs.readFileSync(path.join(__dirname, "dashboard/index.html"), "utf8");
const script = fs.readFileSync(path.join(__dirname, "dashboard/dashboard.js"), "utf8");

function backend(request) {
  return JSON.parse(execFileSync(process.env.PYTHON || "python3", ["dashboard.py", "--native-request"], {
    cwd: __dirname, encoding: "utf8", input: JSON.stringify(request),
  }));
}

function element() {
  const attributes = new Map();
  const classes = new Set();
  return {
    children: [], dataset: {}, listeners: new Map(), classList: { toggle() {}, add: (value) => classes.add(value), contains: (value) => classes.has(value) },
    setAttribute(name, value) { attributes.set(name, value); },
    removeAttribute(name) { attributes.delete(name); },
    getAttribute(name) { return attributes.get(name); },
    append(child) { this.children.push(child); },
    insertCell() { const cell = element(); this.append(cell); return cell; },
    insertRow() { return this.insertCell(); },
    replaceChildren(...children) { this.children = children; },
    addEventListener(name, callback) { this.listeners.set(name, callback); },
  };
}

function mount(send) {
  const nodes = Object.fromEntries([...html.matchAll(/id="([^"]+)"/g)].map(([, id]) => [id, { ...element(), id }]));
  const fields = Object.fromEntries([...html.matchAll(/name="([a-z_]+)" type="number"([^>]*)>/g)].map(([, name, attributes]) => [name, {
    ...element(), after() {}, value: "", required: attributes.includes("required"),
  }]));
  const form = nodes.inputs;
  form.inert = true;
  form.elements = { namedItem: (name) => fields[name] };
  form.querySelectorAll = () => Object.values(fields).filter((field) => field.getAttribute("aria-invalid"));
  form.querySelector = () => null;
  const timers = new Map();
  vm.runInNewContext(script, {
    window: { webkit: { messageHandlers: { dashboard: { postMessage: send } } } },
    document: { getElementById: (id) => nodes[id], createElement: element },
    FormData: class {
      *[Symbol.iterator]() {
        for (const [name, input] of Object.entries(fields)) yield [name, input.value];
      }
    },
    AbortController,
    setTimeout(callback) { const key = Symbol(); timers.set(key, callback); return key; },
    clearTimeout(key) { timers.delete(key); },
  });
  const flush = async () => {
    await new Promise(setImmediate);
    while (timers.size) {
      const current = [...timers.values()];
      timers.clear();
      for (const callback of current) callback();
      await new Promise(setImmediate);
    }
  };
  return {
    form, fields, nodes, flush,
    input(name, value) {
      fields[name].value = value;
      form.listeners.get("input")();
    },
  };
}

test("keeps the form locked until defaults load and never displays stale results", async () => {
  let loadDefaults;
  const waitingDefaults = new Promise((resolve) => { loadDefaults = resolve; });
  const pending = [];
  const ui = mount((request) => request.path === "/api/defaults"
    ? waitingDefaults
    : new Promise((resolve) => pending.push(() => resolve(backend(request)))));
  assert.equal(ui.form.inert, true);

  loadDefaults(backend({ path: "/api/defaults" }));
  await ui.flush();
  assert.equal(ui.form.inert, false);
  assert.equal(pending.length, 1);
  pending.shift()();
  await ui.flush();
  assert.equal(ui.nodes["result-content"].hidden, false);
  assert.match(ui.nodes["results-body"].children[2].children[2].textContent, /-5\.17/);

  ui.input("target_income", "11");
  await ui.flush();
  ui.input("target_income", "20");
  await ui.flush();
  assert.equal(ui.nodes["result-content"].hidden, true);
  assert.match(ui.nodes.status.textContent, /Recalculating/);
  assert.equal(pending.length, 1);
  pending.shift()();
  await ui.flush();
  assert.equal(ui.nodes["result-content"].hidden, true);
  assert.equal(pending.length, 1);
  pending.shift()();
  await ui.flush();
  assert.equal(ui.nodes["result-content"].hidden, false);
  assert.match(ui.nodes["results-body"].children[0].children[1].textContent, /2\.20/);
});

test("shows the exact invalid mix without losing reference cases", async () => {
  const ui = mount(async (request) => backend(request));
  await ui.flush();
  assert.equal(ui.nodes.export.disabled, false);
  assert.equal(ui.nodes.sensitivity.hidden, false);
  assert.match(ui.nodes["rate-threshold"].textContent, /2\.50/);

  ui.input("cash", "0.001");
  await ui.flush();
  assert.equal(ui.nodes["result-content"].hidden, false);
  assert.equal(ui.nodes.export.disabled, true);
  assert.equal(ui.nodes.sensitivity.hidden, true);
  assert.match(ui.nodes["mix-total"].textContent, /100\.001/);
  assert.equal(ui.fields.cash.getAttribute("aria-describedby"), "mix-error");
  assert.match(ui.nodes["results-body"].children[0].children[1].textContent, /2\.00/);
  assert.equal(ui.nodes["results-body"].children[0].children[3].textContent, "—");
});

test("renders goodwill and EPS costs and rejects negative goodwill", async () => {
  const ui = mount(async (request) => backend(request));
  await ui.flush();
  assert.equal(ui.nodes.allocation.hidden, true);
  assert.match(ui.nodes["results-body"].children[0].children[3].textContent, /1\.94/);

  for (const [field, value] of Object.entries({
    book_net_assets: "120", asset_step_up: "40", asset_life: "5", debt_fee_rate: "2", debt_term: "4",
  })) ui.input(field, value);
  await ui.flush();
  assert.equal(ui.nodes.allocation.hidden, false);
  assert.equal(ui.nodes["allocation-body"].children[5].children[1].textContent, "€48.00m");
  const amortization = ui.nodes["bridge-body"].children.find((row) =>
    row.children[0].textContent === "Financing fee amortization after tax");
  assert.match(amortization.children[3].textContent, /-€0\.01/);

  ui.input("book_net_assets", "195");
  await ui.flush();
  assert.equal(ui.nodes["result-content"].hidden, true);
  assert.match(ui.nodes.status.textContent, /negative goodwill/);
  assert.equal(ui.fields.book_net_assets.getAttribute("aria-invalid"), "true");
});

test("renders both sensitivity grids and highlights the stock synergy base case", async () => {
  const ui = mount(async (request) => backend(request));
  await ui.flush();
  assert.equal(ui.nodes.sensitivity.hidden, false);
  assert.equal(ui.nodes["stock-synergy-sensitivity"].hidden, false);
  const rows = () => ui.nodes["stock-synergy-table"].children[1].children;
  let base = rows()[2].children[3];
  assert.equal(base.textContent, "€1.94");
  assert.equal(base.children[0].textContent, "-2.78%");
  assert.equal(base.children[1].textContent, "Base case");
  assert.equal(base.dataset.status, "dilutive");
  assert.equal(base.classList.contains("base-case"), true);
  assert.equal(rows()[4].children[1].dataset.status, "accretive");

  ui.input("buyer_income", "0");
  await ui.flush();
  base = rows()[2].children[3];
  assert.equal(base.children[0].textContent, "+€0.09");
  assert.match(ui.nodes["stock-synergy-note"].textContent, /euros per share/);

  ui.input("cash", "1");
  await ui.flush();
  assert.equal(ui.nodes["stock-synergy-sensitivity"].hidden, true);
});

test("renders credit metrics, warnings, and undefined ratios", async () => {
  const ui = mount(async (request) => backend(request));
  await ui.flush();
  assert.equal(ui.nodes["credit-results"].hidden, true);

  for (const [field, value] of Object.entries({
    cash: "20", debt: "30", synergies: "5", debt_fee_rate: "2", debt_term: "4",
    buyer_net_debt: "150", target_net_debt: "50", buyer_ebitda: "40", target_ebitda: "10",
    buyer_interest: "22", target_interest: "5",
  })) ui.input(field, value);
  await ui.flush();
  assert.equal(ui.nodes["credit-results"].hidden, false);
  const cell = (row) => ui.nodes["credit-body"].children[row].children[3];
  assert.equal(cell(3).textContent, "5.48×");
  assert.equal(cell(4).textContent, "1.79×");
  assert.match(cell(5).textContent, /High net leverage.*Low interest coverage/);
  assert.equal(cell(5).classList.contains("credit-warning"), true);

  ui.input("buyer_ebitda", "-20");
  await ui.flush();
  assert.equal(cell(3).textContent, "—");
  assert.match(cell(5).textContent, /zero or negative/);
});

test("shows balanced sources and uses including fees and clears the invalid custom mix", async () => {
  const ui = mount(async (request) => backend(request));
  await ui.flush();
  const cell = (table, row) => ui.nodes[table].children[row].children[3];
  assert.equal(cell("sources-body", 4).textContent, "€200.00m");
  assert.equal(cell("uses-body", 2).textContent, "€200.00m");

  for (const [field, value] of Object.entries({
    cash: "20", debt: "30", debt_fee_rate: "2", debt_term: "4", buyer_income: "-100",
  })) ui.input(field, value);
  await ui.flush();
  assert.equal(cell("sources-body", 1).textContent, "€1.20m");
  assert.equal(cell("sources-body", 4).textContent, "€201.20m");
  assert.equal(cell("uses-body", 2).textContent, "€201.20m");
  assert.equal(cell("uses-body", 3).textContent, "Balanced");

  ui.input("debt", "31");
  await ui.flush();
  assert.equal(cell("uses-body", 2).textContent, "—");
  assert.equal(ui.nodes["uses-body"].children[2].children[1].textContent, "€204.00m");
});
