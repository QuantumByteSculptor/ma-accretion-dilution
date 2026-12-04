"""Run the local dashboard without external dependencies."""

import argparse
import csv
from dataclasses import asdict, is_dataclass
from decimal import Decimal, localcontext
from fractions import Fraction
from io import StringIO
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

from merger import DEFAULTS, LABELS, FundingError, InputError, compare, decimal_text, read_number


ASSETS = Path(__file__).with_name("dashboard")
FILES = {
    "/": ("index.html", "text/html"),
    "/dashboard.css": ("dashboard.css", "text/css"),
    "/dashboard.js": ("dashboard.js", "text/javascript"),
}


def encode_value(value):
    if isinstance(value, Fraction):
        return float(value)
    if is_dataclass(value):
        return asdict(value)
    raise TypeError(f"Cannot serialize type: {type(value).__name__}")


INPUT_UNITS = {
    "buyer_income": "€m/year", "buyer_shares": "millions", "share_price": "€/share",
    "target_income": "€m/year", "offer_price": "€m", "cash": "%", "debt": "%", "stock": "%",
    "debt_rate": "% before tax", "tax_rate": "%", "synergies": "€m/year before tax",
    "cash_rate": "% after tax", "book_net_assets": "€m", "asset_step_up": "€m",
    "asset_life": "years", "debt_fee_rate": "% of new debt", "debt_term": "years",
    "buyer_net_debt": "€m", "target_net_debt": "€m",
    "buyer_ebitda": "€m/year", "target_ebitda": "€m/year",
    "buyer_interest": "€m/year before tax", "target_interest": "€m/year before tax",
}
CALCULATION_PATHS = ("/api/compare", "/api/analyze", "/api/export")


def exact_amount(value):
    """Format funding amounts without rounding the terminating decimal."""
    with localcontext() as context:
        context.prec = len(str(abs(value.numerator))) + value.denominator.bit_length()
        return format(Decimal(value.numerator) / Decimal(value.denominator), "f")


