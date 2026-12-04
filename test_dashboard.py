import csv
import json
import subprocess
import sys
import unittest
from fractions import Fraction
from io import BytesIO, StringIO
from pathlib import Path
from unittest.mock import Mock, patch

from dashboard import DashboardHandler
from merger import DEFAULTS, FundingError


class DashboardTests(unittest.TestCase):
    def request(self, method, path, body=b""):
        request_head = (
            f"{method} {path} HTTP/1.1\r\n"
            f"Host: localhost\r\nContent-Length: {len(body)}\r\n\r\n"
        ).encode("ascii")
        connection = Mock()
        connection.makefile.return_value = BytesIO(request_head + body)
        response = BytesIO()
        connection.sendall.side_effect = response.write

        with patch.object(DashboardHandler, "log_message"):
            DashboardHandler(connection, ("127.0.0.1", 0), None)

        headers, payload = response.getvalue().split(b"\r\n\r\n", 1)
        return int(headers.split()[1]), headers, payload

    def native_request(self, request):
        script = Path(__file__).with_name("dashboard.py")
        response = subprocess.run(
            [sys.executable, str(script), "--native-request"],
            input=json.dumps(request), capture_output=True, text=True, check=True,
        )
        return json.loads(response.stdout)

    def test_native_app_defaults_and_calculations(self):
        defaults = self.native_request({"path": "/api/defaults"})["result"]
        self.assertEqual(defaults, DEFAULTS)

        result = self.native_request({"path": "/api/compare", "inputs": defaults})["result"]
        self.assertEqual(result["scenarios"]["debt"]["eps_after"], 2)
        self.assertEqual(result["scenarios"]["stock"]["breakeven_additional"], 6)

    def test_native_app_returns_validation_errors(self):
        request = {"path": "/api/compare", "inputs": {**DEFAULTS, "cash": "1"}}
        self.assertIn("100%", self.native_request(request)["error"])

    def test_dashboard_and_assets_are_served(self):
        for path, content_type in (
            ("/", b"text/html"), ("/dashboard.css", b"text/css"),
            ("/dashboard.js", b"text/javascript"),
        ):
            with self.subTest(path=path):
                status, headers, payload = self.request("GET", path)
                self.assertEqual(status, 200)
                self.assertIn(b"Content-Type: " + content_type, headers)
                self.assertTrue(payload)

    def test_defaults_flow_into_comparison(self):
        status, _, inputs = self.request("GET", "/api/defaults")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(inputs), DEFAULTS)

        status, _, payload = self.request("POST", "/api/compare", inputs)
        self.assertEqual(status, 200)
        result = json.loads(payload)
        self.assertEqual(result["eps_before"], 2)
        self.assertEqual(result["scenarios"]["debt"]["eps_after"], 2)
        stock = result["scenarios"]["stock"]
        self.assertAlmostEqual(stock["change_pct"], -5.172414, places=6)
        self.assertEqual(stock["breakeven_additional"], 6)

    def cli(self, overrides, output_format="table"):
        script = Path(__file__).with_name("dashboard.py")
        return subprocess.run(
            [sys.executable, str(script), "--cli", "--input", "-", "--format", output_format],
            input=json.dumps(overrides), capture_output=True, text=True,
        )

    def test_cli_and_csv_report_allocation_and_fees(self):
        overrides = {"book_net_assets": "120", "asset_step_up": "40", "asset_life": "5",
                     "debt_fee_rate": "2", "debt_term": "4", "cash_rate": "2"}
        status, _, payload = self.request(
            "POST", "/api/export", json.dumps({**DEFAULTS, **overrides}).encode(),
        )
        self.assertEqual(status, 200)
        exported = self.cli(overrides, "csv")
        self.assertEqual(exported.returncode, 0, exported.stderr)
        csv_rows = list(csv.reader(StringIO(json.loads(payload).lstrip("\ufeff"))))
        self.assertEqual(csv_rows, list(csv.reader(StringIO(exported.stdout.lstrip("\ufeff")))))
        self.assertIn(["Residual goodwill", "€m", "48"], csv_rows)
        self.assertIn(["Financing fee amortization after tax", "€m/year", "0.8", "0", "0.4"], csv_rows)
        self.assertIn("Residual goodwill", self.cli(overrides).stdout)
        error = self.cli({"book_net_assets": "201"})
        self.assertNotEqual(error.returncode, 0)
        self.assertIn("negative goodwill", error.stderr)

    def test_csv_contains_both_sensitivity_tables_and_zero_eps_unit(self):
        output = self.cli({"buyer_income": "0"}, "csv")
        self.assertEqual(output.returncode, 0, output.stderr)
        rows = list(csv.reader(StringIO(output.stdout.lstrip("\ufeff"))))
        self.assertIn(["Offer price and debt rate sensitivity"], rows)
        self.assertIn(["Stock share and synergy sensitivity"], rows)
        self.assertIn(["Stock share (%)", "Pre-tax synergies (€m/year)", "Post-deal EPS (€/share)",
                       "EPS change (€/share)", "EPS impact", "Base case"], rows)
        base = next(row for row in rows if row[:2] == ["50", "0"] and row[-1] == "Yes")
        self.assertAlmostEqual(float(base[2]), 5 / 54)
        self.assertEqual(base[2], base[3])

    def test_cli_and_csv_credit_metrics_report_warning_and_leave_zero_interest_blank(self):
        overrides = {"buyer_net_debt": "150", "target_net_debt": "50", "buyer_ebitda": "40",
                     "target_ebitda": "10", "buyer_interest": "0", "target_interest": "0"}
        output = self.cli(overrides, "csv")
        self.assertEqual(output.returncode, 0, output.stderr)
        rows = list(csv.reader(StringIO(output.stdout.lstrip("\ufeff"))))
        self.assertIn(["Net debt / EBITDA", "x", "8", "4", "6"], rows)
        self.assertEqual(next(row for row in rows if row and row[0] == "Interest coverage")[3], "")
        self.assertIn("High net leverage", self.cli(overrides).stdout)

    def test_csv_funding_reconciles_exactly_and_reports_internal_imbalance(self):
        overrides = {"offer_price": ".123456789123", "cash": "33.333333333333",
                     "debt": "33.333333333333", "stock": "33.333333333334",
                     "debt_fee_rate": "1.234567890123", "debt_term": "4"}
        output = self.cli(overrides, "csv")
        self.assertEqual(output.returncode, 0, output.stderr)
        rows = list(csv.reader(StringIO(output.stdout.lstrip("\ufeff"))))
        funding = {row[0]: Fraction(row[4]) for row in rows[
            rows.index(["Sources & Uses", "Unit", "100% debt", "100% stock", "Custom mix"]) + 1:
        ][:8]}
        self.assertEqual(funding["Equity purchase consideration"], Fraction(overrides["offer_price"]))
        self.assertEqual(sum(funding[name] for name in (
            "Cash used for equity purchase", "Cash used for financing fees",
            "New debt proceeds", "New stock issued (offer value)",
        )), funding["Total sources"])
        self.assertEqual(funding["Total sources"], funding["Total uses"])
        self.assertEqual(funding["Total uses"],
                         funding["Equity purchase consideration"] + funding["Upfront financing fees"])
        self.assertIn(["Funding check", "", "Balanced", "Balanced", "Balanced"], rows)

        with patch("dashboard.compare", side_effect=FundingError("Sources and uses do not balance.")):
            status, _, payload = self.request("POST", "/api/analyze", json.dumps(DEFAULTS).encode())
        self.assertEqual(status, 500)
        self.assertIn("do not balance", json.loads(payload)["error"])

    def test_invalid_inputs_return_a_json_error(self):
        body = json.dumps({**DEFAULTS, "cash": "1"}).encode("utf-8")
        status, _, payload = self.request("POST", "/api/compare", body)
        self.assertEqual(status, 400)
        self.assertIn("100%", json.loads(payload)["error"])


    def test_analysis_parity_and_structured_validation(self):
        inputs = {**DEFAULTS, "cash": "0.001"}
        status, _, payload = self.request("POST", "/api/analyze", json.dumps(inputs).encode())
        self.assertEqual(status, 200)
        result = json.loads(payload)
        self.assertEqual(result, self.native_request({"path": "/api/analyze", "inputs": inputs})["result"])
        self.assertEqual(result["mix"]["total"], "100.001")
        self.assertNotIn("mix", result["scenarios"])

        invalid = {**DEFAULTS, "debt_rate": "-1"}
        status, _, payload = self.request("POST", "/api/analyze", json.dumps(invalid).encode())
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(payload)["fields"], ["debt_rate"])

    def test_csv_export_uses_english_decimals_and_keeps_inputs_exact(self):
        inputs = {**DEFAULTS, "buyer_income": "999999999999.999999999999"}
        status, _, payload = self.request("POST", "/api/export", json.dumps(inputs).encode())
        self.assertEqual(status, 200)
        exported = json.loads(payload)
        self.assertEqual(exported, self.native_request({"path": "/api/export", "inputs": inputs})["result"])
        self.assertTrue(exported.startswith("\ufeff"))
        rows = list(csv.reader(StringIO(exported.lstrip("\ufeff"))))
        self.assertIn(["Acquirer net income", "€m/year", "999999999999.999999999999"], rows)
        self.assertIn(["Debt rate", "% before tax", "6.25"], rows)
        self.assertIn(["Metric", "Unit", "100% debt", "100% stock", "Custom mix"], rows)


if __name__ == "__main__":
    unittest.main()
