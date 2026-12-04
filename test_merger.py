import unittest
from fractions import Fraction

from merger import DEFAULTS, FundingError, InputError, SourcesAndUses, compare


class MergerTests(unittest.TestCase):
    def test_brief_control_case(self):
        result = compare(DEFAULTS)
        self.assertEqual(result["eps_before"], 2)
        self.assertEqual(result["target_yield_pct"], 5)

        debt = result["scenarios"]["debt"]
        self.assertEqual(debt.financing_cost_pct, 5)
        self.assertEqual(debt.interest_after_tax, 10)
        self.assertEqual(debt.eps_after, 2)
        self.assertEqual(debt.change_pct, 0)
        self.assertEqual(debt.status, "neutral")
        self.assertEqual(debt.breakeven_additional, 0)

        stock = result["scenarios"]["stock"]
        self.assertEqual(stock.financing_cost_pct, 8)
        self.assertEqual(stock.new_shares, 8)
        self.assertEqual(stock.eps_after, Fraction(55, 29))
        self.assertEqual(stock.change_pct, Fraction(-150, 29))
        self.assertEqual(stock.status, "dilutive")
        self.assertEqual(stock.breakeven_total, 6)
        self.assertEqual(stock.breakeven_additional, 6)

        mix = result["scenarios"]["mix"]
        self.assertEqual(mix.eps_after, Fraction(35, 18))
        self.assertEqual(mix.breakeven_total, 3)
        self.assertEqual(mix.change_pct, Fraction(-25, 9))

    def test_allocation_financing_fees_and_cash_cost_reconcile(self):
        inputs = {**DEFAULTS, "book_net_assets": "120", "asset_step_up": "40", "asset_life": "5",
                  "debt_fee_rate": "2", "debt_term": "4", "cash_rate": "2", "cash": "20", "debt": "30"}
        result = compare(inputs, include_analysis=True)
        allocation = result["allocation"]
        self.assertEqual(allocation.deferred_tax_liability, 8)
        self.assertEqual(allocation.identifiable_net_assets, 152)
        self.assertEqual(allocation.goodwill, 48)
        self.assertEqual(allocation.amortization_after_tax, Fraction("6.4"))
        mix = result["scenarios"]["mix"]
        self.assertEqual(mix.interest_after_tax, 3)
        self.assertEqual(mix.financing_fee, Fraction("1.2"))
        self.assertEqual(mix.cash_cost_after_tax, Fraction(".824"))
        self.assertEqual(mix.fee_amortization_after_tax, Fraction(".24"))
        self.assertEqual(mix.eps_after, Fraction("99.536") / 54)
        self.assertEqual(mix.breakeven_total, Fraction("8.464"))
        self.assertEqual(sum(mix.bridge.values()), mix.eps_change)
        self.assertEqual(result["scenarios"]["stock"].financing_fee, 0)
        loss = compare({**inputs, "buyer_income": "-100"})["scenarios"]["mix"]
        self.assertEqual(loss.eps_after, Fraction("-100.464") / 54)
        self.assertEqual(loss.status, "accretive")

    def test_optional_allocation_defaults_and_boundaries(self):
        old = {key: value for key, value in DEFAULTS.items() if key not in {
            "book_net_assets", "asset_step_up", "asset_life", "debt_fee_rate", "debt_term",
        }}
        self.assertEqual(compare(old, include_analysis=True), compare(DEFAULTS, include_analysis=True))
        boundary = compare({**DEFAULTS, "book_net_assets": "200"}, include_analysis=True)
        self.assertEqual(boundary["allocation"].goodwill, 0)
        self.assertEqual(boundary["scenarios"], compare(DEFAULTS)["scenarios"])
        self.assertIsNone(boundary["sensitivity"]["rows"][0][0])
        self.assertIsNotNone(boundary["sensitivity"]["rows"][-1][-1])
        for overrides, message in (
            ({"book_net_assets": "201"}, "negative goodwill"),
            ({"asset_step_up": "10", "asset_life": "1"}, "book net assets"),
            ({"book_net_assets": "100", "asset_step_up": "10"}, "positive useful life"),
            ({"debt_fee_rate": "2"}, "positive debt term"),
            ({"debt_fee_rate": "101"}, "0% to 100%"),
        ):
            with self.subTest(overrides=overrides), self.assertRaisesRegex(InputError, message):
                compare({**DEFAULTS, **overrides})

    def test_all_cash_with_default_and_nonzero_cash_yield(self):
        inputs = {**DEFAULTS, "cash": "100", "debt": "0", "stock": "0"}
        base = compare(inputs)["scenarios"]["mix"]
        self.assertEqual(base.cash_cost_after_tax, 0)
        self.assertEqual(base.eps_after, Fraction(11, 5))
        self.assertEqual(base.change_pct, 10)

        with_cash_yield = compare({**inputs, "cash_rate": "2"})["scenarios"]["mix"]
        self.assertEqual(with_cash_yield.cash_cost_after_tax, 4)
        self.assertEqual(with_cash_yield.eps_after, Fraction(53, 25))
        self.assertEqual(with_cash_yield.change_pct, 6)

    def test_stock_breakeven_with_supplied_synergies(self):
        result = compare({**DEFAULTS, "synergies": "7.5"})
        self.assertEqual(result["synergies_after_tax"], 6)
        stock = result["scenarios"]["stock"]
        self.assertEqual(stock.eps_after, 2)
        self.assertEqual(stock.status, "neutral")
        self.assertEqual(stock.breakeven_total, 6)
        self.assertEqual(stock.breakeven_additional, 0)

    def test_mix_with_cash_and_synergies(self):
        result = compare({**DEFAULTS, "cash": "20", "debt": "30", "synergies": "2.5"})
        mix = result["scenarios"]["mix"]
        self.assertEqual(mix.interest_after_tax, 3)
        self.assertEqual(mix.new_shares, 4)
        self.assertEqual(mix.eps_after, Fraction(109, 54))
        self.assertEqual(mix.financing_cost_pct, Fraction(11, 2))
        self.assertEqual(mix.breakeven_total, 1)
        self.assertEqual(mix.breakeven_additional, 0)
        self.assertEqual(mix.status, "accretive")

    def test_negative_synergies_can_turn_a_neutral_deal_dilutive(self):
        debt = compare({**DEFAULTS, "synergies": "-2.5"})["scenarios"]["debt"]
        self.assertEqual(debt.status, "dilutive")
        self.assertEqual(debt.breakeven_total, 0)
        self.assertEqual(debt.breakeven_additional, 2)

    def test_signed_change_with_zero_and_negative_initial_eps(self):
        flat_base = compare({**DEFAULTS, "buyer_income": "0"})
        self.assertIsNone(flat_base["scenarios"]["stock"].change_pct)
        self.assertEqual(flat_base["scenarios"]["stock"].status, "accretive")

        negative_base = compare({**DEFAULTS, "buyer_income": "-100"})
        self.assertGreater(negative_base["scenarios"]["stock"].change_pct, 0)
        self.assertEqual(negative_base["scenarios"]["stock"].status, "accretive")

    def test_exact_decimal_mix_and_invalid_assumptions(self):
        compare({**DEFAULTS, "cash": "33.3", "debt": "33.3", "stock": "33.4"})
        for key, value in (
            ("cash", "1"), ("buyer_shares", "0"), ("offer_price", "-1"),
            ("share_price", "NaN"), ("tax_rate", "101"), ("debt_rate", "-5"),
        ):
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    compare({**DEFAULTS, key: value})


    def test_partial_mix_keeps_reference_scenarios_and_preserves_exact_total(self):
        result = compare({**DEFAULTS, "cash": "0.001"}, include_analysis=True)
        self.assertEqual(set(result["scenarios"]), {"debt", "stock"})
        self.assertEqual(result["mix"]["total"], "100.001")
        self.assertEqual(result["mix"]["remaining"], "-0.001")
        self.assertIsNone(result["sensitivity"])
        empty = compare({**DEFAULTS, "cash": ""}, include_analysis=True)
        self.assertEqual(empty["mix"]["fields"], ("cash",))
        self.assertEqual(set(empty["scenarios"]), {"debt", "stock"})

    def test_rejects_numeric_digit_separators(self):
        with self.assertRaisesRegex(InputError, "Offer price.*enter a number") as error:
            compare({**DEFAULTS, "offer_price": "1_0"})
        self.assertEqual(error.exception.fields, ("offer_price",))
        self.assertEqual(compare({**DEFAULTS, "offer_price": "+2.0e2"}), compare(DEFAULTS))

    def test_precision_limit_ignores_trailing_zeros(self):
        inputs = {**DEFAULTS, "buyer_income": "100.0000000000000", "cash": "0.0000000000000"}
        self.assertEqual(compare(inputs), compare(DEFAULTS))
        with self.assertRaisesRegex(ValueError, "12 decimal places"):
            compare({**inputs, "buyer_income": "1.0000000000001"})

    def test_cash_opportunity_cost_and_bridge_reconcile(self):
        inputs = {**DEFAULTS, "cash": "25", "debt": "25", "cash_rate": "4", "synergies": "2.5"}
        result = compare(inputs, include_analysis=True)
        mix = result["scenarios"]["mix"]
        self.assertEqual(mix.cash_cost_after_tax, 2)
        self.assertEqual(mix.eps_after, Fraction(215, 108))
        self.assertEqual(mix.bridge["cash"], Fraction(-1, 27))
        for scenario in result["scenarios"].values():
            self.assertEqual(sum(scenario.bridge.values()), scenario.eps_change)
            self.assertEqual(result["eps_before"] + scenario.eps_change, scenario.eps_after)
        self.assertEqual(result["scenarios"]["debt"].cash_cost_after_tax, 0)
        self.assertEqual(result["scenarios"]["stock"].cash_cost_after_tax, 0)

    def test_sensitivity_grid_and_exact_neutrality_thresholds(self):
        result = compare(DEFAULTS, include_analysis=True)
        grid = result["sensitivity"]
        self.assertEqual(grid["price_threshold"], {"kind": "value", "value": Fraction(2000, 13)})
        self.assertEqual(grid["rate_threshold"], {"kind": "value", "value": Fraction(5, 2)})
        self.assertEqual(grid["rows"][grid["base_rate_index"]][grid["base_price_index"]], result["scenarios"]["mix"])
        self.assertEqual(compare({**DEFAULTS, "debt_rate": "2.5"})["scenarios"]["mix"].status, "neutral")

    def test_stock_synergy_sensitivity_preserves_mix_and_control(self):
        default = compare(DEFAULTS, include_analysis=True)
        grid = default["stock_synergy_sensitivity"]
        base = grid["rows"][grid["base_synergy_index"]][grid["base_stock_index"]]
        self.assertEqual(base.eps_after, Fraction(35, 18))
        self.assertEqual(base, default["scenarios"]["mix"])
        inputs = {**DEFAULTS, "cash": "20", "debt": "30"}
        grid = compare(inputs, include_analysis=True)["stock_synergy_sensitivity"]
        self.assertEqual(grid["residual_cash_pct"], 40)
        self.assertEqual(grid["residual_debt_pct"], 60)
        case = grid["rows"][grid["synergy_levels"].index(5)][grid["stock_shares"].index(75)]
        self.assertEqual(case.eps_after, Fraction(225, 112))
        self.assertEqual(case.change_pct, Fraction(25, 56))
        self.assertEqual(case.status, "accretive")

    def test_stock_synergy_sensitivity_boundaries_with_zero_and_negative_eps(self):
        inputs = {**DEFAULTS, "stock": "100", "debt": "0", "buyer_income": "0"}
        for income in ("0", "-100"):
            grid = compare({**inputs, "buyer_income": income}, include_analysis=True)["stock_synergy_sensitivity"]
            self.assertEqual(grid["stock_shares"], [50, 75, 100])
            self.assertEqual(grid["residual_debt_pct"], 100)
            case = grid["rows"][grid["base_synergy_index"]][0]
            self.assertEqual(case.interest_after_tax, 5)
            self.assertEqual(case.status, "accretive")
            if income == "0":
                self.assertIsNone(case.change_pct)
                self.assertEqual(case.eps_change, Fraction(5, 54))
            else:
                self.assertGreater(case.change_pct, 0)

    def test_credit_metrics_use_cash_spent_and_coupon_without_changing_eps(self):
        transaction = {**DEFAULTS, "cash": "20", "debt": "30", "synergies": "5", "debt_fee_rate": "2",
                       "debt_term": "4", "buyer_income": "-100"}
        opening = {"buyer_net_debt": "150", "target_net_debt": "50", "buyer_ebitda": "40",
                   "target_ebitda": "10", "buyer_interest": "22", "target_interest": "5"}
        baseline = compare(transaction)
        self.assertEqual(baseline["credit"], {})
        with_credit = compare({**transaction, **opening})
        self.assertEqual(with_credit["scenarios"], baseline["scenarios"])
        mix = with_credit["credit"]["mix"]
        self.assertEqual(mix.net_debt, Fraction("301.2"))
        self.assertEqual(mix.ebitda, 55)
        self.assertEqual(mix.interest, Fraction("30.75"))
        self.assertEqual(mix.leverage, Fraction("301.2") / 55)
        self.assertEqual(mix.coverage, Fraction(220, 123))
        self.assertEqual(mix.warnings, ("High net leverage (above 4×).", "Low interest coverage (below 2×)."))
        self.assertEqual(with_credit["credit"]["stock"].warnings, ())

    def test_credit_metrics_missing_inputs_boundaries_and_negative_ebitda(self):
        opening = {"buyer_net_debt": "150", "target_net_debt": "50", "buyer_ebitda": "40",
                   "target_ebitda": "10", "buyer_interest": "20", "target_interest": "5"}
        boundary = compare({**DEFAULTS, **opening})["credit"]["stock"]
        self.assertEqual((boundary.leverage, boundary.coverage, boundary.warnings), (4, 2, ()))

        net_cash = compare({**DEFAULTS, **opening, "buyer_net_debt": "-150", "buyer_interest": "0",
                            "target_interest": "0"})["credit"]["stock"]
        self.assertEqual((net_cash.leverage, net_cash.interest, net_cash.coverage), (-2, 0, None))
        loss = compare({**DEFAULTS, **opening, "buyer_ebitda": "-10"})["credit"]["mix"]
        self.assertEqual((loss.leverage, loss.coverage), (None, None))
        self.assertIn("zero or negative", loss.warnings[0])

        partial = compare({**DEFAULTS, "buyer_ebitda": "40", "target_ebitda": "10",
                           "buyer_interest": "20"})["credit"]["mix"]
        self.assertEqual((partial.ebitda, partial.leverage, partial.coverage), (50, None, None))
        with self.assertRaisesRegex(InputError, "positive amount"):
            compare({**DEFAULTS, "buyer_interest": "-1"})

    def test_sources_and_uses_balance_with_and_without_financing_fees(self):
        default = compare(DEFAULTS)
        self.assertEqual(default["scenarios"]["mix"].eps_after, Fraction(35, 18))
        self.assertTrue(all(schedule.total_uses == schedule.total_sources == 200
                            for schedule in default["sources_and_uses"].values()))
        inputs = {**DEFAULTS, "cash": "20", "debt": "30", "debt_fee_rate": "2",
                  "debt_term": "4", "buyer_income": "-100"}
        result = compare(inputs, include_analysis=True)
        mix = result["sources_and_uses"]["mix"]
        self.assertEqual((mix.cash_for_offer, mix.new_debt, mix.stock_issued), (40, 60, 100))
        self.assertEqual(mix.cash_for_fees, Fraction("1.2"))
        self.assertEqual(mix.financing_fees, Fraction("1.2"))
        self.assertEqual(mix.total_sources, Fraction("201.2"))
        self.assertEqual(mix.total_sources, mix.total_uses)
        self.assertEqual(result["scenarios"]["mix"].eps_after, Fraction("-93.24") / 54)
        self.assertEqual(result["sources_and_uses"]["stock"].total_sources, 200)
        invalid_mix = compare({**inputs, "debt": ""}, include_analysis=True)["sources_and_uses"]
        self.assertNotIn("mix", invalid_mix)

    def test_unbalanced_funding_fails_explicitly(self):
        with self.assertRaisesRegex(FundingError, "Sources and uses do not balance"):
            SourcesAndUses(Fraction(40), Fraction(2), Fraction(50), Fraction(100), Fraction(200), Fraction(2))

    def test_degenerate_sensitivity_zero_eps_and_unreachable_synergies(self):
        cash = compare({**DEFAULTS, "cash": "100", "debt": "0", "stock": "0",
                        "buyer_income": "0", "target_income": "0"}, include_analysis=True)
        grid = cash["sensitivity"]
        self.assertEqual(grid["price_threshold"], {"kind": "all"})
        self.assertEqual(grid["rate_threshold"], {"kind": "all"})
        self.assertFalse(grid["rate_has_effect"])
        self.assertIsNone(grid["rows"][0][0].change_pct)

        no_tax_savings = compare({**DEFAULTS, "tax_rate": "100", "target_income": "1"}, include_analysis=True)
        self.assertTrue(no_tax_savings["scenarios"]["stock"].additional_synergies_unreachable)
        self.assertEqual(no_tax_savings["sensitivity"]["rate_threshold"], {"kind": "none"})


if __name__ == "__main__":
    unittest.main()
