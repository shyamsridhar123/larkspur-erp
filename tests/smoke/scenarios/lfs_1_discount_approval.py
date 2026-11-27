"""Live REST and Desk checks; approval-bearing sandbox evidence is retained."""

import ast
import base64
import datetime as dt
import json
import os
import secrets
import shutil
import socket
import struct
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

FIELDS = (
	"custom_discount_approval_status",
	"custom_discount_approved_by",
	"custom_discount_approved_at",
	"custom_discount_approved_tier",
)


class Fixture:
	def __init__(self, ctx):
		self.ctx = ctx
		self.orders = []
		self.created = []
		self.tag = "LFS1-smoke-" + secrets.token_hex(6)

	def create(self, doctype, values):
		status, body = self.ctx.admin.call("POST", f"/api/resource/{doctype}", values)
		assert status == 200, (doctype, status, body)
		self.created.append((doctype, body["data"]["name"]))
		return body["data"]

	def __enter__(self):
		status, body = self.ctx.admin.call(
			"GET",
			"/api/method/frappe.desk.form.load.getdoctype",
			query={"doctype": "Sales Order", "with_parent": 1},
		)
		assert status == 200, (status, body)
		metadata = next(doc for doc in body["docs"] if doc.get("name") == "Sales Order")
		installed = {field["fieldname"] for field in metadata["fields"]}
		assert set(FIELDS) <= installed, (
			"LFS-1 is not installed on the live sandbox: approval fields are missing"
		)
		self.price_list = self.create(
			"Price List", {"price_list_name": self.tag, "currency": "USD", "selling": 1}
		)["name"]
		self.item = self.create(
			"Item",
			{
				"item_code": self.tag,
				"item_name": self.tag,
				"item_group": "All Item Groups",
				"stock_uom": "Nos",
				"is_stock_item": 0,
				"is_sales_item": 1,
			},
		)["name"]
		self.price = self.create(
			"Item Price",
			{"item_code": self.item, "price_list": self.price_list, "price_list_rate": 10000, "uom": "Nos"},
		)
		self.site_date = dt.date.fromisoformat(self.price["creation"][:10])
		self.customer = self.create(
			"Customer",
			{
				"customer_name": self.tag,
				"customer_type": "Company",
				"customer_group": self.ctx.first("Customer Group", [["is_group", "=", 0]], ["name"])["name"],
				"territory": self.ctx.first("Territory", [["is_group", "=", 0]], ["name"])["name"],
			},
		)["name"]
		self.rep = self.ctx.as_role["sales_user"]
		self.manager = self.ctx.as_role["sales_manager"]
		self.director = self.new_user("director-only", ["Sales User", "Sales Director"])
		self.finance = self.new_user("finance", ["Accounts User"])
		return self

	def __exit__(self, exc_type, exc, traceback):
		retained = False
		for name in reversed(self.orders):
			doc = self.get(name)
			if doc["docstatus"] == 1:
				status, body = self.ctx.admin.call(
					"POST", "/api/method/frappe.client.cancel", {"doctype": "Sales Order", "name": name}
				)
				assert status == 200, (status, body)
			if not any(doc.get(field) for field in FIELDS[1:]):
				status, body = self.ctx.admin.call("DELETE", f"/api/resource/Sales Order/{name}")
				assert status in (200, 202), (status, body)
			else:
				retained = True
		for doctype, name in reversed(self.created):
			# Identities and master data referenced by retained approvals remain labelled evidence.
			# Item Prices always go: orders keep their own rates, and a leftover price becomes the first
			# selling price that other scenarios and the goal gate build their orders from.
			if retained and doctype != "Item Price":
				continue
			status, body = self.ctx.admin.call("GET", f"/api/resource/{doctype}/{name}")
			if status == 404:
				continue
			assert status == 200, (status, body)
			status, body = self.ctx.admin.call("DELETE", f"/api/resource/{doctype}/{name}")
			assert status in (200, 202), (status, body)

	def new_user(self, label, roles):
		# One standing user per label, reused across runs. Retained approvals keep their identities
		# (D10), so per-run users were never deleted, and a new set each run tripped Frappe's limit of
		# 60 new users per hour on the live site. Each run resets the password and the roles.
		password = secrets.token_urlsafe(24)
		email = f"lfs1-smoke-{label}@example.invalid".lower()
		values = {
			"first_name": label,
			"user_type": "System User",
			"send_welcome_email": 0,
			"enabled": 1,
			"roles": [{"role": role} for role in roles],
			"new_password": password,
		}
		status, _ = self.ctx.admin.call("GET", f"/api/resource/User/{email}")
		if status == 200:
			status, body = self.ctx.admin.call("PUT", f"/api/resource/User/{email}", values)
		else:
			status, body = self.ctx.admin.call("POST", "/api/resource/User", {"email": email, **values})
		assert status == 200, ("User", status, body)
		return type(self.ctx.admin)(self.ctx.base).login(email, password)

	def get(self, name, session=None):
		return self.ctx.get_doc(session or self.ctx.admin, "Sales Order", name)

	def order(self, pct=0, creator=None, **extra):
		session = creator or self.rep
		delivery = (self.site_date + dt.timedelta(days=7)).isoformat()
		doc = {
			"company": self.ctx.company,
			"customer": self.customer,
			"selling_price_list": self.price_list,
			"transaction_date": self.site_date.isoformat(),
			"delivery_date": delivery,
			"currency": "USD",
			"po_no": f"{self.tag}-{len(self.orders) + 1}",
			"ignore_pricing_rule": 1,
			"apply_discount_on": "Net Total",
			"items": [
				{"item_code": self.item, "qty": 2, "rate": 10000 * (1 - pct / 100), "delivery_date": delivery}
			],
			**extra,
		}
		status, body = session.call("POST", "/api/resource/Sales Order", doc)
		assert status == 200, (status, body)
		self.orders.append(body["data"]["name"])
		return body["data"]

	def submit(self, order, session, allowed=True, message=None):
		# Expected refusals go directly through Session.call, never through a success-only helper.
		status, body = session.call(
			"POST", "/api/method/frappe.client.submit", {"doc": self.get(order["name"], session)}
		)
		assert (status == 200) == allowed, (status, body)
		saved = self.get(order["name"])
		assert saved["docstatus"] == int(allowed), saved
		if not allowed:
			assert status == 417 and body.get("exc_type") == "ValidationError", (status, body)
			assert not saved.get(FIELDS[1]) and not saved.get(FIELDS[2]), saved
			if message:
				assert message in json.dumps(body), body
		elif saved.get(FIELDS[0]) == "Approved":
			assert saved[FIELDS[1]] == session.user and saved[FIELDS[2]], saved
		else:
			assert saved[FIELDS[0]] == "Approval not required", saved
			assert not saved.get(FIELDS[1]) and not saved.get(FIELDS[2]), saved
		return saved

	def update(self, order, session, rate, allowed=True, qty=2):
		before = self.get(order["name"])
		status, body = session.call(
			"POST",
			"/api/method/erpnext.controllers.accounts_controller.update_child_qty_rate",
			{
				"parent_doctype": "Sales Order",
				"parent_doctype_name": order["name"],
				"trans_items": json.dumps(
					[
						{"docname": row["name"], "item_code": row["item_code"], "qty": qty, "rate": rate}
						for row in before["items"]
					]
				),
			},
		)
		assert (status == 200) == allowed, (status, body)
		after = self.get(order["name"])
		assert tuple(after.get(f) for f in FIELDS) == tuple(before.get(f) for f in FIELDS)
		if allowed:
			assert all(row["rate"] == rate and row["qty"] == qty for row in after["items"]), after
		else:
			assert status == 417 and body.get("exc_type") == "ValidationError", (status, body)
			assert after["items"] == before["items"], (before, after)
			assert after["grand_total"] == before["grand_total"], (before, after)
		return after

	def set_price(self, price, **values):
		status, body = self.ctx.admin.call("PUT", f"/api/resource/Item Price/{price['name']}", values)
		assert status == 200, (status, body)


