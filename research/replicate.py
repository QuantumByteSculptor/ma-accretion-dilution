"""Reproduce the research note and check the simulator against pro forma net income."""

from collections import Counter
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
import random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from merger import DEFAULTS, compare


CASE = {**DEFAULTS, "cash_rate": "2"}
MIXES = {"debt": (0, 100, 0), "stock": (0, 0, 100)}
SEED = 20261204
TRIALS = 5000
GRIDS = 100


def values(inputs):
    return {field: Fraction(value) for field, value in inputs.items()}


def oracle(data, mix, price=None, rate=None):
    """Build post-deal net income and shares without the engine's EPS bridge."""
    cash, debt, stock = [Fraction(weight, 100) for weight in mix]
    price = data["offer_price"] if price is None else Fraction(price)
    rate = data["debt_rate"] if rate is None else Fraction(rate)
    tax_factor = 1 - data["tax_rate"] / 100
    base_eps = data["buyer_income"] / data["buyer_shares"]
    new_shares = stock * price / data["share_price"]
    post_shares = data["buyer_shares"] + new_shares
    lost_cash_income = data["cash_rate"] / 100 * cash * price
    interest = rate / 100 * tax_factor * debt * price
    synergy_income = data["synergies"] * tax_factor
    post_income = data["buyer_income"] + data["target_income"] - lost_cash_income - interest + synergy_income
    return base_eps, post_income, post_shares, synergy_income


def verify_scenario(data, mix, scenario, price=None, rate=None):
    base, income, shares, synergies = oracle(data, mix, price, rate)
    eps = income / shares
    delta = eps - base
    shortfall = max(0, base * shares - income)
    assert scenario.eps_after == eps
    assert scenario.eps_change == delta == sum(scenario.bridge.values())
    assert scenario.change_pct == (100 * delta / abs(base) if base else None)
    assert scenario.status == ("accretive" if delta > 0 else "dilutive" if delta < 0 else "neutral")
    assert scenario.breakeven_total == max(0, base * shares - income + synergies)
    assert scenario.breakeven_additional == shortfall
    if shortfall:
        assert (income + shortfall) / shares == base


def random_case(generator):
    def hundredths(low, high):
        return str(Decimal(generator.randint(low, high)).scaleb(-2))

    left, right = sorted(generator.sample(range(10001), 2))
    case = {
        "buyer_income": hundredths(-50000, 50000), "buyer_shares": hundredths(1, 20000),
        "share_price": hundredths(1, 20000), "target_income": hundredths(-20000, 20000),
        "offer_price": hundredths(1, 250000), "cash_rate": hundredths(0, 1000),
        "debt_rate": hundredths(0, 2500), "tax_rate": hundredths(0, 10000),
        "synergies": hundredths(-10000, 10000),
    }
    for field, count in zip(("cash", "debt", "stock"), (left, right - left, 10000 - right)):
        case[field] = str(Decimal(count).scaleb(-2))
    return case


def verify():
    generator = random.Random(SEED)
    sample = [
        {**CASE, "buyer_income": "0"},
        {**CASE, "buyer_income": "-100", "tax_rate": "100", "target_income": "-10"},
        {**CASE, "cash": "100", "debt": "0", "stock": "0", "target_income": "0", "cash_rate": "0"},
    ]
    sample.extend(random_case(generator) for _ in range(TRIALS - len(sample)))
    checked_cells = 0
    roots = 0
    for index, inputs in enumerate(sample):
        data = values(inputs)
        custom_mix = tuple(data[key] for key in ("cash", "debt", "stock"))
        result = compare(inputs, include_analysis=index < GRIDS)
        for name, mix in {**MIXES, "mix": custom_mix}.items():
            verify_scenario(data, mix, result["scenarios"][name])
        if index >= GRIDS:
            continue
        grid = result["sensitivity"]
        for rate, row in zip(grid["rates"], grid["rows"]):
            for price, scenario in zip(grid["prices"], row):
                verify_scenario(data, custom_mix, scenario, price, rate)
                checked_cells += 1
        for key in ("price", "rate"):
            threshold = grid[f"{key}_threshold"]
            if threshold["kind"] == "value":
                base, income, shares, _ = oracle(data, custom_mix, **{key: threshold["value"]})
                assert income == base * shares
                roots += 1
    return checked_cells, roots


def study():
    checked_cells, roots = verify()
    worked = compare(CASE, include_analysis=True)
    cash = compare({**CASE, "cash": "100", "debt": "0", "stock": "0"})
    data = values(CASE)
    rate_grid = [Fraction(step, 100) for step in range(1201)]
    debt_eps = []
    stock = worked["scenarios"]["stock"].eps_after
    for rate in rate_grid:
        case = {**CASE, "debt_rate": str(Decimal(rate.numerator) / Decimal(rate.denominator))}
        scenario = compare(case)["scenarios"]["debt"]
        verify_scenario(data, MIXES["debt"], scenario, rate=rate)
        debt_eps.append(scenario.eps_after)
    neutral_rate = 100 * data["target_income"] / data["offer_price"] / (1 - data["tax_rate"] / 100)
    parity_rate = 100 * (data["buyer_income"] + data["target_income"]) / (
        data["buyer_shares"] * data["share_price"] + data["offer_price"]
    ) / (1 - data["tax_rate"] / 100)
    _, parity_income, parity_shares, _ = oracle(data, MIXES["debt"], rate=parity_rate)
    assert parity_income / parity_shares == stock
    assert debt_eps[948] > stock > debt_eps[949]
    return {
        "worked": worked, "cash": cash["scenarios"]["mix"], "rate_grid": rate_grid,
        "debt_eps": debt_eps, "neutral_rate": neutral_rate, "parity_rate": parity_rate,
        "checked_cells": checked_cells, "checked_roots": roots,
    }


def main():
    report = study()
    for name, scenario in {**report["worked"]["scenarios"], "cash": report["cash"]}.items():
        print(f"{name:5} EPS €{float(scenario.eps_after):.6f}  "
              f"change {float(scenario.change_pct):+.4f}%  "
              f"break-even synergies €{float(scenario.breakeven_additional):g}m")
    grid = report["worked"]["sensitivity"]
    counts = Counter(scenario.status for row in grid["rows"] for scenario in row)
    print(f"Worked sensitivity grid: {dict(counts)}")
    print(f"Mix neutral price: €{float(grid['price_threshold']['value']):.6f}m")
    print(f"Mix neutral pre-tax debt rate: {float(grid['rate_threshold']['value']):.6f}%")
    print(f"Debt neutral and debt/stock parity rates: {float(report['neutral_rate']):.6f}%, "
          f"{float(report['parity_rate']):.6f}%")
    print(f"Independent oracle matched {3 * TRIALS:,} scenarios, "
          f"{report['checked_cells']:,} grid cells, {report['checked_roots']} reported neutrality roots, "
          f"and {len(report['rate_grid']):,} debt-sweep points.")


if __name__ == "__main__":
    main()
