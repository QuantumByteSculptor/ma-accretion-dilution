"""Build the two-page research note from independently verified model results."""

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import Rectangle

from paper_style import ResearchPaper
from replicate import CASE, SEED, TRIALS, study


OUTPUT = Path(__file__).with_name("ma-accretion-dilution.pdf")
REPO = "https://github.com/QuantumByteSculptor/ma-accretion-dilution"
CFI = "https://corporatefinanceinstitute.com/resources/financial-modeling/build-merger-model/"
JFQA = (
    "https://www.cambridge.org/core/journals/journal-of-financial-and-quantitative-analysis/"
    "article/abs/eps-sensitivity-and-mergers/4D0EE0D1BB1B4DA2DE42EAC14DC92F50"
)
TITLE = "How Financing Changes Acquisition EPS"


def signed(value):
    return f"{float(value):+.2f}%".replace("-", "−")


def plot_stock_bridge(worked, path):
    stock = worked["scenarios"]["stock"]
    start = worked["eps_before"]
    target = stock.bridge["target"]
    dilution = stock.bridge["dilution"]
    levels = [float(value) for value in (start, start + target, stock.eps_after)]
    assert start + target + dilution == stock.eps_after

    with plt.rc_context({"font.family": "STIXGeneral", "font.size": 11.5}):
        figure, axis = plt.subplots(figsize=(8, 1.35), layout="constrained")
        axis.spines[["top", "right", "bottom"]].set_visible(False)
        axis.grid(axis="y", color="#ededed", linewidth=.7)
        axis.set_axisbelow(True)

        width = .44
        for index, value in ((0, levels[0]), (3, levels[2])):
            axis.hlines(value, index - width / 2, index + width / 2, color="#181818", linewidth=1.5)
            axis.annotate(f"€{value:.4f}", (index, value), xytext=(0, 4), textcoords="offset points",
                          ha="center", va="bottom")
        for index, delta in ((1, target), (2, dilution)):
            previous, following = levels[index - 1:index + 1]
            axis.bar(index, abs(float(delta)), bottom=min(previous, following), width=width,
                     facecolor="#e8e8e8" if delta > 0 else "#b1b1b1",
                     edgecolor="#333", linewidth=.8)
            sign = "+" if delta > 0 else "−"
            axis.text(index, (previous + following) / 2, f"{sign}€{abs(float(delta)):.4f}",
                      ha="center", va="center", color="#181818")
        for index, value in enumerate(levels):
            axis.hlines(value, index + width / 2, index + 1 - width / 2,
                        color="#767676", linewidth=.9, linestyle="--")
        axis.set_xticks(range(4), ("Standalone EPS", "Target earnings", "New-share impact", "Post-deal EPS"))
        axis.set_yticks((1.90, 2.00, 2.10), ("1.90", "2.00", "2.10"))
        axis.set(xlim=(-.48, 3.48), ylim=(1.87, 2.20), ylabel="EPS (€)")
        axis.tick_params(axis="x", length=0, pad=4)
        figure.savefig(path, dpi=260)
        plt.close(figure)


def plot_grid(grid, path):
    with plt.rc_context({"font.family": "STIXGeneral", "font.size": 12}):
        figure, axis = plt.subplots(figsize=(8, 2.45), layout="constrained")
        values = [[float(item.change_pct) for item in row] for row in grid["rows"]]
        tones = LinearSegmentedColormap.from_list("paper", ["#afafaf", "#ffffff"])
        axis.imshow(values, cmap=tones, aspect="auto")
        axis.set_xticks(range(len(grid["prices"])), [f"{float(value):.0f}" for value in grid["prices"]])
        axis.set_yticks(range(len(grid["rates"])), [f"{float(value):.2f}" for value in grid["rates"]])
        axis.xaxis.tick_top()
        axis.xaxis.set_label_position("top")
        axis.set_xlabel("Offer price (€m)")
        axis.set_ylabel("Pre-tax debt rate (%)")
        axis.tick_params(length=0, pad=5)
        axis.set_xticks([i + .5 for i in range(len(grid["prices"]) - 1)], minor=True)
        axis.set_yticks([i + .5 for i in range(len(grid["rates"]) - 1)], minor=True)
        axis.grid(which="minor", color="white", linewidth=1)
        axis.tick_params(which="minor", length=0)
        axis.spines[:].set_visible(False)
        col = grid["base_price_index"]
        row = grid["base_rate_index"]
        axis.add_patch(Rectangle((col - .5, row - .5), 1, 1, fill=False, linewidth=1.5, edgecolor="#161616"))
        for y, line in enumerate(values):
            for x, value in enumerate(line):
                axis.text(x, y, signed(value), ha="center", va="center", color="#161616",
                          fontweight="bold" if (x, y) == (col, row) else "normal")
        figure.savefig(path, dpi=260)
        plt.close(figure)


