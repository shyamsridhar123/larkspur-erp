import frappe
from frappe.tests import IntegrationTestCase

from larkspur.setup import firm


class TestFirmBootstrap(IntegrationTestCase):
	def test_bootstrap_creates_the_firm_and_is_idempotent(self):
		first = firm.bootstrap()
		second = firm.bootstrap()

		self.assertEqual(first, second)
		self.assertTrue(frappe.db.exists("Company", firm.COMPANY))
		self.assertEqual(second["items"], len(firm.ITEMS))
		self.assertEqual(second["customers"], len(firm.CUSTOMERS))
		self.assertTrue(frappe.db.exists("Role", firm.DIRECTOR_ROLE))
		for code, _name, rate in firm.ITEMS:
			price = frappe.db.get_value(
				"Item Price", {"item_code": code, "price_list": firm.PRICE_LIST}, "price_list_rate"
			)
			self.assertEqual(price, rate)