def scenario_low_tier_and_scope(ctx):
	with Fixture(ctx) as f:
		for pct in (0, 9.99, 10, 10.01):
			f.submit(f.order(pct), f.rep, pct <= 10)
		# App hooks must not spill onto other transaction types.
		tree = ast.parse((Path(__file__).resolve().parents[3] / "larkspur" / "hooks.py").read_text())
		hooks = next(
			ast.literal_eval(node.value)
			for node in tree.body
			if isinstance(node, ast.Assign)
			and any(isinstance(target, ast.Name) and target.id == "doc_events" for target in node.targets)
		)
		assert set(hooks) == {"Sales Order"}


def scenario_manager_tier(ctx):
	with Fixture(ctx) as f:
		for pct in (10.01, 19.99, 20, 20.01):
			f.submit(f.order(pct), f.manager, pct <= 20)
		f.submit(f.order(15), f.rep, False)
		f.submit(f.order(10), f.rep)


def scenario_director_tier_and_substitution(ctx):
	with Fixture(ctx) as f:
		user = ctx.get_doc(ctx.admin, "User", f.director.user)
		assert "Sales Manager" not in {r["role"] for r in user["roles"]}
		for pct in (15, 20.01, 34.99, 35, 35.01):
			order = f.order(pct)
			saved = f.submit(order, f.director, pct <= 35, "Finance" if pct > 35 else None)
			if pct <= 35:
				assert saved[FIELDS[3]] == ("manager" if pct <= 20 else "director")


