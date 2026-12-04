"""Full-year accretion and dilution model using millions of euros and shares."""

from dataclasses import dataclass, field, replace
from decimal import Decimal, InvalidOperation
from fractions import Fraction
import re
from typing import Optional


CREDIT_FIELDS = (
    "buyer_net_debt", "target_net_debt", "buyer_ebitda", "target_ebitda",
    "buyer_interest", "target_interest",
)
MAX_LEVERAGE = Fraction(4)
MIN_INTEREST_COVERAGE = Fraction(2)

OPTIONAL_DEFAULTS = {
    "book_net_assets": "", "asset_step_up": "0", "asset_life": "",
    "debt_fee_rate": "0", "debt_term": "",
    **dict.fromkeys(CREDIT_FIELDS, ""),
}

DEFAULTS = {
    "buyer_income": "100", "buyer_shares": "50", "share_price": "25",
    "target_income": "10", "offer_price": "200",
    "cash": "0", "debt": "50", "stock": "50",
    "debt_rate": "6.25", "tax_rate": "20", "synergies": "0", "cash_rate": "0",
    **OPTIONAL_DEFAULTS,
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
    "book_net_assets": "Target book net assets",
    "asset_step_up": "Identifiable asset fair-value uplift",
    "asset_life": "Uplift useful life",
    "debt_fee_rate": "Upfront financing fee rate",
    "debt_term": "Debt term",
    "buyer_net_debt": "Acquirer net debt",
    "target_net_debt": "Target net debt",
    "buyer_ebitda": "Acquirer EBITDA",
    "target_ebitda": "Target EBITDA",
    "buyer_interest": "Acquirer cash interest expense",
    "target_interest": "Target cash interest expense",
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
    asset_amortization_after_tax: Fraction
    financing_fee: Fraction
    fee_amortization_after_tax: Fraction


def read_number(inputs, key):
    fallback = DEFAULTS[key] if key == "cash_rate" or key in OPTIONAL_DEFAULTS else ""
    number = str(inputs.get(key, fallback)).strip()
    if not number and key in OPTIONAL_DEFAULTS:
        return Fraction(fallback) if fallback else None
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
class Allocation:
    book_net_assets: Fraction
    asset_step_up: Fraction
    deferred_tax_liability: Fraction
    identifiable_net_assets: Fraction
    goodwill: Fraction
    annual_amortization: Fraction
    amortization_after_tax: Fraction


def allocate_purchase_price(values, after_tax):
    book = values["book_net_assets"]
    uplift, life = values["asset_step_up"], values["asset_life"]
    if uplift < 0:
        raise InputError("Fair-value uplift must be zero or positive.", ("asset_step_up",))
    if (life is not None and life <= 0) or (uplift and life is None):
        raise InputError("Enter a positive useful life for the fair-value uplift.", ("asset_life",))
    if book is None:
        if uplift:
            raise InputError("Enter target book net assets to allocate the purchase price.", ("book_net_assets",))
        return None

    deferred_tax = uplift * (1 - after_tax)
    identifiable = book + uplift - deferred_tax
    goodwill = values["offer_price"] - identifiable
    if goodwill < 0:
        raise InputError(
            "Purchase price allocation implies negative goodwill. Offer price must cover fair-value net assets.",
            ("book_net_assets", "asset_step_up", "offer_price"),
        )
    amortization = uplift / life if uplift else Fraction(0)
    return Allocation(book, uplift, deferred_tax, identifiable, goodwill, amortization, amortization * after_tax)


@dataclass(frozen=True)
class Deal:
    buyer_shares: Fraction
    share_price: Fraction
    target_income: Fraction
    eps_before: Fraction
    after_tax: Fraction
    synergies: Fraction
    cash_yield: Fraction
    allocation: Optional[Allocation]
    fee_rate: Fraction
    debt_term: Optional[Fraction]

    @property
    def asset_amortization(self):
        return self.allocation.amortization_after_tax if self.allocation else Fraction(0)

    @property
    def fee_amortization_rate(self):
        return self.fee_rate / self.debt_term * self.after_tax if self.fee_rate else Fraction(0)

    @property
    def earnings_yield(self):
        return self.eps_before / self.share_price

    def financing_cost(self, mix, rate):
        cash, debt, stock = mix
        debt_cost = rate * self.after_tax / 100 + self.fee_amortization_rate + self.fee_rate * self.cash_yield
        return cash * self.cash_yield + debt * debt_cost + stock * self.earnings_yield

    def scenario(self, price, rate, mix):
        cash, debt, stock = mix
        interest = price * debt * rate / 100 * self.after_tax
        financing_fee = price * debt * self.fee_rate
        cash_cost = (price * cash + financing_fee) * self.cash_yield
        fee_amortization = price * debt * self.fee_amortization_rate
        new_shares = price * stock / self.share_price
        shares_after = self.buyer_shares + new_shares
        dilution = self.eps_before * new_shares
        bridge = {
            "target": self.target_income / shares_after,
            "interest": -interest / shares_after,
            "cash": -cash_cost / shares_after,
            "asset_amortization": -self.asset_amortization / shares_after,
            "financing_fee_amortization": -fee_amortization / shares_after,
            "synergies": self.synergies / shares_after,
            "dilution": -dilution / shares_after,
        }
        eps_change = sum(bridge.values())
        shortfall = dilution + interest + cash_cost + self.asset_amortization + fee_amortization - self.target_income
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
            asset_amortization_after_tax=self.asset_amortization,
            financing_fee=financing_fee,
            fee_amortization_after_tax=fee_amortization,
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

        income = self.target_income + self.synergies - self.asset_amortization
        minimum_price = max(0, self.allocation.identifiable_net_assets) if self.allocation else 0
        fixed_cost = self.financing_cost(mix, 0)
        return {
            "prices": prices, "rates": rates,
            "base_price_index": prices.index(price), "base_rate_index": rates.index(rate),
            "rows": [[self.scenario(p, r, mix) if p >= minimum_price else None for p in prices] for r in rates],
            "price_threshold": threshold(income, self.financing_cost(mix, rate), minimum_price, minimum_price > 0),
            "rate_threshold": threshold(income / price - fixed_cost, mix[1] * self.after_tax / 100, 0, True),
            "rate_has_effect": bool(mix[1] and self.after_tax),
        }

    def stock_synergy_sensitivity(self, price, rate, mix, base_synergies):
        cash, debt, stock = mix
        cash_share = cash / (cash + debt) if cash + debt else Fraction(0)
        stock_shares = sorted({min(100, max(0, 100 * stock + offset)) for offset in (-50, -25, 0, 25, 50)})
        synergy_levels = sorted({min(LIMIT, max(-LIMIT, base_synergies + offset)) for offset in (-10, -5, 0, 5, 10)})
        mixes = [
            ((1 - share / 100) * cash_share, (1 - share / 100) * (1 - cash_share), share / 100)
            for share in map(Fraction, stock_shares)
        ]
        rows = []
        for synergies in synergy_levels:
            deal = replace(self, synergies=synergies * self.after_tax)
            rows.append([deal.scenario(price, rate, financing) for financing in mixes])
        return {
            "stock_shares": stock_shares, "synergy_levels": synergy_levels,
            "base_stock_index": stock_shares.index(100 * stock), "base_synergy_index": synergy_levels.index(base_synergies),
            "residual_cash_pct": 100 * cash_share, "residual_debt_pct": 100 * (1 - cash_share),
            "rows": rows,
        }


class FundingError(ArithmeticError):
    """Raised when sources and uses do not reconcile."""


@dataclass(frozen=True)
class SourcesAndUses:
    cash_for_offer: Fraction
    cash_for_fees: Fraction
    new_debt: Fraction
    stock_issued: Fraction
    equity_consideration: Fraction
    financing_fees: Fraction
    total_sources: Fraction = field(init=False)
    total_uses: Fraction = field(init=False)

    def __post_init__(self):
        sources = self.cash_for_offer + self.cash_for_fees + self.new_debt + self.stock_issued
        uses = self.equity_consideration + self.financing_fees
        if sources != uses:
            raise FundingError("Sources and uses do not balance. Check the funding schedule.")
        object.__setattr__(self, "total_sources", sources)
        object.__setattr__(self, "total_uses", uses)


@dataclass(frozen=True)
class CreditMetrics:
    net_debt: Optional[Fraction]
    ebitda: Optional[Fraction]
    interest: Optional[Fraction]
    leverage: Optional[Fraction]
    coverage: Optional[Fraction]
    warnings: tuple


def combined_value(values, first, second, adjustment):
    if values[first] is None or values[second] is None:
        return None
    return values[first] + values[second] + adjustment


def credit_metrics(values, funding):
    net_debt = combined_value(values, "buyer_net_debt", "target_net_debt",
                              funding.new_debt + funding.cash_for_offer + funding.cash_for_fees)
    ebitda = combined_value(values, "buyer_ebitda", "target_ebitda", values["synergies"])
    interest = combined_value(values, "buyer_interest", "target_interest", funding.new_debt * values["debt_rate"] / 100)
    leverage = coverage = None
    warnings = []
    if ebitda is not None and ebitda <= 0:
        warnings.append("Pro forma EBITDA is zero or negative. Credit ratios are unavailable.")
    elif ebitda:
        if net_debt is not None:
            leverage = net_debt / ebitda
            if leverage > MAX_LEVERAGE:
                warnings.append(f"High net leverage (above {MAX_LEVERAGE}×).")
        if interest:
            coverage = ebitda / interest
            if coverage < MIN_INTEREST_COVERAGE:
                warnings.append(f"Low interest coverage (below {MIN_INTEREST_COVERAGE}×).")
    return CreditMetrics(net_debt, ebitda, interest, leverage, coverage, tuple(warnings))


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

    fee_rate, debt_term = values["debt_fee_rate"], values["debt_term"]
    if fee_rate < 0 or fee_rate > 100:
        raise InputError("Upfront financing fee rate must be from 0% to 100%.", ("debt_fee_rate",))
    if (debt_term is not None and debt_term <= 0) or (fee_rate and debt_term is None):
        raise InputError("Enter a positive debt term to amortize financing fees.", ("debt_term",))

    for key in ("buyer_interest", "target_interest"):
        if values[key] is not None and values[key] < 0:
            raise InputError(f"{LABELS[key]} — enter zero or a positive amount.", (key,))

    mix, mix_info = describe_mix(inputs)
    if mix_info["error"] and not include_analysis:
        raise InputError(mix_info["error"], mix_info["fields"])

    price, rate = values["offer_price"], values["debt_rate"]
    after_tax = 1 - values["tax_rate"] / 100
    allocation = allocate_purchase_price(values, after_tax)
    deal = Deal(
        values["buyer_shares"], values["share_price"], values["target_income"],
        values["buyer_income"] / values["buyer_shares"], after_tax,
        values["synergies"] * after_tax, values["cash_rate"] / 100,
        allocation, fee_rate / 100, debt_term,
    )
    financing = {"debt": (0, 1, 0), "stock": (0, 0, 1)}
    if not mix_info["error"]:
        financing["mix"] = mix
    scenarios = {name: deal.scenario(price, rate, shares) for name, shares in financing.items()}
    sources_and_uses = {}
    for name, (cash, debt, stock) in financing.items():
        fee = scenarios[name].financing_fee
        sources_and_uses[name] = SourcesAndUses(
            cash_for_offer=price * cash, cash_for_fees=fee, new_debt=price * debt,
            stock_issued=price * stock, equity_consideration=price, financing_fees=fee,
        )
    credit = {}
    if any(values[key] is not None for key in CREDIT_FIELDS):
        credit = {name: credit_metrics(values, funding) for name, funding in sources_and_uses.items()}
    result = {
        "eps_before": deal.eps_before,
        "target_yield_pct": 100 * deal.target_income / price,
        "buyer_earnings_yield_pct": 100 * deal.earnings_yield,
        "synergies_after_tax": deal.synergies,
        "scenarios": scenarios,
        "allocation": allocation,
        "credit": credit,
        "sources_and_uses": sources_and_uses,
    }
    if include_analysis:
        result["mix"] = mix_info
        result["sensitivity"] = deal.sensitivity(price, rate, mix) if "mix" in scenarios else None
        result["stock_synergy_sensitivity"] = (
            deal.stock_synergy_sensitivity(price, rate, mix, values["synergies"]) if "mix" in scenarios else None
        )
    return result
