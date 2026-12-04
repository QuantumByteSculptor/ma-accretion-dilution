"""Full-year accretion and dilution model using millions of euros and shares."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from fractions import Fraction
import re
from typing import Optional


DEFAULTS = {
    "buyer_income": "100", "buyer_shares": "50", "share_price": "25",
    "target_income": "10", "offer_price": "200",
    "cash": "0", "debt": "50", "stock": "50",
    "debt_rate": "6.25", "tax_rate": "20", "synergies": "0", "cash_rate": "0",
}

LABELS = {
    "buyer_income": "Acquirer net income",
    "buyer_shares": "Acquirer shares outstanding",
    "share_price": "Acquirer share price",
    "target_income": "Target net income",
    "offer_price": "Offer price",
    "cash": "Cash share",
    "debt": "Debt share",
    "stock": "Stock share",
    "debt_rate": "Debt rate",
    "tax_rate": "Tax rate",
    "synergies": "Synergies",
    "cash_rate": "After-tax cash yield",
}
MIX_FIELDS = ("cash", "debt", "stock")
LIMIT = 10**12
DECIMAL_INPUT = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


class InputError(ValueError):
    def __init__(self, message, fields=()):
        super().__init__(message)
        self.fields = fields


@dataclass(frozen=True)
class Scenario:
    eps_after: Fraction
    change_pct: Optional[Fraction]
    eps_change: Fraction
    status: str
    new_shares: Fraction
    interest_after_tax: Fraction
    cash_cost_after_tax: Fraction
    financing_cost_pct: Fraction
    breakeven_total: Fraction
    breakeven_additional: Fraction
    additional_synergies_unreachable: bool
    bridge: dict


def read_number(inputs, key):
    raw = inputs.get(key, DEFAULTS[key] if key == "cash_rate" else "")
    number = str(raw).strip()
    if DECIMAL_INPUT.fullmatch(number) is None:
        raise InputError(f"{LABELS[key]} — enter a number.", (key,))
    try:
        value = Decimal(number)
    except (InvalidOperation, ValueError):
        raise InputError(f"{LABELS[key]} — enter a number.", (key,)) from None
    if not value.is_finite() or value.copy_abs() > LIMIT:
        raise InputError(f"{LABELS[key]} — maximum absolute value is 10¹².", (key,))
    if not value:
        return Fraction(0)
    sign, digits, exponent = value.as_tuple()
    if exponent < -12:
        end = len(digits)
        while end and digits[end - 1] == 0:
            end -= 1
        exponent += len(digits) - end
        if exponent < -12:
            raise InputError(f"{LABELS[key]} — enter at most 12 decimal places.", (key,))
        value = Decimal((sign, digits[:end], exponent))
    return Fraction(value)


def decimal_text(value):
    """Format an input or a sum of inputs exactly, with up to 12 decimal places."""
    scaled = int(value * LIMIT)
    prefix = "-" if scaled < 0 else ""
    whole, decimals = divmod(abs(scaled), LIMIT)
    return f"{prefix}{whole}.{decimals:012}".rstrip("0").rstrip(".")


def describe_mix(inputs):
    try:
        shares = [read_number(inputs, key) for key in MIX_FIELDS]
    except InputError as error:
        return None, {"fields": error.fields, "error": str(error), "total": None, "remaining": None}
    total = sum(shares)
    message = ""
    if min(shares) < 0:
        message = "Financing shares must be zero or positive."
    elif total != 100:
        message = "Cash, debt, and stock shares must add up to 100%."
    status = {
        "error": message, "fields": MIX_FIELDS if message else (),
        "total": decimal_text(total), "remaining": decimal_text(100 - total),
    }
    return tuple(share / 100 for share in shares), status


@dataclass(frozen=True)
class Deal:
    buyer_shares: Fraction
    share_price: Fraction
    target_income: Fraction
    eps_before: Fraction
    after_tax: Fraction
    synergies: Fraction
    cash_yield: Fraction

    @property
    def earnings_yield(self):
        return self.eps_before / self.share_price

    def financing_cost(self, mix, rate):
        cash, debt, stock = mix
        return cash * self.cash_yield + debt * rate / 100 * self.after_tax + stock * self.earnings_yield

    def scenario(self, price, rate, mix):
        cash, debt, stock = mix
        interest = price * debt * rate / 100 * self.after_tax
        cash_cost = price * cash * self.cash_yield
        new_shares = price * stock / self.share_price
        shares_after = self.buyer_shares + new_shares
        dilution = self.eps_before * new_shares
        bridge = {
            "target": self.target_income / shares_after,
            "interest": -interest / shares_after,
            "cash": -cash_cost / shares_after,
            "synergies": self.synergies / shares_after,
            "dilution": -dilution / shares_after,
        }
        eps_change = sum(bridge.values())
        shortfall = dilution + interest + cash_cost - self.target_income
        additional = max(Fraction(0), shortfall - self.synergies)
        return Scenario(
            eps_after=self.eps_before + eps_change,
            change_pct=100 * eps_change / abs(self.eps_before) if self.eps_before else None,
            eps_change=eps_change,
            status="accretive" if eps_change > 0 else "dilutive" if eps_change < 0 else "neutral",
            new_shares=new_shares,
            interest_after_tax=interest,
            cash_cost_after_tax=cash_cost,
            financing_cost_pct=100 * self.financing_cost(mix, rate),
            breakeven_total=max(Fraction(0), shortfall),
            breakeven_additional=additional,
            additional_synergies_unreachable=self.after_tax == 0 and additional > 0,
            bridge=bridge,
        )

    def sensitivity(self, price, rate, mix):
        prices = sorted(set(min(LIMIT, price * scale / 10) for scale in (8, 9, 10, 11, 12)))
        rates = sorted(set(min(LIMIT, max(0, rate + offset)) for offset in (-2, -1, 0, 1, 2)))

        def threshold(gain, cost, minimum, inclusive):
            if not cost:
                return {"kind": "all" if gain == 0 else "none"}
            value = gain / cost
            if value < minimum or (value == minimum and not inclusive):
                return {"kind": "none"}
            if value > LIMIT:
                return {"kind": "outside"}
            return {"kind": "value", "value": value}

        income = self.target_income + self.synergies
        fixed_cost = self.financing_cost(mix, 0)
        return {
            "prices": prices, "rates": rates,
            "base_price_index": prices.index(price), "base_rate_index": rates.index(rate),
            "rows": [[self.scenario(p, r, mix) for p in prices] for r in rates],
            "price_threshold": threshold(income, self.financing_cost(mix, rate), 0, False),
            "rate_threshold": threshold(income / price - fixed_cost, mix[1] * self.after_tax / 100, 0, True),
            "rate_has_effect": bool(mix[1] and self.after_tax),
        }


def compare(inputs, *, include_analysis=False):
    """Compare the same deal across three financing scenarios using exact arithmetic."""
    if not isinstance(inputs, dict):
        raise InputError("Enter the deal assumptions.")
    values = {key: read_number(inputs, key) for key in LABELS if key not in MIX_FIELDS}
    for key in ("buyer_shares", "share_price", "offer_price"):
        if values[key] <= 0:
            raise InputError(f"{LABELS[key]} — enter a value greater than zero.", (key,))
    for key in ("debt_rate", "cash_rate", "tax_rate"):
        if values[key] < 0 or (key == "tax_rate" and values[key] > 100):
            rule = "a rate from 0% to 100%." if key == "tax_rate" else "a rate that is zero or positive."
            raise InputError(f"{LABELS[key]} — enter {rule}", (key,))

    mix, mix_info = describe_mix(inputs)
    if mix_info["error"] and not include_analysis:
        raise InputError(mix_info["error"], mix_info["fields"])

    price, rate = values["offer_price"], values["debt_rate"]
    after_tax = 1 - values["tax_rate"] / 100
    deal = Deal(
        values["buyer_shares"], values["share_price"], values["target_income"],
        values["buyer_income"] / values["buyer_shares"], after_tax,
        values["synergies"] * after_tax, values["cash_rate"] / 100,
    )
    scenarios = {"debt": deal.scenario(price, rate, (0, 1, 0)), "stock": deal.scenario(price, rate, (0, 0, 1))}
    if not mix_info["error"]:
        scenarios["mix"] = deal.scenario(price, rate, mix)
    result = {
        "eps_before": deal.eps_before,
        "target_yield_pct": 100 * deal.target_income / price,
        "buyer_earnings_yield_pct": 100 * deal.earnings_yield,
        "synergies_after_tax": deal.synergies,
        "scenarios": scenarios,
    }
    if include_analysis:
        result["mix"] = mix_info
        result["sensitivity"] = deal.sensitivity(price, rate, mix) if "mix" in scenarios else None
    return result