def export_csv(inputs, result):
    def number(value):
        return "" if value is None else format(float(value), ".16g")

    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(("Assumption", "Unit", "Value"))
    for field, label in LABELS.items():
        value = read_number(inputs, field)
        writer.writerow((label, INPUT_UNITS[field], "" if value is None else decimal_text(value)))
    writer.writerow(())
    writer.writerow(("Metric", "Unit", "100% debt", "100% stock", "Custom mix"))

    scenarios = [result["scenarios"][key] for key in ("debt", "stock", "mix")]
    writer.writerow(("Standalone EPS", "€/share", *([number(result["eps_before"])] * 3)))
    for label, unit, field in (
        ("Post-deal EPS", "€/share", "eps_after"),
        ("EPS change", "€/share", "eps_change"),
        ("EPS change", "%", "change_pct"),
        ("New shares issued", "millions", "new_shares"),
        ("After-tax interest", "€m/year", "interest_after_tax"),
        ("Cash opportunity cost", "€m/year", "cash_cost_after_tax"),
        ("Incremental asset amortization after tax", "€m/year", "asset_amortization_after_tax"),
        ("Upfront financing fee", "€m", "financing_fee"),
        ("Financing fee amortization after tax", "€m/year", "fee_amortization_after_tax"),
        ("EPS financing hurdle", "%", "financing_cost_pct"),
        ("Total break-even synergies after tax", "€m/year", "breakeven_total"),
        ("Additional synergies after tax", "€m/year", "breakeven_additional"),
    ):
        writer.writerow((label, unit, *(number(getattr(scenario, field)) for scenario in scenarios)))
    statuses = {"accretive": "Accretive", "dilutive": "Dilutive", "neutral": "Neutral"}
    writer.writerow(("EPS impact", "", *(statuses[scenario.status] for scenario in scenarios)))
    writer.writerow(())
    for field, label in (
        ("target", "Target net income contribution"), ("interest", "Interest"),
        ("cash", "Cash opportunity cost"), ("synergies", "Synergies"),
        ("asset_amortization", "Incremental asset amortization"),
        ("financing_fee_amortization", "Financing fee amortization"),
        ("dilution", "Impact of new shares"),
    ):
        writer.writerow((label, "€/share", *(number(scenario.bridge[field]) for scenario in scenarios)))
    writer.writerow(())
    writer.writerow(("Purchase price allocation", "Unit", "Value"))
    allocation = result["allocation"]
    if allocation is not None:
        for label, unit, value in (
            ("Equity offer price", "€m", read_number(inputs, "offer_price")),
            ("Target book net assets", "€m", allocation.book_net_assets),
            ("Identifiable asset fair-value uplift", "€m", allocation.asset_step_up),
            ("Deferred tax liability", "€m", -allocation.deferred_tax_liability),
            ("Fair-value net identifiable assets", "€m", allocation.identifiable_net_assets),
            ("Residual goodwill", "€m", allocation.goodwill),
            ("Annual asset amortization before tax", "€m/year", allocation.annual_amortization),
        ):
            writer.writerow((label, unit, number(value)))
    else:
        writer.writerow(("No purchase price allocation entered",))
    writer.writerow(())
    writer.writerow(("Pro forma credit metrics", "Unit", "100% debt", "100% stock", "Custom mix"))
    if result["credit"]:
        credit = [result["credit"][key] for key in ("debt", "stock", "mix")]
        for label, unit, field in (
            ("Pro forma net debt", "€m", "net_debt"),
            ("Pro forma EBITDA", "€m/year", "ebitda"),
            ("Pro forma cash interest", "€m/year before tax", "interest"),
            ("Net debt / EBITDA", "x", "leverage"),
            ("Interest coverage", "x", "coverage"),
        ):
            writer.writerow((label, unit, *(number(getattr(metrics, field)) for metrics in credit)))
        writer.writerow(("Credit warnings", "", *(" ".join(metrics.warnings) for metrics in credit)))
    else:
        writer.writerow(("Enter credit assumptions to calculate the ratios",))

    writer.writerow(())
    writer.writerow(("Sources & Uses", "Unit", "100% debt", "100% stock", "Custom mix"))
    funding = [result["sources_and_uses"][key] for key in ("debt", "stock", "mix")]
    for label, field in (
        ("Cash used for equity purchase", "cash_for_offer"),
        ("Cash used for financing fees", "cash_for_fees"),
        ("New debt proceeds", "new_debt"),
        ("New stock issued (offer value)", "stock_issued"),
        ("Total sources", "total_sources"),
        ("Equity purchase consideration", "equity_consideration"),
        ("Upfront financing fees", "financing_fees"),
        ("Total uses", "total_uses"),
    ):
        writer.writerow((label, "€m", *(exact_amount(getattr(schedule, field)) for schedule in funding)))
    writer.writerow(("Funding check", "", "Balanced", "Balanced", "Balanced"))

    price_grid = result["sensitivity"]
    stock_grid = result["stock_synergy_sensitivity"]
    metric_unit = "%" if result["eps_before"] else "€/share"
    for title, grid, columns, rows, base_column, base_row, headers in (
        ("Offer price and debt rate sensitivity", price_grid, "prices", "rates",
         "base_price_index", "base_rate_index", ("Offer price (€m)", "Pre-tax debt rate (%)")),
        ("Stock share and synergy sensitivity", stock_grid, "stock_shares", "synergy_levels",
         "base_stock_index", "base_synergy_index", ("Stock share (%)", "Pre-tax synergies (€m/year)")),
    ):
        writer.writerow(())
        writer.writerow((title,))
        if grid is stock_grid:
            writer.writerow(("Cash share of non-stock funding", "%", number(grid["residual_cash_pct"])))
            writer.writerow(("Debt share of non-stock funding", "%", number(grid["residual_debt_pct"])))
        writer.writerow((*headers, "Post-deal EPS (€/share)", f"EPS change ({metric_unit})", "EPS impact", "Base case"))
        for row_index, (row_value, scenarios) in enumerate(zip(grid[rows], grid["rows"])):
            for column_index, (column_value, scenario) in enumerate(zip(grid[columns], scenarios)):
                base_case = "Yes" if (column_index, row_index) == (grid[base_column], grid[base_row]) else ""
                if scenario is None:
                    writer.writerow((number(column_value), number(row_value), "", "", "Unavailable", base_case))
                    continue
                change = scenario.change_pct if result["eps_before"] else scenario.eps_change
                writer.writerow((number(column_value), number(row_value), number(scenario.eps_after),
                                 number(change), statuses[scenario.status], base_case))
    return "\ufeff" + output.getvalue()