def scenario_creator_separation(ctx):
	with Fixture(ctx) as f:
		for session, pct in ((f.manager, 15), (f.director, 25)):
			f.submit(f.order(pct, session), session, False)
			f.submit(f.order(pct), session)
			f.submit(f.order(10, session), session)


def scenario_combined_measurement(ctx):
	with Fixture(ctx) as f:
		for mode in ("Net Total", "Grand Total"):
			f.submit(f.order(10, apply_discount_on=mode), f.rep)
			f.submit(f.order(10.005, apply_discount_on=mode), f.rep, False)
			f.submit(f.order(20.005, apply_discount_on=mode), f.manager, False)
			f.submit(f.order(35.005, apply_discount_on=mode), f.director, False, "Finance")
			f.submit(f.order(8, additional_discount_percentage=3, apply_discount_on=mode), f.rep, False)
			f.submit(f.order(0, discount_amount=2000, apply_discount_on=mode), f.rep)
		mixed = f.order(20)
		row = mixed["items"][0]
		status, body = f.rep.call(
			"PUT",
			f"/api/resource/Sales Order/{mixed['name']}",
			{"items": [row, {k: v for k, v in {**row, "rate": 12000}.items() if k != "name"}]},
		)
		assert status == 200, (status, body)
		f.submit(mixed, f.rep)
		free = f.order(0)
		status, body = f.rep.call(
			"PUT",
			f"/api/resource/Sales Order/{free['name']}",
			{"items": [{**free["items"][0], "rate": 0, "discount_percentage": 100}]},
		)
		assert status == 200, (status, body)
		f.submit(free, f.rep, False, "Finance")
		# Missing and zero-price references cannot be manufactured from the supplied selling rate.
		missing = f.order()
		status, body = ctx.admin.call("DELETE", f"/api/resource/Item Price/{f.price['name']}")
		assert status in (200, 202), (status, body)
		f.submit(missing, f.rep, False, "Finance")
		price = f.create(
			"Item Price",
			{"item_code": f.item, "price_list": f.price_list, "price_list_rate": 0, "uom": "Nos"},
		)
		f.submit(f.order(), f.rep, False, "Finance")
		f.set_price(price, price_list_rate=10000)
		f.submit(f.order(), f.rep)
		zero_item = f.create(
			"Item",
			{
				"item_code": f.tag + "-zero",
				"item_name": f.tag + "-zero",
				"item_group": "All Item Groups",
				"stock_uom": "Nos",
				"is_stock_item": 0,
				"is_sales_item": 1,
			},
		)
		f.create(
			"Item Price",
			{"item_code": zero_item["name"], "price_list": f.price_list, "price_list_rate": 0, "uom": "Nos"},
		)
		mixed = f.order()
		status, body = f.rep.call(
			"PUT",
			f"/api/resource/Sales Order/{mixed['name']}",
			{
				"items": [
					mixed["items"][0],
					{
						"item_code": zero_item["name"],
						"qty": 1,
						"rate": 0,
						"delivery_date": mixed["delivery_date"],
					},
				]
			},
		)
		assert status == 200, (status, body)
		f.submit(mixed, f.rep, False, "Finance")
		for field, value in (("qty", -1), ("rate", -1), ("qty", float("inf"))):
			order = f.order()
			status, body = f.rep.call(
				"PUT",
				f"/api/resource/Sales Order/{order['name']}",
				{"items": [{**order["items"][0], field: value}]},
			)
			if status == 200:
				f.submit(order, f.rep, False, "Finance")
			else:
				assert status in (400, 417, 422) and body.get("exc_type"), (status, body)
				assert f.get(order["name"])["docstatus"] == 0
		f.set_price(
			price,
			valid_from=(f.site_date - dt.timedelta(days=60)).isoformat(),
			valid_upto=(f.site_date - dt.timedelta(days=1)).isoformat(),
		)
		current = f.create(
			"Item Price",
			{
				"item_code": f.item,
				"price_list": f.price_list,
				"price_list_rate": 20000,
				"uom": "Nos",
				"valid_from": f.site_date.isoformat(),
			},
		)
		backdate = (f.site_date - dt.timedelta(days=30)).isoformat()
		f.submit(f.order(transaction_date=backdate), f.director, False, "Finance")
		f.set_price(current, price_list_rate=10000)
		f.submit(f.order(transaction_date=backdate), f.rep)
		negotiated_price = f.create(
			"Item Price",
			{
				"item_code": f.item,
				"price_list": f.price_list,
				"customer": f.customer,
				"price_list_rate": 8000,
				"uom": "Nos",
				"valid_from": f.site_date.isoformat(),
			},
		)
		f.submit(f.order(20, transaction_date=backdate), f.rep)
		uom = f.create("UOM", {"uom_name": f.tag + "-box"})["name"]
		item = ctx.get_doc(ctx.admin, "Item", f.item)
		status, body = ctx.admin.call(
			"PUT",
			f"/api/resource/Item/{f.item}",
			{"uoms": [*item["uoms"], {"uom": uom, "conversion_factor": 2}]},
		)
		assert status == 200, (status, body)
		f.create(
			"Item Price",
			{"item_code": f.item, "price_list": f.price_list, "price_list_rate": 17000, "uom": uom},
		)
		box = {
			"item_code": f.item,
			"uom": uom,
			"conversion_factor": 2,
			"qty": 2,
			"rate": 13600,
			"delivery_date": mixed["delivery_date"],
		}
		negotiated = f.order(items=[box])
		f.submit(negotiated, f.rep, False)
		f.submit(negotiated, f.manager)
		f.submit(f.order(items=[{**box, "rate": 16000}]), f.rep)
		# Retire the unpacked customer price first. ERPNext takes the first fitting price in
		# valid_from order, and two customer prices valid from the same day tie.
		status, body = ctx.admin.call("DELETE", f"/api/resource/Item Price/{negotiated_price['name']}")
		assert status in (200, 202), (status, body)
		f.create(
			"Item Price",
			{
				"item_code": f.item,
				"price_list": f.price_list,
				"price_list_rate": 7000,
				"uom": "Nos",
				"customer": f.customer,
				"packing_unit": 4,
			},
		)
		f.submit(f.order(items=[{**box, "rate": 12600}]), f.manager)
		f.submit(f.order(items=[{**box, "qty": 3, "rate": 12600}]), f.manager, False)
		currency = f.create(
			"Currency", {"currency_name": f.tag, "enabled": 1, "fraction": "Cent", "fraction_units": 100}
		)["name"]
		foreign = f.create(
			"Price List", {"price_list_name": f.tag + "-foreign", "currency": currency, "selling": 1}
		)["name"]
		f.create(
			"Currency Exchange",
			{
				"date": f.site_date.isoformat(),
				"from_currency": currency,
				"to_currency": "USD",
				"exchange_rate": 2,
				"for_selling": 1,
			},
		)
		f.create(
			"Item Price",
			{"item_code": f.item, "price_list": foreign, "price_list_rate": 5000, "uom": "Nos"},
		)
		f.submit(f.order(10, selling_price_list=foreign), f.rep)


