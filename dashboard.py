"""Lance le tableau de bord local sans dépendances externes."""

import argparse
import csv
from dataclasses import asdict, is_dataclass
from fractions import Fraction
from io import StringIO
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

from merger import DEFAULTS, LABELS, InputError, compare, decimal_text, read_number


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
    raise TypeError(f"Type non sérialisable · {type(value).__name__}")


INPUT_UNITS = {
    "buyer_income": "M€/an", "buyer_shares": "millions", "share_price": "€/action",
    "target_income": "M€/an", "offer_price": "M€", "cash": "%", "debt": "%", "stock": "%",
    "debt_rate": "% avant impôt", "tax_rate": "%", "synergies": "M€/an avant impôt",
    "cash_rate": "% après impôt",
}
CALCULATION_PATHS = ("/api/compare", "/api/analyze", "/api/export")


def export_csv(inputs, result):
    def number(value):
        return "" if value is None else format(float(value), ".16g").replace(".", ",")

    output = StringIO(newline="")
    writer = csv.writer(output, delimiter=";")
    writer.writerow(("Hypothèse", "Unité", "Valeur"))
    for field, label in LABELS.items():
        writer.writerow((label, INPUT_UNITS[field], decimal_text(read_number(inputs, field)).replace(".", ",")))
    writer.writerow(())
    writer.writerow(("Indicateur", "Unité", "100 % dette", "100 % actions", "Mix saisi"))

    scenarios = [result["scenarios"][key] for key in ("debt", "stock", "mix")]
    writer.writerow(("BPA initial", "€/action", *([number(result["eps_before"])] * 3)))
    for label, unit, field in (
        ("BPA après opération", "€/action", "eps_after"),
        ("Écart de BPA", "€/action", "eps_change"),
        ("Écart de BPA", "%", "change_pct"),
        ("Nouvelles actions", "millions", "new_shares"),
        ("Intérêts après impôt", "M€/an", "interest_after_tax"),
        ("Coût d’opportunité de la trésorerie", "M€/an", "cash_cost_after_tax"),
        ("Seuil de financement pour le BPA", "%", "financing_cost_pct"),
        ("Seuil total de synergies après impôt", "M€/an", "breakeven_total"),
        ("Synergies additionnelles après impôt", "M€/an", "breakeven_additional"),
    ):
        writer.writerow((label, unit, *(number(getattr(scenario, field)) for scenario in scenarios)))
    statuses = {"accretive": "Accrétif", "dilutive": "Dilutif", "neutral": "Neutre"}
    writer.writerow(("Effet sur le BPA", "", *(statuses[scenario.status] for scenario in scenarios)))
    writer.writerow(())
    for field, label in (
        ("target", "Contribution de la cible"), ("interest", "Intérêts"),
        ("cash", "Coût de la trésorerie"), ("synergies", "Synergies"),
        ("dilution", "Effet des nouvelles actions"),
    ):
        writer.writerow((label, "€/action", *(number(scenario.bridge[field]) for scenario in scenarios)))
    return "\ufeff" + output.getvalue()


def calculate(path, inputs):
    try:
        result = compare(inputs, include_analysis=path == "/api/analyze")
        if path == "/api/export":
            result = export_csv(inputs, result)
        return {"result": result}
    except InputError as error:
        return {"error": str(error), "fields": error.fields}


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
            self.json_response(400, {"error": "La requête doit contenir les hypothèses du deal."})
            return
        payload = calculate(path, inputs)
        if "error" in payload:
            self.json_response(400, payload)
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
        return {"error": "La requête doit contenir les hypothèses du deal."}

    path = request.get("path")
    if path == "/api/defaults":
        return {"result": DEFAULTS}
    if path in CALCULATION_PATHS:
        return calculate(path, request.get("inputs"))
    return {"error": "Commande du tableau de bord inconnue."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--native-request", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.native_request:
        json.dump(native_request(), sys.stdout, default=encode_value)
        return
    with ThreadingHTTPServer(("127.0.0.1", args.port), DashboardHandler) as server:
        print(f"Simulateur M&A · http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