def calculate(path, inputs):
    try:
        result = compare(inputs, include_analysis=path != "/api/compare")
        if path == "/api/export" and result["mix"]["error"]:
            raise InputError(result["mix"]["error"], result["mix"]["fields"])
        if path == "/api/export":
            result = export_csv(inputs, result)
        return {"result": result}
    except InputError as error:
        return {"error": str(error), "fields": error.fields}
    except FundingError as error:
        return {"error": str(error), "internal": True}


class DashboardHandler(BaseHTTPRequestHandler):
    def respond(self, status, content_type, body):
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def json_response(self, status, payload):
        encoded = json.dumps(payload, default=encode_value, ensure_ascii=False).encode("utf-8")
        self.respond(status, "application/json", encoded)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/api/defaults":
            self.json_response(200, DEFAULTS)
        elif path in FILES:
            file, content_type = FILES[path]
            self.respond(200, content_type, (ASSETS / file).read_bytes())
        else:
            self.send_error(404)

    def do_POST(self):
        path = urlsplit(self.path).path
        if path not in CALCULATION_PATHS:
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 8192:
                raise ValueError
            inputs = json.loads(self.rfile.read(length), parse_float=str, parse_int=str)
        except (ValueError, RecursionError):
            self.json_response(400, {"error": "The request must contain the deal assumptions."})
            return
        payload = calculate(path, inputs)
        if "error" in payload:
            self.json_response(500 if payload.get("internal") else 400, payload)
        else:
            self.json_response(200, payload["result"])


def native_request():
    try:
        payload = sys.stdin.buffer.read(8193)
        if len(payload) > 8192:
            raise ValueError
        request = json.loads(payload, parse_float=str, parse_int=str)
        if not isinstance(request, dict):
            raise ValueError
    except (ValueError, RecursionError):
        return {"error": "The request must contain the deal assumptions."}

    path = request.get("path")
    if path == "/api/defaults":
        return {"result": DEFAULTS}
    if path in CALCULATION_PATHS:
        return calculate(path, request.get("inputs"))
    return {"error": "Unknown dashboard command."}


def print_report(exported):
    sections = [[]]
    for row in csv.reader(StringIO(exported.removeprefix("\ufeff"))):
        if row:
            sections[-1].append(row)
        else:
            sections.append([])
    for section in sections:
        width = max(map(len, section))
        widths = [max(len(row[index]) for row in section if index < len(row)) for index in range(width)]
        for row in section:
            print("  ".join(value.ljust(widths[index]) if index < len(widths) else value
                            for index, value in enumerate(row)).rstrip())
        print()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--cli", action="store_true", help="Run the default example in the terminal")
    parser.add_argument("--input", type=argparse.FileType("r", encoding="utf-8"),
                        help="JSON file of assumption overrides for --cli, or - for stdin")
    parser.add_argument("--format", choices=("table", "csv", "json"), default="table",
                        help="Output format for --cli")
    parser.add_argument("--native-request", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.native_request:
        json.dump(native_request(), sys.stdout, default=encode_value)
        return
    if args.cli:
        try:
            overrides = json.load(args.input, parse_float=str, parse_int=str) if args.input else {}
            if not isinstance(overrides, dict):
                raise ValueError("Assumptions must be a JSON object.")
            unknown = overrides.keys() - DEFAULTS.keys()
            if unknown:
                raise ValueError("Unknown assumptions: " + ", ".join(sorted(unknown)))
            inputs = {**DEFAULTS, **overrides}
            result = compare(inputs, include_analysis=True)
            if result["mix"]["error"]:
                raise ValueError(result["mix"]["error"])
            if args.format == "json":
                print(json.dumps(result, default=encode_value, indent=2))
            else:
                exported = export_csv(inputs, result)
                if args.format == "csv":
                    sys.stdout.write(exported)
                else:
                    print_report(exported)
        except (FundingError, ValueError, RecursionError) as error:
            parser.error(str(error))
        return
    if args.input or args.format != "table":
        parser.error("--input and --format require --cli.")
    with ThreadingHTTPServer(("127.0.0.1", args.port), DashboardHandler) as server:
        print(f"M&A Simulator · http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