class Desk:
	"""Drive an installed headless Chrome/Edge over CDP using only the standard library."""

	def __init__(self, ctx, session):
		self.ctx, self.session = ctx, session
		self.counter = 0
		self.process = None
		self.sock = None
		self.temp = tempfile.TemporaryDirectory(prefix="lfs1-desk-", ignore_cleanup_errors=True)

	def __enter__(self):
		candidates = [
			shutil.which(name) for name in ("chromium", "chromium-browser", "google-chrome", "msedge")
		]
		for root in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
			for relative in (
				r"Microsoft\Edge\Application\msedge.exe",
				r"Google\Chrome\Application\chrome.exe",
			):
				candidates.append(str(Path(os.environ.get(root, "")) / relative))
		browser = next((p for p in candidates if p and Path(p).is_file()), None)
		assert browser, "Desk smoke requires an installed Chrome or Edge; no browser dependency is installed"
		try:
			self.process = subprocess.Popen(
				[
					browser,
					"--headless",
					"--no-first-run",
					"--remote-debugging-port=0",
					f"--user-data-dir={self.temp.name}",
					"about:blank",
				],
				stdout=subprocess.DEVNULL,
				stderr=subprocess.DEVNULL,
			)
			active = Path(self.temp.name) / "DevToolsActivePort"
			deadline = time.monotonic() + 30
			while not active.exists() and time.monotonic() < deadline:
				assert self.process.poll() is None, "Desk browser exited before becoming ready"
				time.sleep(0.1)
			port = int(active.read_text().splitlines()[0])
			with urllib.request.urlopen(f"http://localhost:{port}/json/list", timeout=10) as response:
				target = next(t for t in json.load(response) if t["type"] == "page")
			from urllib.parse import urlsplit

			url = urlsplit(target["webSocketDebuggerUrl"])
			self.sock = socket.create_connection((url.hostname, url.port), timeout=30)
			key = base64.b64encode(secrets.token_bytes(16)).decode()
			self.sock.sendall(
				(
					f"GET {url.path} HTTP/1.1\r\nHost: localhost:{port}\r\n"
					"Upgrade: websocket\r\nConnection: Upgrade\r\n"
					f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
				).encode()
			)
			header = b""
			while not header.endswith(b"\r\n\r\n"):
				header += self.read(1)
			# RFC 6455 fixes the status code, not the reason phrase; Chrome's DevTools server
			# answers "101 WebSocket Protocol Handshake".
			assert header.split(b" ", 2)[1:2] == [b"101"], header
			self.command("Network.enable")
			cookies = [
				{"name": cookie.name, "value": cookie.value, "url": self.ctx.base, "path": cookie.path}
				for handler in self.session.op.handlers
				if hasattr(handler, "cookiejar")
				for cookie in handler.cookiejar
			]
			assert cookies, "Finance login did not provide browser cookies"
			self.command("Network.setCookies", {"cookies": cookies})
			return self
		except BaseException:
			self.__exit__(None, None, None)
			raise

	def __exit__(self, *exc):
		if self.sock:
			self.sock.close()
		if self.process:
			self.process.terminate()
			self.process.wait(timeout=20)
		self.temp.cleanup()

	def read(self, length):
		data = b""
		while len(data) < length:
			part = self.sock.recv(length - len(data))
			assert part, "Desk browser disconnected"
			data += part
		return data

	def command(self, method, params=None):
		self.counter += 1
		payload = json.dumps({"id": self.counter, "method": method, "params": params or {}}).encode()
		mask = secrets.token_bytes(4)
		length = len(payload)
		header = (
			bytes([0x81, 0x80 | length]) if length < 126 else bytes([0x81, 0xFE]) + struct.pack("!H", length)
		)
		self.sock.sendall(header + mask + bytes(v ^ mask[i % 4] for i, v in enumerate(payload)))
		while True:
			first, second = self.read(2)
			length = second & 127
			if length == 126:
				length = struct.unpack("!H", self.read(2))[0]
			elif length == 127:
				length = struct.unpack("!Q", self.read(8))[0]
			assert first & 0x80 and first & 15 == 1, "Unsupported CDP WebSocket frame"
			message = json.loads(self.read(length))
			if message.get("id") == self.counter:
				assert "error" not in message, message
				return message["result"]

	def evidence(self, order):
		self.command("Page.navigate", {"url": f"{self.ctx.base}/app/sales-order/{order['name']}"})
		expression = """(() => {
			if (!window.cur_frm || cur_frm.doc.name !== NAME || !cur_frm.fields_dict.custom_discount_approved_by) return null;
			const fields = FIELDS;
			return {values: fields.map(f => cur_frm.doc[f] || null),
				readonly: fields.map(f => Boolean(cur_frm.fields_dict[f].df.read_only)),
				visible: fields.slice(0,3).map(f => cur_frm.fields_dict[f].$wrapper.is(':visible')),
				labels: fields.slice(0,3).map(f => cur_frm.fields_dict[f].df.label)};
		})()""".replace("NAME", json.dumps(order["name"])).replace("FIELDS", json.dumps(FIELDS))
		deadline = time.monotonic() + 60
		while time.monotonic() < deadline:
			result = self.command("Runtime.evaluate", {"expression": expression, "returnByValue": True})
			assert "exceptionDetails" not in result, result
			value = result["result"].get("value")
			if value:
				assert value["values"] == [order.get(f) or None for f in FIELDS], value
				assert all(value["readonly"]), value
				# The status always shows. Frappe hides empty read-only fields, so an order that needed
				# no approval shows no approver or time (D9); any field that has a value must show.
				assert value["visible"][0], value
				shown = zip(value["values"][:3], value["visible"], strict=True)
				assert all(seen or not v for v, seen in shown), value
				assert all("submission" in label.lower() for label in value["labels"]), value
				return
			time.sleep(0.25)
		raise AssertionError("Finance's running Desk form did not load the requested order")


