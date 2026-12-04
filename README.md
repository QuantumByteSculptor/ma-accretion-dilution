# M&A Accretion / Dilution

A local simulator that compares how acquisition financing affects the acquirer’s earnings per share (EPS) for the same target at the same offer price. Compare 100% debt, 100% stock, and a custom mix of cash, debt, and stock.

![M&A dashboard showing EPS across financing scenarios, purchase price allocation, credit metrics, funding totals, and stock and synergy sensitivity](docs/dashboard.png)

## Run the dashboard

### macOS app

From the project directory, build the app with Apple’s command-line developer tools.

```bash
bash macos/build.sh
```

Open **M&A Simulator.app** from the project directory. It opens the dashboard in its own window and uses Python 3.9 or later installed on the Mac. The build targets the current Mac architecture and macOS 13 or later. Run the build command again after changing the dashboard to refresh the copy bundled in the app.

### Browser

From the project directory with Python 3.9 or later installed, run the local server.

```bash
python3 dashboard.py
```

Open [the local dashboard](http://127.0.0.1:8000). Results update as you edit the assumptions. Use **Reset example** to restore the starting values. The server uses only the Python standard library. To change the port, run `python3 dashboard.py --port 8001`.

Enter annual net income and synergies in millions of euros, the offer price for the target’s equity in millions of euros, shares outstanding in millions, and the share price in euros per share. Enter the debt rate and synergies before tax. The after-tax yield on cash defaults to 0%. The three financing shares must add up to exactly 100%. The 100% debt and 100% stock reference scenarios stay visible if the custom mix is incomplete or invalid.

> **Cash assumption.** The default 0% after-tax cash yield assigns zero opportunity cost to cash used for the acquisition. With the €200m control offer paid entirely from existing cash, the target's €10m of annual earnings raises EPS from €2.00 to €2.20 (+10.00%). If the same cash would otherwise earn 2% after tax, the €4m of annual income forgone lowers pro forma EPS to €2.12 (+6.00%). Enter the after-tax yield the cash would earn if retained to reflect that cost.

## Run the CLI

```bash
python3 dashboard.py --cli
python3 dashboard.py --cli --input assumptions.json
python3 dashboard.py --cli --input assumptions.json --format csv > ma-simulation.csv
```

The optional JSON file replaces individual defaults. For example, `{"book_net_assets": 120, "asset_step_up": 40, "asset_life": 5, "debt_fee_rate": 2, "debt_term": 4}` enables purchase accounting and financing fees. Use `--input -` for standard input or `--format json` for structured results. The table and CSV formats use the same report.

## Read and export the results

- The **EPS bridge** breaks down the change in EPS into target net income, after-tax interest, the opportunity cost of cash, incremental asset amortization, financing fee amortization, synergies, and the effect of new shares. Contributions are shown in euros per share and rounded for display.
- **Custom mix sensitivity** varies the offer price by up to 20% in 10% increments and the pre-tax debt rate by up to two percentage points in one-point increments around the base case. The dashboard shows the EPS-neutral offer price or debt rate, holding the other input constant. The grid switches to euros per share when standalone EPS is zero.
- **Stock share and synergy sensitivity** shows post-deal EPS and the change in each cell. It varies stock funding by up to 50 percentage points in 25-point steps (bounded by 0% and 100%) and pre-tax annual synergies by up to €10m in €5m steps around the custom case. The remaining share preserves the custom cash-to-debt ratio. From a 100% stock starting mix, the entire residual is debt. The offer price and debt rate stay fixed. When standalone EPS is zero, the grid reports the change in euros per share.
- **Pro forma credit metrics** compare net leverage and cash interest coverage across all financing scenarios. Leverage above 4.0× and coverage below 2.0× trigger warnings. These are illustrative screening thresholds. The warnings have no effect on EPS or deal funding.
- **Sources & Uses** reconciles funding at closing for each financing scenario. New debt, newly issued stock at the offer value, and existing cash cover the equity purchase price and any upfront financing fees. The fees are separately funded from existing cash. Retained target debt enters the credit metrics without creating a closing use. The reconciliation uses unrounded amounts and stops the calculation if sources and uses differ.
- **Download CSV** exports the assumptions, units, three scenarios, EPS bridge, purchase price allocation, both sensitivity tables, credit metrics, and Sources & Uses. The file uses UTF-8 with a byte order mark, comma separators, and decimal points. Export requires a valid custom mix.

## Full-year calculation

- **Standalone EPS** = acquirer net income ÷ existing shares.
- **New shares** = offer price × stock share of financing ÷ acquirer share price.
- **After-tax interest** = offer price × debt share × pre-tax debt rate × (1 − tax rate).
- **Cash opportunity cost** = (offer price × cash share + upfront financing fees paid from cash) × after-tax cash yield.
- **Pro forma net income** = acquirer net income + target net income + after-tax synergies − after-tax interest − cash opportunity cost − incremental after-tax asset amortization − after-tax financing fee amortization.
- **Pro forma EPS** = pro forma net income ÷ (existing shares + new shares).
- **EPS change (%)** = (pro forma EPS − standalone EPS) ÷ absolute standalone EPS, expressed as a percentage. The percentage is undefined if standalone EPS is zero. Accretion or dilution is determined by the direction of the EPS change, including when standalone EPS is negative.
- **Total break-even synergies after tax** = max(0, standalone EPS × new shares + after-tax interest + cash opportunity cost + incremental after-tax asset amortization + after-tax financing fee amortization − target net income). Additional break-even synergies equal the remaining shortfall after applying the synergies entered, with a floor of zero.

Target earnings yield is target net income divided by the offer price. The EPS financing hurdle weights the recurring cost of debt (after-tax coupon and fee costs), the after-tax cash yield, and the acquirer earnings yield (standalone EPS ÷ share price) by their respective financing shares. The acquirer’s earnings yield can be negative when it reports a loss. The model assumes full interest deductibility and a full year of results. It excludes advisory, legal, and integration costs.

The pro forma EPS calculation follows the approach described by the Corporate Finance Institute. [How to Build a Merger Model, section 5](https://corporatefinanceinstitute.com/resources/financial-modeling/build-merger-model/)

### Purchase accounting and financing fees

- Leave target book net assets blank to skip allocation. Entering a value, including zero, enables it. The model accepts one aggregate identifiable asset uplift with straight-line amortization over its useful life. It assumes no tax-basis uplift and recognizes a deferred tax liability equal to the uplift × tax rate. The annual release of that liability offsets part of the amortization expense, giving after-tax amortization of uplift ÷ useful life × (1 − tax rate).
- Fair-value net identifiable assets equal book net assets + uplift − deferred tax liability. Goodwill equals the equity offer price − fair-value net identifiable assets. The model rejects negative goodwill and marks offers that imply negative goodwill as unavailable in the price sensitivity grid. It assumes no goodwill amortization or impairment.
- The upfront financing fee equals new debt × fee rate. The acquirer pays it from existing cash at closing. Annual financing fee amortization equals the fee ÷ debt term and is tax-deductible in the model. The same after-tax cash yield applies to cash used for the fee.

### Pro forma credit metrics

Enter both companies’ net debt, annual EBITDA, and annual pre-tax cash interest for a complete credit comparison. Enter a negative net debt value for net cash and zero for a zero balance. The offer price remains the equity consideration paid to target shareholders. The model retains the target’s net debt and existing interest expense and treats standalone net income as already reflecting each company’s existing interest.

- **Pro forma net debt** = acquirer net debt + target net debt + new debt + existing cash used for the offer and financing fees.
- **Pro forma EBITDA** = acquirer EBITDA + target EBITDA + annual pre-tax operating synergies entered.
- **Pro forma cash interest** = acquirer cash interest + target cash interest + annual coupon interest on new debt. It excludes fee amortization and foregone cash income.
- **Net leverage** = pro forma net debt ÷ pro forma EBITDA. **Interest coverage** = pro forma EBITDA ÷ pro forma cash interest. Missing inputs leave the dependent metrics unavailable. Zero cash interest means there is no cash interest to cover. Nonpositive EBITDA makes both ratios unavailable and triggers a warning.

## Control case

The acquirer earns €100m and has 50 million shares at €25 each, giving standalone EPS of €2.00. The target earns €10m and the equity offer price is €200m. A pre-tax debt rate of 6.25% and a 20% tax rate give an after-tax debt rate of 5%. The example enters no synergies.

| Scenario | New shares | Post-deal EPS | EPS change | After-tax synergies to restore €2.00 EPS |
| --- | ---: | ---: | ---: | ---: |
| 100% debt | 0 | €2.00 | 0.00% | €0m |
| 100% stock | 8 million | €1.90 | −5.17% | €6m |
| 50% debt / 50% stock | 4 million | €1.94 | −2.78% | €3m |

## Limitations and next steps

- **Transaction fees.** The model excludes advisory, legal, and integration costs. Add separate inputs for closing costs and recurring integration costs so readers can see their distinct cash flow and EPS effects.
- **Partial year.** The model assumes a full year of ownership, financing costs, synergies, and new shares. A closing date would allow post-close earnings and costs to be prorated and new shares to be weighted by time outstanding.

## Research note

[How Financing Changes Acquisition EPS (PDF)](research/ma-accretion-dilution.pdf) compares the financing scenarios, audits the results, and distinguishes standalone EPS neutrality from the debt–stock EPS crossover.

## Tests

```bash
python3 -m unittest -v
node --test test_dashboard_ui.js
```

The Node.js tests exercise the form in a simulated DOM using the same Python calculation engine. GitHub Actions runs both suites on every push and pull request.

## License

This project is released under the [MIT License](LICENSE).
