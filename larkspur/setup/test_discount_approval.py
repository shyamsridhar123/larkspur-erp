"""Real-framework boundaries. Run only on a disposable Bench test site.

HTTP checks commit isolated fixtures so a separate request transaction can see
them. Approval-bearing records intentionally survive until the site is discarded.
"""

import json
import multiprocessing
import os
import secrets
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from decimal import Decimal
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIServer, make_server

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, get_datetime, now_datetime, today
from frappe.utils.password import get_encryption_key
from frappe.utils.response import json_handler

from larkspur.discount_approval import FIELDS, measure_discount, reference_rate
from larkspur.setup import firm
from larkspur.setup.discount_approval import setup_discount_approval


class _ThreadedServer(ThreadingMixIn, WSGIServer):
	daemon_threads = True


def _serve(site, sites_path, ready):
	from frappe.app import application

	frappe.destroy()
	os.chdir(sites_path)
	# The application's normal site dispatch, authentication and transaction handling run unmodified.
	with make_server("127.0.0.1", 0, application, server_class=_ThreadedServer) as server:
		ready.put(server.server_port)
		server.serve_forever()


class TestDiscountApproval(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		if not frappe.is_setup_complete():
			firm.bootstrap()
		firm._ensure_company()
		firm._ensure_role("Sales Director")
		setup_discount_approval()
		cls.site = frappe.local.site
		cls.sites_path = frappe.local.sites_path
		# A fresh site (CI) has no encryption key yet. Write it now so the server process reads the
		# same key; otherwise each process makes its own and API secrets fail to decrypt.
		get_encryption_key()
		ready = multiprocessing.Queue()
		cls.server = multiprocessing.Process(target=_serve, args=(cls.site, cls.sites_path, ready))
		cls.server.start()
		try:
			cls.port = ready.get(timeout=30)
			request = urllib.request.Request(
				f"http://127.0.0.1:{cls.port}/api/method/ping",
				headers={"X-Frappe-Site-Name": cls.site},
			)
			with urllib.request.urlopen(request, timeout=30) as response:
				assert json.load(response)["message"] == "pong"
		except BaseException:
			cls.server.terminate()
			cls.server.join(timeout=10)
			raise

	@classmethod
	def tearDownClass(cls):
		try:
			cls.server.terminate()
			cls.server.join(timeout=10)
		finally:
			super().tearDownClass()

	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		self.tag = "LFS1-" + secrets.token_hex(6)
		self.tokens = {}
		self.rep = self.user("rep", ["Sales User"])
		self.manager = self.user("manager", ["Sales User", "Sales Manager"])
		self.director = self.user("director", ["Sales User", "Sales Director"])
		self.finance = self.user("finance", ["Accounts User"])
		self.outsider = self.user("outsider", [])
		self.role_only = self.user("role-only", ["Sales Director"])
		self.price_list = (
			frappe.get_doc(
				{"doctype": "Price List", "price_list_name": self.tag, "selling": 1, "currency": "USD"}
			)
			.insert()
			.name
		)
		self.item = (
			frappe.get_doc(
				{
					"doctype": "Item",
					"item_code": self.tag,
					"item_name": self.tag,
					"item_group": "All Item Groups",
					"stock_uom": "Nos",
					"is_stock_item": 0,
					"is_sales_item": 1,
				}
			)
			.insert()
			.name
		)
		self.price = self.add_price(10000)
		self.customer = (
			frappe.get_doc(
				{
					"doctype": "Customer",
					"customer_name": self.tag,
					"customer_type": "Company",
					"customer_group": frappe.db.get_value("Customer Group", {"is_group": 0}, "name"),
					"territory": frappe.db.get_value("Territory", {"is_group": 0}, "name"),
				}
			)
			.insert()
			.name
		)

	def tearDown(self):
		frappe.set_user("Administrator")
		super().tearDown()

	def user(self, label, roles, profile=None):
		email = f"{self.tag}-{label}@example.invalid".lower()
		key, secret = secrets.token_hex(12), secrets.token_hex(20)
		user = frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": label,
				"send_welcome_email": 0,
				"user_type": "System User",
				"roles": [{"role": role} for role in roles],
				"role_profiles": [{"role_profile": profile}] if profile else [],
				"api_key": key,
				"api_secret": secret,
			}
		).insert()
		self.addCleanup(self.delete_user, user.name)
		self.tokens[user.name] = f"token {key}:{secret}"
		return user.name

	def remove_roles(self, user, *roles):
		# After it responds, the test server writes the caller's session fields to its User row
		# (Frappe's after_response session.update). A role change right after a request can meet that
		# write and fail with MariaDB 1020 "Record has changed since last read", so retry it.
		for _attempt in range(10):
			try:
				with self.actor("Administrator"):
					frappe.get_doc("User", user).remove_roles(*roles)
				return
			except frappe.QueryDeadlockError:
				frappe.db.rollback()
				time.sleep(0.5)
		self.fail(f"could not remove {roles} from {user}")

	@staticmethod
	def delete_user(name):
		# http() commits fixtures for the server process, so users outlive the test unless removed
		# here. Leaked users trip Frappe's limit of 60 new users per hour on the next runs.
		frappe.set_user("Administrator")
		if frappe.db.exists("User", name):
			frappe.delete_doc("User", name, force=True, ignore_permissions=True)
			frappe.db.commit()  # nosemgrep

	@contextmanager
	def actor(self, user):
		previous = frappe.session.user
		frappe.set_user(user)
		try:
			yield
		finally:
			frappe.set_user(previous)

	def add_price(self, rate, **extra):
		return frappe.get_doc(
			{
				"doctype": "Item Price",
				"item_code": self.item,
				"price_list": self.price_list,
				"price_list_rate": rate,
				"uom": "Nos",
				**extra,
			}
		).insert()

	def order(self, discount=0, creator=None, header=False, **extra):
		with self.actor(creator or self.rep):
			return frappe.get_doc(
				{
					"doctype": "Sales Order",
					"company": firm.COMPANY,
					"customer": self.customer,
					"selling_price_list": self.price_list,
					"currency": "USD",
					"transaction_date": today(),
					"delivery_date": add_days(today(), 7),
					"ignore_pricing_rule": 1,
					"apply_discount_on": "Net Total",
					"additional_discount_percentage": discount if header else 0,
					"items": [
						{
							"item_code": self.item,
							"qty": 2,
							"rate": 10000 if header else 10000 * (1 - discount / 100),
							"delivery_date": add_days(today(), 7),
						}
					],
					**extra,
				}
			).insert()

	def submit(self, doc, user, allowed=True):
		with self.actor(user):
			if allowed:
				doc.submit()
			else:
				with self.assertRaises(frappe.ValidationError):
					doc.submit()
		doc.reload()
		self.assertEqual(doc.docstatus, int(allowed))
		if not allowed:
			self.assertFalse(doc.get(FIELDS[1]))
		return doc

	def evidence(self, doc):
		doc.reload()
		return tuple(doc.get(field) for field in FIELDS)

	def http(self, user, path, data=None, method="POST"):
		# Separate process + committed fixtures exercise real HTTP transaction rollback.
		frappe.db.commit()  # nosemgrep
		result = self.request(user, path, data, method)
		frappe.db.rollback()
		return result

	def request(self, user, path, data=None, method="POST"):
		headers = {"Content-Type": "application/json", "X-Frappe-Site-Name": self.site}
		if user:
			headers["Authorization"] = self.tokens[user]
		request = urllib.request.Request(
			f"http://127.0.0.1:{self.port}{path}",
			data=json.dumps(data, default=json_handler).encode() if data is not None else None,
			headers=headers,
			method=method,
		)
		try:
			with urllib.request.urlopen(request, timeout=60) as response:
				result = response.status, json.load(response)
		except urllib.error.HTTPError as error:
			result = error.code, json.load(error)
		return result

	def update(self, doc, user, rate, allowed=True, qty=2):
		before = frappe.get_doc("Sales Order", doc.name).as_dict()
		status, body = self.http(
			user,
			"/api/method/erpnext.controllers.accounts_controller.update_child_qty_rate",
			{
				"parent_doctype": "Sales Order",
				"parent_doctype_name": doc.name,
				"trans_items": json.dumps(
					[
						{"docname": row.name, "item_code": row.item_code, "qty": qty, "rate": rate}
						for row in doc.items
					]
				),
			},
		)
		self.assertEqual(status == 200, allowed, body)
		doc.reload()
		if allowed:
			for row in doc.items:
				self.assertEqual(row.rate, rate)
				self.assertEqual(row.qty, qty)
		else:
			self.assertIn("ValidationError", body.get("exc_type", ""))
			after = doc.as_dict()
			for field in ("net_total", "grand_total", *FIELDS):
				self.assertEqual(after.get(field), before.get(field))
			self.assertEqual(after["items"], before["items"])

	def test_discount_measurement_boundary(self):
		for mode in ("Net Total", "Grand Total"):
			for pct, expected in ((0, 0), (10, 1000), (10.005, 1001), (20.005, 2001), (35.005, 3501)):
				with self.subTest(mode=mode, pct=pct):
					doc = self.order(pct, header=True, apply_discount_on=mode)
					self.assertEqual(measure_discount(doc), expected)
			doc = self.order(5, header=True, apply_discount_on=mode)
			doc.items[0].rate = 9000
			doc.save()
			self.assertEqual(measure_discount(doc), 1450)
			doc.additional_discount_percentage = 0
			doc.discount_amount = 2000
			doc.save()
			self.assertEqual(measure_discount(doc), 2000)
		doc = self.order()
		doc.items[0].rate = 8000
		doc.items[0].price_list_rate = 1
		doc.items[0].net_amount = 20000
		self.assertEqual(measure_discount(doc), 2000)
		doc.append("items", {**doc.items[0].as_dict(), "name": None, "rate": 12000})
		self.assertEqual(measure_discount(doc), 1000)
		doc.items[0].rate = 0
		self.assertEqual(measure_discount(doc), 5000)
		for field, values in (("qty", (-1, float("nan"), float("inf"))), ("rate", (-1, float("-inf")))):
			for value in values:
				bad = self.order()
				bad.items[0].set(field, value)
				self.assertEqual(measure_discount(bad), -1)
				before = frappe.get_doc("Sales Order", bad.name).as_dict()
				status, body = self.http(self.rep, "/api/method/frappe.client.submit", {"doc": bad.as_dict()})
				self.assertGreaterEqual(status, 400, body)
				self.assertTrue(body.get("exc_type"), body)
				bad.reload()
				self.assertEqual(bad.docstatus, 0)
				self.assertEqual(bad.as_dict()["items"], before["items"])
				self.assertFalse(bad.get(FIELDS[1]))
		for field, value in (
			("additional_discount_percentage", 100.000001),
			("discount_amount", 20000.000001),
		):
			bad = self.order()
			bad.set(field, value)
			self.assertEqual(measure_discount(bad), -1)
		zero = self.order()
		zero.items[0].qty = 0
		self.assertEqual(measure_discount(zero), -1)
		zero.append("items", {**zero.items[0].as_dict(), "name": None, "qty": 1})
		self.assertEqual(measure_discount(zero), 0)
		count = frappe.db.count("Item Price", {"item_code": self.item})
		missing = self.order()
		frappe.delete_doc("Item Price", self.price.name)
		self.assertEqual(measure_discount(missing), -1)
		self.submit(missing, self.rep, allowed=False)
		self.assertEqual(frappe.db.count("Item Price", {"item_code": self.item}), count - 1)
		self.price = self.add_price(0)
		self.assertEqual(measure_discount(missing), -1)
		self.price.price_list_rate = 10000
		self.price.save()
		self.submit(self.order(10), self.rep)
		# A zero-reference row invalidates a mixed order even with a positive denominator.
		other = frappe.copy_doc(frappe.get_doc("Item", self.item))
		other.item_code = self.tag + "-zero"
		other.item_name = other.item_code
		other.insert()
		frappe.get_doc(
			{
				"doctype": "Item Price",
				"item_code": other.name,
				"price_list": self.price_list,
				"price_list_rate": 0,
			}
		).insert()
		mixed = self.order()
		mixed.append(
			"items", {"item_code": other.name, "qty": 1, "rate": 0, "delivery_date": mixed.delivery_date}
		)
		mixed.save()
		self.assertEqual(measure_discount(mixed), -1)
		self.submit(mixed, self.rep, allowed=False)
		# Inclusive taxes use the same ERPNext tax-exclusive normalization on both copies.
		account = (
			frappe.get_doc(
				{
					"doctype": "Account",
					"account_name": self.tag + " tax",
					"company": firm.COMPANY,
					"parent_account": frappe.db.get_value(
						"Account", {"company": firm.COMPANY, "root_type": "Liability", "is_group": 1}, "name"
					),
					"account_type": "Tax",
				}
			)
			.insert()
			.name
		)
		for inclusive in (0, 1):
			taxed = self.order(
				10,
				taxes=[
					{
						"charge_type": "On Net Total",
						"account_head": account,
						"description": account,
						"rate": 10,
						"included_in_print_rate": inclusive,
					}
				],
			)
			self.assertEqual(measure_discount(taxed), 1000)
		# Packing quantity and row/stock-UOM precedence use the same read-side resolver.
		self.price.packing_unit = 2
		self.price.save()
		self.add_price(9000)
		row_order = self.order()
		self.assertEqual(reference_rate(row_order, row_order.items[0], now_datetime().date()), Decimal(10000))
		row_order.items[0].qty = 3
		self.assertEqual(reference_rate(row_order, row_order.items[0], now_datetime().date()), Decimal(9000))
		uom = self.tag + "-box"
		frappe.get_doc({"doctype": "UOM", "uom_name": uom}).insert()
		item = frappe.get_doc("Item", self.item)
		item.append("uoms", {"uom": uom, "conversion_factor": 2})
		item.save()
		self.add_price(17000, uom=uom)
		row_order.items[0].uom = uom
		row_order.items[0].conversion_factor = 2
		row_order.items[0].qty = 2
		self.assertEqual(reference_rate(row_order, row_order.items[0], now_datetime().date()), Decimal(17000))
		self.add_price(8000, customer=self.customer)
		self.assertEqual(reference_rate(row_order, row_order.items[0], now_datetime().date()), Decimal(16000))
		# A separate currency has an isolated explicit exchange entry; shared rates stay untouched.
		currency = self.tag
		frappe.get_doc(
			{
				"doctype": "Currency",
				"currency_name": currency,
				"enabled": 1,
				"fraction": "Cent",
				"fraction_units": 100,
			}
		).insert()
		frappe.get_doc(
			{
				"doctype": "Currency Exchange",
				"date": today(),
				"from_currency": currency,
				"to_currency": "USD",
				"exchange_rate": 2,
				"for_selling": 1,
			}
		).insert()
		foreign_list = frappe.get_doc(
			{
				"doctype": "Price List",
				"price_list_name": self.tag + "-foreign",
				"currency": currency,
				"selling": 1,
			}
		).insert()
		frappe.get_doc(
			{
				"doctype": "Item Price",
				"item_code": self.item,
				"price_list": foreign_list.name,
				"price_list_rate": 16000,
				"uom": uom,
			}
		).insert()
		row_order.selling_price_list = foreign_list.name
		self.assertEqual(reference_rate(row_order, row_order.items[0], now_datetime().date()), Decimal(32000))
		# Unexpected resolver errors must propagate, not be reclassified as missing prices.
		invalid = self.order()
		invalid.selling_price_list = self.tag + "-absent"
		with self.assertRaises(frappe.DoesNotExistError):
			measure_discount(invalid)

	def test_identity_roles_and_creator_boundary(self):
		profile = frappe.get_doc(
			{
				"doctype": "Role Profile",
				"role_profile": self.tag,
				"roles": [{"role": "Sales User"}, {"role": "Sales Manager"}],
			}
		).insert()
		profile_user = self.user("profile", [], profile.name)
		self.assertIn("Sales Manager", frappe.get_roles(profile_user))
		self.assertNotIn("Sales Manager", frappe.get_roles(self.director))
		for user, pct in ((self.manager, 15), (self.director, 25)):
			self.submit(self.order(pct, creator=user), user, allowed=False)
			self.submit(self.order(10, creator=user), user)
			approved = self.submit(self.order(pct), user)
			self.assertEqual(approved.get(FIELDS[1]), user)
		self.submit(self.order(15), profile_user)
		self.submit(self.order(15), self.director)
		spoof = self.order(15)
		spoof.owner = self.manager
		spoof.set(FIELDS[1], self.manager)
		spoof.set(FIELDS[3], "director")
		self.submit(spoof, self.rep, allowed=False)
		unsaved = frappe.copy_doc(self.order(15))
		unsaved.owner = self.rep
		with self.actor(self.manager), self.assertRaises(frappe.ValidationError):
			unsaved.submit()
		own = self.order(0, creator=self.manager, owner=self.rep)
		self.assertEqual(own.owner, self.manager)

	def test_permission_boundary(self):
		doc = self.order(0)
		for user in (None, self.outsider, self.role_only):
			for path, data, method in (
				("/api/method/frappe.client.submit", {"doc": doc.as_dict()}, "POST"),
				(f"/api/resource/Sales%20Order/{doc.name}", None, "GET"),
				(f"/api/resource/Sales%20Order/{doc.name}", None, "DELETE"),
				("/api/method/frappe.client.cancel", {"doctype": "Sales Order", "name": doc.name}, "POST"),
			):
				status, body = self.http(user, path, data, method)
				self.assertIn(status, (401, 403), body)
			self.assertEqual(frappe.db.get_value("Sales Order", doc.name, "docstatus"), 0)
		status, body = self.http(self.rep, "/api/method/frappe.client.submit", {"doc": doc.as_dict()})
		self.assertEqual(status, 200, body)
		self.assertEqual(frappe.db.get_value("Sales Order", doc.name, "docstatus"), 1)
		for user in (None, self.outsider, self.role_only):
			status, body = self.http(
				user,
				"/api/method/erpnext.controllers.accounts_controller.update_child_qty_rate",
				{
					"parent_doctype": "Sales Order",
					"parent_doctype_name": doc.name,
					"trans_items": json.dumps(
						[{"docname": doc.items[0].name, "item_code": self.item, "qty": 3, "rate": 9500}]
					),
				},
			)
			self.assertIn(status, (401, 403, 417), body)
			if status == 417:
				self.assertIn("permission", json.dumps(body).lower())
		self.update(doc, self.rep, 9500)
		hooks = frappe.get_hooks("doc_events", app_name="larkspur")
		self.assertEqual(set(hooks), {"Sales Order"})

	def test_transition_and_error_boundary(self):
		for pct in (9.99, 10, 10.01, 19.99, 20, 20.01, 34.99, 35, 35.01):
			for user, ceiling in ((self.rep, 10), (self.manager, 20), (self.director, 35)):
				self.submit(self.order(pct), user, allowed=pct <= ceiling)
		doc = self.submit(self.order(0), self.manager)
		self.update(doc, self.manager, 9500)
		self.update(doc, self.manager, 8000, allowed=False, qty=3)
		draft = self.order(36)
		status, body = self.http(
			self.director,
			"/api/method/frappe.desk.form.save.savedocs",
			{"doc": json.dumps(draft.as_dict(), default=json_handler), "action": "Submit"},
		)
		self.assertEqual(status, 417, body)
		self.assertEqual(frappe.db.get_value("Sales Order", draft.name, "docstatus"), 0)

	def test_approval_evidence_boundary(self):
		for user, initial in ((self.manager, 15), (self.director, 25)):
			doc = self.order(initial)
			doc.set(FIELDS[0], "Approved")
			doc.set(FIELDS[1], self.director)
			doc.set(FIELDS[2], "2000-01-01 00:00:00")
			doc.set(FIELDS[3], "director")
			doc.save()
			self.assertFalse(any(self.evidence(doc)))
			self.submit(doc, user)
			original = self.evidence(doc)
			for rate in (8500, 9500, 10000 - initial * 100):
				self.update(doc, self.manager, rate)
				self.assertEqual(self.evidence(doc), original)
			doc.set(FIELDS[1], self.rep)
			doc.set(FIELDS[2], "2000-01-01 00:00:00")
			doc.set(FIELDS[3], "director" if user == self.manager else "manager")
			doc.save()
			self.assertEqual(self.evidence(doc), original)
		stale = self.order(0)
		old = frappe.get_doc("Sales Order", stale.name)
		# A second committed revision is invisible to the stale document's modified token.
		status, body = self.http(
			self.rep,
			f"/api/resource/Sales%20Order/{stale.name}",
			{"additional_discount_percentage": 25},
			"PUT",
		)
		self.assertEqual(status, 200, body)
		with self.actor(self.manager), self.assertRaises(frappe.TimestampMismatchError):
			old.submit()
		self.assertEqual(frappe.db.get_value("Sales Order", stale.name, "docstatus"), 0)
		racing = self.order(0)
		payload = racing.as_dict()
		frappe.db.commit()  # nosemgrep
		with ThreadPoolExecutor(max_workers=2) as pool:
			submit = pool.submit(
				self.request, self.manager, "/api/method/frappe.client.submit", {"doc": payload}
			)
			edit = pool.submit(
				self.request,
				self.rep,
				f"/api/resource/Sales%20Order/{racing.name}",
				{"items": [{**payload["items"][0], "rate": 7500}]},
				"PUT",
			)
			submit_result, edit_result = submit.result(), edit.result()
		frappe.db.rollback()
		racing.reload()
		self.assertIn(200, (submit_result[0], edit_result[0]), (submit_result, edit_result))
		if racing.docstatus == 1:
			self.assertEqual(racing.items[0].rate, 10000)
			self.assertEqual(racing.get(FIELDS[0]), "Approval not required")
		else:
			self.assertEqual(racing.items[0].rate, 7500)
			self.assertFalse(racing.get(FIELDS[1]))
			self.assertNotEqual(submit_result[0], 200, submit_result)

	def test_time_and_activation_boundary(self):
		doc = self.order(15, transaction_date=add_days(today(), -30))
		doc.set(FIELDS[2], "2099-12-01 00:00:00")
		start = now_datetime()
		self.submit(doc, self.manager)
		end = now_datetime()
		self.assertLessEqual(start, get_datetime(doc.get(FIELDS[2])))
		self.assertLessEqual(get_datetime(doc.get(FIELDS[2])), end)
		# D25: an expired backdated reference must not be used, even on an old draft.
		self.price.valid_upto = add_days(today(), -1)
		self.price.valid_from = add_days(today(), -60)
		self.price.save()
		current = self.add_price(20000, valid_from=today())
		backdated = self.order(0, transaction_date=add_days(today(), -30))
		date_before = now_datetime().date()
		self.assertEqual(reference_rate(backdated, backdated.items[0], date_before), Decimal(20000))
		self.assertEqual(measure_discount(backdated), 5000)
		self.submit(backdated, self.director, allowed=False)
		current.price_list_rate = 10000
		current.save()
		self.submit(self.order(10, transaction_date=add_days(today(), -30)), self.rep)
		negotiated = self.add_price(8000, valid_from=today(), customer=self.customer)
		fresh = self.order()
		self.assertEqual(reference_rate(fresh, fresh.items[0], now_datetime().date()), Decimal(8000))
		self.assertEqual(negotiated.customer, self.customer)

	def test_schema_installation_boundary(self):
		from larkspur.patches.lfs_1_discount_approval import execute

		doc = self.submit(self.order(0), self.rep)
		# Model an order submitted before deployment; setup must not backfill it.
		frappe.db.set_value("Sales Order", doc.name, dict.fromkeys(FIELDS, None))
		before = self.evidence(doc)
		source = frappe.get_meta("Sales Order").get_field("custom_order_source").as_dict()
		for fieldname in FIELDS:
			frappe.delete_doc("Custom Field", "Sales Order-" + fieldname)
		frappe.clear_cache(doctype="Sales Order")
		for _ in range(2):
			setup_discount_approval()
			execute()
			self.assertEqual(self.evidence(doc), before)
			for fieldname in FIELDS:
				field = frappe.get_meta("Sales Order").get_field(fieldname)
				self.assertTrue(field.read_only)
				self.assertTrue(field.no_copy)
				self.assertFalse(field.reqd)
				self.assertEqual(field.permlevel, 0)
				self.assertEqual(
					frappe.db.count("Custom Field", {"dt": "Sales Order", "fieldname": fieldname}), 1
				)
		self.assertEqual(frappe.get_meta("Sales Order").get_field("custom_order_source").as_dict(), source)
		installers = frappe.get_hooks("after_install", app_name="larkspur")
		self.assertIn("larkspur.setup.sales_order.setup_order_source", installers)
		self.assertIn("larkspur.setup.discount_approval.setup_discount_approval", installers)

	def test_finance_visibility_boundary(self):
		for pct, user in ((10, self.rep), (15, self.manager), (25, self.director)):
			doc = self.submit(self.order(pct), user)
			original = self.evidence(doc)
			if pct > 10:
				self.update(doc, self.manager, 9500)
			# The resource serializer omits null fields; client.get returns the full field dictionary.
			read_path = f"/api/method/frappe.client.get?doctype=Sales%20Order&name={doc.name}"
			status, body = self.http(self.finance, read_path, method="GET")
			self.assertEqual(status, 200, body)
			self.assertEqual(body["message"][FIELDS[1]], original[1])
			self.assertEqual(body["message"][FIELDS[0]], original[0])
			status, body = self.http(
				self.finance, f"/api/resource/Sales%20Order/{doc.name}", {FIELDS[1]: self.rep}, "PUT"
			)
			self.assertEqual(status, 403, body)
			self.assertEqual(self.evidence(doc), original)
			with self.actor(self.manager):
				doc.cancel()
			status, body = self.http(self.finance, read_path, method="GET")
			self.assertEqual(status, 200, body)
			self.assertEqual(body["message"][FIELDS[1]], original[1])

	def test_lifecycle_boundary(self):
		doc = self.submit(self.order(15), self.manager)
		evidence = self.evidence(doc)
		self.update(doc, self.manager, 8500)
		self.update(doc, self.director, 7500, allowed=False)
		self.update(doc, self.manager, 9500)
		self.update(doc, self.manager, 8500)
		self.assertEqual(self.evidence(doc), evidence)
		# A price change alone can escalate a quantity-only update under D24.
		self.price.price_list_rate = 20000
		self.price.save()
		self.update(doc, self.manager, 8500, allowed=False, qty=3)
		self.price.price_list_rate = 10000
		self.price.save()
		self.update(doc, self.manager, 8500, qty=3)
		self.remove_roles(self.manager, "Sales Manager")
		self.update(doc, self.rep, 8500, qty=3)
		self.assertEqual(self.evidence(doc), evidence)
		with self.actor(self.rep):
			doc.cancel()
			self.assertEqual(self.evidence(doc), evidence)
			with self.assertRaises(frappe.ValidationError):
				frappe.delete_doc("Sales Order", doc.name)
			amended = frappe.copy_doc(doc)
			amended.amended_from = doc.name
			amended.docstatus = 0
			amended.insert()
			self.assertFalse(any(self.evidence(amended)))
			duplicate = frappe.copy_doc(doc)
			duplicate.amended_from = None
			duplicate.docstatus = 0
			duplicate.insert()
			self.assertFalse(any(self.evidence(duplicate)))
		self.submit(amended, self.rep, allowed=False)
		self.submit(amended, self.director)
		control = self.submit(self.order(0), self.rep)
		with self.actor(self.rep):
			control.cancel()
			frappe.delete_doc("Sales Order", control.name)
		self.assertFalse(frappe.db.exists("Sales Order", control.name))

	# Review of PR #5 (2026-11-26). Each test below encodes a finding that three independent
	# reviewers could not refute, or closes a gap they found. They back the receipt's trusted
	# entries and must not be weakened to make them pass.

	def update_rows(self, doc, user, rows):
		return self.http(
			user,
			"/api/method/erpnext.controllers.accounts_controller.update_child_qty_rate",
			{
				"parent_doctype": "Sales Order",
				"parent_doctype_name": doc.name,
				"trans_items": json.dumps(rows),
			},
		)

	def test_review_row_conversion_factor_sets_the_reference(self):
		# Finding 1: the reference prices the stock a row delivers, qty times the row's own
		# conversion factor, not the Item master's factor for that UOM.
		uom = self.tag + "-case"
		frappe.get_doc({"doctype": "UOM", "uom_name": uom}).insert()
		item = frappe.get_doc("Item", self.item)
		item.append("uoms", {"uom": uom, "conversion_factor": 12})
		item.save()

		def case_order(factor):
			row = {
				"item_code": self.item,
				"uom": uom,
				"conversion_factor": factor,
				"qty": 1,
				"rate": 120000,
				"delivery_date": add_days(today(), 7),
			}
			return self.order(items=[row])

		# 12 units for 120000 is the list price: no approval needed.
		self.submit(case_order(12), self.rep)
		# 15 units for 120000 is 20.00% below list, so the rep alone is refused.
		hidden = case_order(15)
		self.assertEqual(hidden.items[0].conversion_factor, 15)
		self.submit(hidden, self.rep, allowed=False)
		# Update Items cannot raise the factor past the approval on record either.
		doc = self.submit(case_order(12), self.rep)
		row = doc.items[0]
		status, body = self.update_rows(
			doc,
			self.rep,
			[
				{
					"docname": row.name,
					"item_code": row.item_code,
					"uom": uom,
					"conversion_factor": 15,
					"qty": 1,
					"rate": 120000,
				}
			],
		)
		self.assertNotEqual(status, 200, body)
		self.assertLess(status, 500, body)
		doc.reload()
		self.assertEqual(doc.items[0].conversion_factor, 12)

	def test_review_updates_that_leave_prices_alone_are_not_repriced(self):
		# Finding 3: D1 and D24 re-check Update Items changes, and D7 leaves orders submitted
		# before deployment unchanged. Other updates after submit are not re-priced.
		legacy = self.submit(self.order(15), self.manager)
		# An order submitted before deployment carries no evaluation at all.
		frappe.db.set_value("Sales Order", legacy.name, dict.fromkeys(FIELDS), update_modified=False)
		legacy.reload()
		with self.actor(self.rep):
			legacy.po_no = "PO-LEGACY"
			legacy.save()
		self.assertEqual(frappe.db.get_value("Sales Order", legacy.name, "po_no"), "PO-LEGACY")
		# An approved order whose list price rose later keeps its approval for unrelated edits.
		approved = self.submit(self.order(15), self.manager)
		evidence = self.evidence(approved)
		self.price.price_list_rate = 13000
		self.price.save()
		with self.actor(self.rep):
			approved.po_no = "PO-APPROVED"
			approved.save()
		self.assertEqual(frappe.db.get_value("Sales Order", approved.name, "po_no"), "PO-APPROVED")
		self.assertEqual(self.evidence(approved), evidence)
		# A pricing change through Update Items is still checked against the current list price.
		self.update(approved, self.rep, 8500, allowed=False)

	def test_review_malformed_numbers_after_submit_are_refused_not_server_errors(self):
		# Finding 8: a malformed number sent for a submitted order gets a refusal, not HTTP 500.
		doc = self.submit(self.order(0), self.rep)
		status, body = self.http(
			self.rep,
			f"/api/resource/Sales%20Order/{doc.name}",
			{"additional_discount_percentage": "abc"},
			"PUT",
		)
		self.assertLess(status, 500, body)
		self.assertNotEqual(status, 200, body)

	def test_review_a_second_rep_cannot_approve_the_manager_tier(self):
		# Finding 2: a non-creator without an approval role is refused from 10.01% to 20.00%.
		other = self.user("other-rep", ["Sales User"])
		for pct in (10.01, 15, 20):
			with self.subTest(pct=pct):
				doc = self.order(pct)
				self.submit(doc, other, allowed=False)
				self.submit(doc, self.manager)

	def test_review_submit_measures_the_submitted_prices(self):
		# Finding 5: submit measures the document being submitted, not the saved draft.
		doc = self.order(0)
		doc.items[0].rate = 7000
		self.submit(doc, self.rep, allowed=False)
		self.assertEqual(frappe.db.get_value("Sales Order Item", doc.items[0].name, "rate"), 10000)

	def test_review_rounding_is_half_up_not_up(self):
		# Finding 7: 1000.01 basis points rounds half-up to 1000, so a rep may submit it alone.
		# Rounding up (D3 option C, not chosen) would give 1001 and refuse the rep.
		row = {"item_code": self.item, "qty": 2, "rate": 8999.99, "delivery_date": add_days(today(), 7)}
		doc = self.order(items=[row])
		self.assertEqual(measure_discount(doc), 1000)
		self.submit(doc, self.rep)

	def test_review_row_factor_scales_a_price_in_the_row_uom(self):
		# Re-review finding 1: a price held in the row's UOM assumes the Item master's factor for that
		# UOM. A row with a larger factor delivers more stock for that price, so the reference scales by
		# the row factor over the master factor.
		uom = self.tag + "-crate"
		frappe.get_doc({"doctype": "UOM", "uom_name": uom}).insert()
		item = frappe.get_doc("Item", self.item)
		item.append("uoms", {"uom": uom, "conversion_factor": 12})
		item.save()
		self.add_price(120000, uom=uom)

		def crate_order(factor):
			row = {
				"item_code": self.item,
				"uom": uom,
				"conversion_factor": factor,
				"qty": 1,
				"rate": 120000,
				"delivery_date": add_days(today(), 7),
			}
			return self.order(items=[row])

		self.submit(crate_order(12), self.rep)
		hidden = crate_order(15)
		self.assertEqual(hidden.items[0].conversion_factor, 15)
		# 15 units at the 12-unit price: 120000 against 150000 is 20.00% off.
		self.assertEqual(measure_discount(hidden), 2000)
		self.submit(hidden, self.rep, allowed=False)
		doc = self.submit(crate_order(12), self.rep)
		row = doc.items[0]
		status, body = self.update_rows(
			doc,
			self.rep,
			[
				{
					"docname": row.name,
					"item_code": row.item_code,
					"uom": uom,
					"conversion_factor": 15,
					"qty": 1,
					"rate": 120000,
				}
			],
		)
		self.assertNotEqual(status, 200, body)
		self.assertLess(status, 500, body)
		doc.reload()
		self.assertEqual(doc.items[0].conversion_factor, 12)

	def test_review_overflowing_numbers_are_unmeasurable_not_errors(self):
		# Re-review finding 4: a factor that parses but overflows is unmeasurable (-1), not an exception.
		uom = self.tag + "-pallet"
		frappe.get_doc({"doctype": "UOM", "uom_name": uom}).insert()
		item = frappe.get_doc("Item", self.item)
		item.append("uoms", {"uom": uom, "conversion_factor": 40})
		item.save()
		doc = self.order(0)
		doc.items[0].uom = uom
		for field in ("qty", "rate", "conversion_factor"):
			with self.subTest(field=field):
				row = doc.items[0]
				original = row.get(field)
				row.set(field, "1e999999")
				self.assertEqual(measure_discount(doc), -1)
				row.set(field, original)
		doc.items[0].qty = 0
		doc.items[0].conversion_factor = "1e999999"
		self.assertEqual(measure_discount(doc), -1)

	def test_review_update_items_reprices_every_row(self):
		# Finding 9: D24 re-resolves current prices for every row on an Update Items change,
		# not only for the edited row.
		second = (
			frappe.get_doc(
				{
					"doctype": "Item",
					"item_code": self.tag + "-b",
					"item_name": self.tag + "-b",
					"item_group": "All Item Groups",
					"stock_uom": "Nos",
					"is_stock_item": 0,
					"is_sales_item": 1,
				}
			)
			.insert()
			.name
		)
		price_b = frappe.get_doc(
			{
				"doctype": "Item Price",
				"item_code": second,
				"price_list": self.price_list,
				"price_list_rate": 10000,
				"uom": "Nos",
			}
		).insert()
		rows = [
			{"item_code": code, "qty": 2, "rate": 8500, "delivery_date": add_days(today(), 7)}
			for code in (self.item, second)
		]
		doc = self.submit(self.order(items=rows), self.manager)
		price_b.price_list_rate = 20000
		price_b.save()
		first, other = doc.items
		# Only the first row's quantity changes; the second row now sits far below its list price.
		status, body = self.update_rows(
			doc,
			self.rep,
			[
				{"docname": first.name, "item_code": first.item_code, "qty": 3, "rate": 8500},
				{"docname": other.name, "item_code": other.item_code, "qty": 2, "rate": 8500},
			],
		)
		self.assertNotEqual(status, 200, body)
		self.assertLess(status, 500, body)
		doc.reload()
		self.assertEqual(doc.items[0].qty, 2)
