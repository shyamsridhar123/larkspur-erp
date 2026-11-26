"""Smoke tests against the live Larkspur sandbox (stdlib only).

    python tests/smoke/run.py            # all scenarios
    python tests/smoke/run.py LFS-1      # base checks plus scenarios whose module name starts with lfs_1

Scenario modules live in tests/smoke/scenarios/. Each defines functions named
scenario_<name>(ctx) that raise AssertionError on failure. ctx gives logged-in
sessions for Administrator and the three sandbox personas, plus helpers.
Exit code 0 only when every selected scenario passes.
"""

from __future__ import annotations

import datetime as dt
import http.cookiejar
import importlib.util
import json
import os
import re
import sys
import traceback
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
COMPANY = "Larkspur Field Supply Co."
PERSONAS = {
    "sales_user": "mara.quill@larkspur.example",
    "sales_manager": "theo.brandt@larkspur.example",
    "sales_director": "ines.okafor@larkspur.example",
}


def load_env() -> dict[str, str]:
    env: dict[str, str] = {}
    for name in (".env.example", ".env"):  # .env overrides the example
        p = REPO / "sandbox" / name
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                m = re.match(r"^([A-Z_]+)=(.*)$", line.strip())
                if m:
                    env[m.group(1)] = m.group(2)
    env.update({k: v for k, v in os.environ.items() if k in env})
    return env


class Session:
    def __init__(self, base: str):
        self.base = base
        self.op = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.user = None

    def call(self, method: str, path: str, data=None, query=None):
        url = self.base + urllib.parse.quote(path, safe="/")
        if query:
            url += "?" + urllib.parse.urlencode(query)
        body = json.dumps(data).encode() if data is not None else None
        req = urllib.request.Request(url, data=body, method=method, headers={
            "Content-Type": "application/json", "Accept": "application/json"})
        try:
            with self.op.open(req, timeout=120) as resp:
                raw = resp.read()
                return resp.status, (json.loads(raw) if raw else {})
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                return e.code, json.loads(raw)
            except ValueError:
                return e.code, {"raw": raw[:300].decode("utf-8", "replace")}

    def login(self, usr: str, pwd: str) -> "Session":
        status, body = self.call("POST", "/api/method/login", {"usr": usr, "pwd": pwd})
        assert status == 200, f"login {usr}: {status} {str(body)[:200]}"
        self.user = usr
        return self


class Ctx:
    """What a scenario gets: sessions, firm constants, and order helpers."""

    company = COMPANY

    def __init__(self, base: str, env: dict[str, str]):
        self.base = base
        self.admin = Session(base).login("Administrator", env["ADMIN_PASSWORD"])
        pwd = env.get("PERSONA_PASSWORD", "")
        self.as_role = {k: Session(base).login(v, pwd) for k, v in PERSONAS.items()}

    def first(self, doctype: str, filters: list, fields: list[str]) -> dict:
        status, body = self.admin.call("GET", f"/api/resource/{doctype}", query={
            "filters": json.dumps(filters), "fields": json.dumps(fields), "limit_page_length": 1})
        assert status == 200 and body.get("data"), f"no {doctype} matching {filters}"
        return body["data"][0]

    def order_inputs(self) -> dict:
        price = self.first("Item Price", [["selling", "=", 1], ["price_list_rate", ">", 0]],
                           ["item_code", "price_list"])
        customer = self.first("Customer", [["disabled", "=", 0]], ["name"])["name"]
        warehouse = self.first("Warehouse", [["company", "=", COMPANY], ["is_group", "=", 0]], ["name"])["name"]
        return {"price": price, "customer": customer, "warehouse": warehouse}

    def make_order(self, session: Session, discount_pct: float, qty: int = 4, **extra) -> dict:
        inp = self.order_inputs()
        delivery = (dt.date.today() + dt.timedelta(days=7)).isoformat()
        doc = {
            "company": COMPANY, "customer": inp["customer"], "delivery_date": delivery,
            "selling_price_list": inp["price"]["price_list"], "apply_discount_on": "Grand Total",
            "additional_discount_percentage": discount_pct,
            "items": [{"item_code": inp["price"]["item_code"], "qty": qty,
                       "delivery_date": delivery, "warehouse": inp["warehouse"]}],
        }
        doc.update(extra)
        status, body = session.call("POST", "/api/resource/Sales Order", doc)
        assert status == 200, f"create Sales Order ({discount_pct}%): {status} {str(body)[:300]}"
        return body["data"]

    def get_doc(self, session: Session, doctype: str, name: str) -> dict:
        status, body = session.call("GET", f"/api/resource/{doctype}/{name}")
        assert status == 200, f"get {doctype} {name}: {status}"
        return body["data"]

    def submit(self, session: Session, doctype: str, name: str):
        doc = self.get_doc(session, doctype, name)
        return session.call("POST", "/api/method/frappe.client.submit", {"doc": doc})


def base_checks(ctx: Ctx) -> None:
    status, body = Session(ctx.base).call("GET", "/api/method/ping")
    assert status == 200 and body.get("message") == "pong", f"ping {status}"
    status, body = ctx.admin.call("GET", "/api/method/frappe.utils.change_log.get_versions")
    assert status == 200 and "larkspur" in (body.get("message") or {}), "larkspur app not installed"
    status, _ = ctx.admin.call("GET", f"/api/resource/Company/{COMPANY}")
    assert status == 200, "company missing"


def discover(selector: str | None):
    mods = []
    for path in sorted((HERE / "scenarios").glob("*.py")):
        if path.name.startswith("_"):
            continue
        if selector and not path.stem.startswith(selector.lower().replace("-", "_")):
            continue
        spec = importlib.util.spec_from_file_location(f"smoke_{path.stem}", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mods.append(mod)
    return [(f"{m.__name__}.{n}", getattr(m, n)) for m in mods for n in sorted(dir(m)) if n.startswith("scenario_")]


def main(argv: list[str]) -> int:
    env = load_env()
    base = f"http://localhost:{env.get('HTTP_PORT', '8088')}"
    results = []
    try:
        ctx = Ctx(base, env)
        base_checks(ctx)
        results.append(("base_checks", True, ""))
    except Exception as e:  # report and stop: nothing else can run
        print(f"FAIL  base_checks: {type(e).__name__}: {e}")
        return 1
    for name, fn in discover(argv[1] if len(argv) > 1 else None):
        try:
            fn(ctx)
            results.append((name, True, ""))
        except Exception as e:  # keep going, report every scenario
            results.append((name, False, f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=2)}"))
    failed = 0
    for name, ok, detail in results:
        print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else f"\n      {detail}"))
        failed += not ok
    print(f"\n{len(results) - failed}/{len(results)} smoke checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