def plot_parity(results, path):
    with plt.rc_context({"font.family": "STIXGeneral", "font.size": 12}):
        figure, axis = plt.subplots(figsize=(8, 2.8), layout="constrained")
        rate = list(map(float, results["rate_grid"]))
        debt = list(map(float, results["debt_eps"]))
        standalone = float(results["worked"]["eps_before"])
        stock = float(results["worked"]["scenarios"]["stock"].eps_after)
        neutral = float(results["neutral_rate"])
        parity = float(results["parity_rate"])
        axis.spines[["top", "right"]].set_visible(False)
        axis.grid(axis="y", color="#e2e2e2", linewidth=.7)
        axis.set_axisbelow(True)
        axis.plot(rate, debt, color="#181818", linewidth=1.6, label="100% debt")
        axis.axhline(stock, color="#525252", linestyle="--", linewidth=1.2, label="100% stock")
        axis.axhline(standalone, color="#777", linestyle=":", linewidth=1.2, label="Standalone EPS")
        axis.scatter((neutral, parity), (standalone, stock), color="#181818", s=18, zorder=3)
        axis.annotate(f"{neutral:.2f}% · Debt neutral", (neutral, standalone), xytext=(7, 9),
                      textcoords="offset points", fontsize=11)
        axis.annotate(f"{parity:.2f}% · Debt and stock tie", (parity, stock), xytext=(-9, -18),
                      textcoords="offset points", ha="right", fontsize=11)
        axis.set(xlim=(0, 12), ylim=(1.79, 2.23), xlabel="Pre-tax debt rate (%)", ylabel="EPS (€ per share)")
        axis.legend(loc="upper right", frameon=False, fontsize=11)
        figure.savefig(path, dpi=260)
        plt.close(figure)