def scenario_evidence_and_finance(ctx):
	with Fixture(ctx) as f:
		order = f.order(15)
		status, body = f.rep.call(
			"PUT",
			f"/api/resource/Sales Order/{order['name']}",
			dict(zip(FIELDS, ("Approved", f.manager.user, "2000-01-01 00:00:00", "director"), strict=True)),
		)
		assert status == 200, (status, body)
		assert not any(f.get(order["name"]).get(field) for field in FIELDS)
		f.submit(order, f.rep, False)
		control = f.submit(f.order(10), f.rep)
		approved = f.submit(order, f.manager)
		evidence = [approved.get(field) for field in FIELDS]
		# Before the desk opens: Desk shares this session's cookies with the browser, and the desk then
		# adds a CSRF token to the session, so a later write would fail CSRF before permissions.
		status, body = f.finance.call(
			"PUT", f"/api/resource/Sales Order/{order['name']}", {FIELDS[1]: f.rep.user}
		)
		assert status == 403, (status, body)
		with Desk(ctx, f.finance) as desk:
			for doc in (control, approved):
				finance = f.get(doc["name"], f.finance)
				assert [finance.get(field) for field in FIELDS] == [doc.get(field) for field in FIELDS]
				desk.evidence(finance)
			for rate in (9500, 8500):
				updated = f.update(approved, f.manager, rate)
				assert [updated.get(field) for field in FIELDS] == evidence
				desk.evidence(f.get(updated["name"], f.finance))
		status, body = f.manager.call(
			"PUT",
			f"/api/resource/Sales Order/{order['name']}",
			{FIELDS[1]: f.rep.user, FIELDS[3]: "director"},
		)
		assert status == 200, (status, body)
		assert [f.get(order["name"]).get(field) for field in FIELDS] == evidence


