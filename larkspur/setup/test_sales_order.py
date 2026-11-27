from configparser import ConfigParser
from pathlib import Path

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, today

from larkspur.setup import firm

CHANNELS = ("Phone", "Email", "Field visit", "Walk-in")
FIELD = "custom_order_source"
CUSTOM_FIELD = "Sales Order-custom_order_source"
OMITTED = object()


class TestSalesOrderSource(IntegrationTestCase):
	"""Run on a disposable test site: the installer test changes Custom Field metadata."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		firm.bootstrap()

	def setUp(self):
		super().setUp()
		self.orders = []
		self.schema_changed = False

	def tearDown(self):
		try:
			for name in reversed(self.orders):
				doc = frappe.get_doc("Sales Order", name)
				if doc.docstatus == 1:
					doc.cancel()
				frappe.delete_doc("Sales Order", name, force=True)
			if self.schema_changed:
				# Schema updates can commit fixtures (DDL commits implicitly); persist their cleanup before test rollback.
				frappe.db.commit()  # nosemgrep
		finally:
			super().tearDown()

	def make_order(self, source=OMITTED):
		delivery_date = add_days(today(), 7)
		doc = frappe.get_doc(
			{
				"doctype": "Sales Order",
				"company": firm.COMPANY,
				"customer": firm.CUSTOMERS[0][0],
				"transaction_date": today(),
				"delivery_date": delivery_date,
				"selling_price_list": firm.PRICE_LIST,
				"additional_discount_percentage": 0,
				"items": [
					{
						"item_code": firm.ITEMS[0][0],
						"qty": 1,
						"rate": firm.ITEMS[0][2],
						"delivery_date": delivery_date,
						"warehouse": firm._default_warehouse(),
					}
				],
			}
		)
		if source is not OMITTED:
			doc.set(FIELD, source)
		doc.insert()
		self.orders.append(doc.name)
		doc.reload()
		return doc

	def test_each_source_is_persisted(self):
		for source in CHANNELS:
			with self.subTest(source=source):
				doc = self.make_order(source)
				self.assertEqual(doc.get(FIELD), source)
		doc.set(FIELD, "Email")
		doc.save()
		doc.reload()
		self.assertEqual(doc.get(FIELD), "Email")
		with self.assertRaises(frappe.ValidationError):
			self.make_order("Unsupported")

	def test_source_is_listed_and_filterable(self):
		field = frappe.get_meta("Sales Order").get_field(FIELD)
		self.assertIsNotNone(field)
		self.assertEqual(field.fieldtype, "Select")
		self.assertEqual(field.label, "Order source")
		self.assertEqual(field.insert_after, "order_type")
		self.assertEqual(field.in_list_view, 1)
		self.assertEqual(field.in_standard_filter, 1)
		self.assertEqual(field.reqd, 0)
		self.assertFalse(field.default)
		self.assertFalse(field.allow_on_submit)
		self.assertEqual(field.options.split("\n"), ["", *CHANNELS, "Not recorded"])
		orders = {source: self.make_order(source).name for source in (*CHANNELS, "Not recorded")}
		legacy = self.make_order().name
		frappe.db.set_value("Sales Order", legacy, FIELD, "")
		names = [*orders.values(), legacy]
		for source, expected in orders.items():
			with self.subTest(source=source):
				matches = frappe.get_all(
					"Sales Order",
					filters={"name": ["in", names], FIELD: source},
					pluck="name",
				)
				self.assertEqual(matches, [expected])

	def test_missing_source_defaults_only_on_insert(self):
		request = getattr(frappe.local, "request", OMITTED)
		if request is not OMITTED:
			del frappe.local.request
		try:
			for source in (OMITTED, None, ""):
				with self.subTest(source=source):
					self.assertEqual(self.make_order(source).get(FIELD), "Not recorded")
			for source in (*CHANNELS, "Not recorded"):
				self.assertEqual(self.make_order(source).get(FIELD), source)
		finally:
			if request is OMITTED:
				if hasattr(frappe.local, "request"):
					del frappe.local.request
			else:
				frappe.local.request = request
		for source in (None, ""):
			doc = self.make_order()
			frappe.db.set_value("Sales Order", doc.name, FIELD, source)
			doc.reload()
			doc.po_no = f"LFS-3 unrelated draft edit {doc.name}"
			doc.save()
			doc.reload()
			self.assertEqual(doc.get(FIELD), source)

	def test_setup_is_idempotent_without_backfill(self):
		from larkspur.patches.lfs_3_order_source import execute
		from larkspur.setup.sales_order import setup_order_source

		installers = frappe.get_hooks("after_install", app_name="larkspur")
		self.assertIn("larkspur.setup.sales_order.setup_order_source", installers)
		original = frappe.get_doc("Custom Field", CUSTOM_FIELD).as_dict()
		self.schema_changed = True
		try:
			frappe.delete_doc("Custom Field", CUSTOM_FIELD)
			frappe.clear_cache(doctype="Sales Order")
			# Removing a Custom Field retains its database column, as on a site upgrading old metadata.
			for source, submitted in ((None, False), ("", False), (None, True), ("Phone", True)):
				doc = self.make_order()
				if submitted:
					doc.submit()
				frappe.db.set_value("Sales Order", doc.name, FIELD, source)
			before = self.stored_sources()
			for installer in installers:
				frappe.get_attr(installer)()
			self.assert_no_copy_enabled()
			self.assertEqual(self.stored_sources(), before)
			for _ in range(2):
				setup_order_source()
				execute()
				self.assert_no_copy_enabled()
				self.assertEqual(self.stored_sources(), before)
				self.assertEqual(
					frappe.db.count("Custom Field", {"dt": "Sales Order", "fieldname": FIELD}), 1
				)

			field = frappe.get_doc("Custom Field", CUSTOM_FIELD)
			field.reqd = 1
			field.default = "Phone"
			field.no_copy = 0
			field.save()
			for _ in range(2):
				setup_order_source()
				execute()
				field.reload()
				self.assertEqual(field.reqd, 0)
				self.assertFalse(field.default)
				self.assert_no_copy_enabled()
				self.assertEqual(self.stored_sources(), before)

			doc = frappe.get_doc("Sales Order", self.orders[0])
			doc.po_no = "LFS-3 historical draft edit"
			doc.save()
			self.assertEqual(self.stored_sources(), before)
		finally:
			self.restore_metadata(original)

	def test_no_copy_patch_upgrades_existing_metadata_without_backfill(self):
		from larkspur.patches.inc_9_order_source_no_copy import execute

		patch = "larkspur.patches.inc_9_order_source_no_copy"
		registry = ConfigParser(allow_no_value=True)
		registry.read_string(Path(frappe.get_app_path("larkspur", "patches.txt")).read_text())
		patches = list(registry["post_model_sync"])
		self.assertEqual(patches.count(patch), 1)
		self.assertGreater(patches.index(patch), patches.index("larkspur.patches.lfs_3_order_source"))
		self.assertGreater(patches.index(patch), patches.index("larkspur.patches.lfs_1_discount_approval"))
		self.assertNotIn(patch, registry["pre_model_sync"])

		original = frappe.get_doc("Custom Field", CUSTOM_FIELD).as_dict()
		self.schema_changed = True
		try:
			field = frappe.get_doc("Custom Field", CUSTOM_FIELD)
			field.no_copy = 0
			field.save()
			frappe.clear_cache(doctype="Sales Order")
			self.assertEqual(frappe.get_meta("Sales Order").get_field(FIELD).no_copy, 0)
			for status in (0, 1, 2):
				for source in (*CHANNELS, "Not recorded", None, ""):
					doc = self.make_order("Phone" if source in (None, "") else source)
					if status:
						doc.submit()
					if status == 2:
						doc.cancel()
					frappe.db.set_value("Sales Order", doc.name, FIELD, source)
			before = self.stored_sources()
			for _ in range(2):
				execute()
				self.assert_no_copy_enabled()
				self.assertEqual(
					frappe.db.count("Custom Field", {"dt": "Sales Order", "fieldname": FIELD}), 1
				)
				self.assertEqual(self.stored_sources(), before)
		finally:
			self.restore_metadata(original)

	def assert_no_copy_enabled(self):
		self.assertEqual(frappe.get_doc("Custom Field", CUSTOM_FIELD).no_copy, 1)
		frappe.clear_cache(doctype="Sales Order")
		self.assertEqual(frappe.get_meta("Sales Order").get_field(FIELD).no_copy, 1)

	def restore_metadata(self, original):
		if frappe.db.exists("Custom Field", CUSTOM_FIELD):
			metadata = {
				key: value
				for key, value in original.items()
				if key not in ("name", "doctype", "creation", "modified", "owner", "modified_by")
			}
			frappe.get_doc("Custom Field", CUSTOM_FIELD).update(metadata).save()
		else:
			frappe.get_doc(original).insert()
		frappe.clear_cache(doctype="Sales Order")

	def stored_sources(self):
		return frappe.db.sql(
			"""
			select name, docstatus, custom_order_source
			from `tabSales Order`
			where name in %(names)s
			order by name
			""",
			{"names": self.orders},
			as_dict=True,
		)