def write_paper(results, bridge_chart, grid_chart, parity_chart):
    worked = results["worked"]
    scenarios = worked["scenarios"]
    grid = worked["sensitivity"]
    counts = Counter(item.status for row in grid["rows"] for item in row)
    changes = [item.change_pct for row in grid["rows"] for item in row]
    note = ResearchPaper(TITLE, "Paul Nuyttens", "P. Nuyttens")
    note.set_subject("M&A financing, pro forma EPS, and break-even thresholds")
    note.start_section_page()
    note.title_block(REPO, title=f"{TITLE}\nBreak-Even Offers and Debt Rates")
    note.heading("Abstract")
    note.paragraph(
        "At a €200m offer, debt leaves standalone EPS of €2.00 unchanged. A 50/50 debt-stock mix "
        "reduces it by 2.78% and stock by 5.17%. The stock case needs €6m in annual after-tax synergies "
        "to restore standalone EPS. Debt is EPS-neutral at 6.25% pre-tax and ties stock at 9.48%."
    )
    note.heading("1. Assumptions and EPS model")
    note.paragraph(
        "The acquirer earns €100m and has 50m shares priced at €25. The target earns €10m. "
        f"The base case uses 6.25% pre-tax debt, 20% tax, zero synergies and a {float(CASE['cash_rate']):g}% "
        "after-tax yield forgone on existing cash. All inputs are illustrative [1]."
    )
    note.paragraph(
        "Let P be the offer price, T target net income, S after-tax synergies, and N total post-deal shares. "
        "The EPS hurdle H weights the after-tax debt rate, after-tax cash yield and acquirer earnings "
        "yield (standalone EPS divided by share price) by their financing shares."
    )
    note.paragraph("EPS change = (T + S − P × H) ÷ N", align="C")
    note.heading("2. Worked financing comparison")
    rows = [("Financing", "EPS hurdle", "Post-deal EPS", "EPS change", "Synergy gap")]
    for label, item in (
        ("100% debt", scenarios["debt"]), ("50/50 debt and stock", scenarios["mix"]),
        ("100% stock", scenarios["stock"]), ("100% existing cash", results["cash"]),
    ):
        change = signed(item.change_pct) if item.change_pct else "0.00%"
        rows.append((label, f"{float(item.financing_cost_pct):.2f}%", f"€{float(item.eps_after):.4f}",
                     change, f"€{float(item.breakeven_additional):g}m"))
    note.results_table(rows, col_widths=(32, 16, 20, 15, 17))
    note.caption("Table 1. EPS is in euros per share. The gap is the annual after-tax synergy shortfall.")
    note.figure(
        bridge_chart,
        "Figure 1. Stock-only EPS bridge. Contributions use 58m post-deal shares. Values are rounded separately."
    )
    note.heading("3. Price and rate sensitivity")
    note.figure(
        grid_chart,
        f"Figure 2. EPS change for the 50/50 debt-stock mix. The outline marks the €200m base case. "
        f"The grid has {counts['accretive']} accretive and {counts['dilutive']} dilutive cells, "
        f"spanning {signed(min(changes))} to {signed(max(changes))}."
    )

    note.start_section_page()
    note.heading("4. EPS neutrality and financing parity")
    note.paragraph(
        f"The mix is EPS-neutral at a €{float(grid['price_threshold']['value']):.2f}m offer at the 6.25% "
        f"pre-tax rate, or at a {float(grid['rate_threshold']['value']):.2f}% pre-tax rate at the €200m offer. "
        "Both thresholds lie below their respective displayed grid ranges. Holding the offer fixed, "
        "a rate sweep separates neutrality against standalone EPS from parity between financing choices."
    )
    note.figure(
        parity_chart,
        "Figure 3. The same €200m offer under pure debt or pure stock as the pre-tax debt rate varies. "
        "The first marker restores standalone EPS. The second equates debt-funded and stock-funded EPS."
    )
    note.paragraph(
        "Let A be acquirer net income, n its existing shares and q its share price. Equating the pure debt "
        "and pure stock EPS gives an after-tax debt rate of (A + T + S) ÷ (n × q + P), or 7.59% in this case. "
        "The hurdles themselves match at 10.00% pre-tax. At 9.60%, debt has a 7.68% hurdle and €1.8928 EPS. "
        "Stock has an 8.00% hurdle and €1.8966 EPS. The larger share base spreads the stock case’s "
        "earnings shortfall over more shares."
    )
    note.heading("5. Verification and limitations")
    note.paragraph(
        f"An independent pro forma net income and share-count calculation matched {3 * TRIALS:,} financing "
        f"scenarios, {results['checked_cells']:,} grid cells, {results['checked_roots']} reported neutrality roots "
        f"and {len(results['rate_grid']):,} debt-sweep points. The seeded checks (seed {SEED}) include "
        "losses and zero EPS. The grid consists of selected scenarios and assigns no probabilities."
    )
    note.paragraph(
        "EPS sensitivity has been linked to deal structure and premiums [2]. The model isolates a full-year "
        "accounting effect. It excludes deal fees, purchase accounting, financing capacity and equity-price "
        "feedback. Deal value requires a separate assessment of cash flows and risk."
    )
    note.heading("References and reproducibility")
    note.paragraph(
        f"Run python3 [research/replicate.py]({REPO}/blob/main/research/replicate.py) from the repository root. "
        f"Install the [paper dependencies]({REPO}/blob/main/research/requirements.txt) and run python3 "
        f"[research/build.py]({REPO}/blob/main/research/build.py) to regenerate the PDF.",
        size=10, markdown=True,
    )
    note.source("[1] Tim Vipond (2020), How to Build a Merger Model, §5. Corporate Finance Institute.", CFI)
    note.source("[2] Dasgupta, Harford and Ma (2024), EPS Sensitivity and Mergers. JFQA 59(2), 521–556.", JFQA)
    note.output(OUTPUT)


def main():
    results = study()
    with TemporaryDirectory() as directory:
        bridge = Path(directory) / "stock-bridge.png"
        grid = Path(directory) / "sensitivity.png"
        parity = Path(directory) / "parity.png"
        plot_stock_bridge(results["worked"], bridge)
        plot_grid(results["worked"]["sensitivity"], grid)
        plot_parity(results, parity)
        write_paper(results, bridge, grid, parity)
    print(OUTPUT)


if __name__ == "__main__":
    main()