def scenario_lifecycle_and_activation(ctx):
	with Fixture(ctx) as f:
		manager = f.submit(f.order(15), f.manager)
		director = f.submit(f.order(25), f.director)
		none = f.submit(f.order(0), f.rep)
		for doc, session, rate in (
			(manager, f.manager, 8500),
			(director, f.director, 7500),
			(none, f.manager, 9500),
		):
			f.update(doc, session, rate)
		f.update(manager, f.manager, 7500, False, qty=3)
		f.update(manager, f.director, 7500, False, qty=3)
		f.update(director, f.director, 7500, qty=3)
		f.update(none, f.manager, 8500, False)
		f.update(none, f.manager, 9500)
		for doc, rates in ((manager, (9500, 8500)), (director, (8500, 9500, 7500))):
			for rate in rates:
				f.update(doc, f.manager, rate)
		f.set_price(f.price, price_list_rate=20000)
		f.update(manager, f.manager, 8500, False, qty=4)
		f.set_price(f.price, price_list_rate=10000)
		f.update(manager, f.manager, 8500, qty=4)
		f.update(manager, f.manager, -1, False)
		f.update(manager, f.manager, 8500, qty=4)
		before = f.get(manager["name"])
		status, body = f.rep.call(
			"POST", "/api/method/frappe.client.cancel", {"doctype": "Sales Order", "name": manager["name"]}
		)
		assert status == 200, (status, body)
		cancelled = f.get(manager["name"], f.finance)
		assert [cancelled.get(field) for field in FIELDS] == [before.get(field) for field in FIELDS]
		status, body = f.rep.call("DELETE", f"/api/resource/Sales Order/{manager['name']}")
		assert status == 417 and "retain" in json.dumps(body).lower(), (status, body)
		amendment = f.order(15, amended_from=manager["name"])
		assert not any(amendment.get(field) for field in FIELDS)
		f.submit(amendment, f.rep, False)
		f.submit(amendment, f.manager)
		control = f.submit(f.order(0), f.rep)
		status, body = f.rep.call(
			"POST", "/api/method/frappe.client.cancel", {"doctype": "Sales Order", "name": control["name"]}
		)
		assert status == 200, (status, body)
		status, body = f.rep.call("DELETE", f"/api/resource/Sales Order/{control['name']}")
		assert status in (200, 202), (status, body)
		f.orders.remove(control["name"])
		# Backdated drafts are gated immediately, not grandfathered by their transaction date.
		f.submit(
			f.order(15, transaction_date=(f.site_date - dt.timedelta(days=30)).isoformat()), f.rep, False
		)
		f.submit(f.order(10), f.rep)
		# Remove authority only from the isolated director, never a shared persona.
		status, body = ctx.admin.call(
			"PUT", f"/api/resource/User/{f.director.user}", {"roles": [{"role": "Sales User"}]}
		)
		assert status == 200, (status, body)
		f.update(director, f.rep, 7500)
