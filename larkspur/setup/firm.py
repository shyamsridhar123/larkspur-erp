"""Bootstrap the fictitious Larkspur Field Supply Co. on a fresh ERPNext site.

Run:  bench --site <site> execute larkspur.setup.firm.bootstrap --kwargs '{"persona_password": "..."}'

Idempotent: a second run only adds what is missing. Every name, address and number
here is fictitious sandbox data.
"""

import frappe

COMPANY = "Larkspur Field Supply Co."
ABBR = "LFS"
PRICE_LIST = "Standard Selling"
DIRECTOR_ROLE = "Sales Director"
ITEM_GROUP = "Irrigation"

CUSTOMERS = [
	# customer name, credit limit in USD
	("Bluestem Acres", 25000),
	("Cottonwood Landscaping", 10000),
	("Prairie Rose Orchards", 40000),
]

ITEMS = [
	# item code, item name, selling rate in USD
	("LFS-DRIP-2GPH-100", "Drip emitter 2 GPH, pack of 100", 38.00),
	("LFS-POLY-050-500", "Poly tubing 1/2 in x 500 ft", 64.00),
	("LFS-VALVE-100", "Solenoid valve 1 in", 29.00),
	("LFS-CTRL-12Z", "Irrigation controller, 12 zone", 189.00),
]

PERSONAS = [
	# email, first name, last name, roles
	("mara.quill@larkspur.example", "Mara", "Quill", ["Sales User"]),
	("theo.brandt@larkspur.example", "Theo", "Brandt", ["Sales User", "Sales Manager"]),
	("ines.okafor@larkspur.example", "Ines", "Okafor", ["Sales User", "Sales Manager", DIRECTOR_ROLE]),
]

SETUP_ARGS = {
	"language": "English",
	"country": "United States",
	"timezone": "America/Chicago",
	"currency": "USD",
	"company_name": COMPANY,
	"company_abbr": ABBR,
	"chart_of_accounts": "Standard",
	"fy_start_date": "2026-01-01",
	"fy_end_date": "2026-12-31",
}


def bootstrap(persona_password: str | None = None) -> dict:
	"""Create the firm and its master data. Returns a summary of what exists afterwards."""
	if not frappe.is_setup_complete():
		from frappe.desk.page.setup_wizard.setup_wizard import setup_complete

		result = setup_complete(SETUP_ARGS)
		if not frappe.is_setup_complete():
			frappe.throw(f"ERPNext setup wizard did not complete: {result}")

	_ensure_company()
	_ensure_role(DIRECTOR_ROLE)
	_ensure_item_group(ITEM_GROUP)
	warehouse = _default_warehouse()
	for code, name, rate in ITEMS:
		_ensure_item(code, name, warehouse)
		_ensure_item_price(code, rate)
	for name, limit in CUSTOMERS:
		_ensure_customer(name, limit)
	for email, first, last, roles in PERSONAS:
		_ensure_user(email, first, last, roles, persona_password)

	frappe.db.commit()
	return {
		"company": frappe.db.exists("Company", COMPANY),
		"warehouse": warehouse,
		"items": frappe.db.count("Item", {"item_group": ITEM_GROUP}),
		"customers": frappe.db.count("Customer", {"customer_name": ["in", [c for c, _ in CUSTOMERS]]}),
		"personas": [p[0] for p in PERSONAS if frappe.db.exists("User", p[0])],
	}


def _ensure_company() -> None:
	"""Setup may already be complete with another company (for example a CI test site)."""
	if frappe.db.exists("Company", COMPANY):
		return
	frappe.get_doc(
		{
			"doctype": "Company",
			"company_name": COMPANY,
			"abbr": ABBR,
			"default_currency": SETUP_ARGS["currency"],
			"country": SETUP_ARGS["country"],
			"chart_of_accounts": SETUP_ARGS["chart_of_accounts"],
		}
	).insert(ignore_permissions=True)


def _ensure_role(role: str) -> None:
	if not frappe.db.exists("Role", role):
		frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(
			ignore_permissions=True
		)


def _ensure_item_group(group: str) -> None:
	if not frappe.db.exists("Item Group", group):
		frappe.get_doc(
			{"doctype": "Item Group", "item_group_name": group, "parent_item_group": "All Item Groups"}
		).insert(ignore_permissions=True)


def _default_warehouse() -> str:
	preferred = f"Stores - {ABBR}"
	if frappe.db.exists("Warehouse", preferred):
		return preferred
	return frappe.db.get_value("Warehouse", {"company": COMPANY, "is_group": 0}, "name")


def _ensure_item(code: str, name: str, warehouse: str) -> None:
	if frappe.db.exists("Item", code):
		return
	frappe.get_doc(
		{
			"doctype": "Item",
			"item_code": code,
			"item_name": name,
			"item_group": ITEM_GROUP,
			"stock_uom": "Nos",
			"is_stock_item": 1,
			"is_sales_item": 1,
			"item_defaults": [{"company": COMPANY, "default_warehouse": warehouse}],
		}
	).insert(ignore_permissions=True)


def _ensure_item_price(code: str, rate: float) -> None:
	if frappe.db.exists("Item Price", {"item_code": code, "price_list": PRICE_LIST}):
		return
	frappe.get_doc(
		{"doctype": "Item Price", "item_code": code, "price_list": PRICE_LIST, "price_list_rate": rate}
	).insert(ignore_permissions=True)


def _ensure_customer(name: str, credit_limit: float) -> None:
	if frappe.db.exists("Customer", {"customer_name": name}):
		return
	frappe.get_doc(
		{
			"doctype": "Customer",
			"customer_name": name,
			"customer_type": "Company",
			"customer_group": _first_existing("Customer Group", ["Commercial", "All Customer Groups"]),
			"territory": _first_existing("Territory", ["United States", "All Territories"]),
			"default_price_list": PRICE_LIST,
			"credit_limits": [{"company": COMPANY, "credit_limit": credit_limit}],
		}
	).insert(ignore_permissions=True)


def _ensure_user(email: str, first: str, last: str, roles: list[str], password: str | None) -> None:
	if frappe.db.exists("User", email):
		user = frappe.get_doc("User", email)
		user.add_roles(*roles)
	else:
		user = frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": first,
				"last_name": last,
				"user_type": "System User",
				"send_welcome_email": 0,
				"roles": [{"role": r} for r in roles],
			}
		).insert(ignore_permissions=True)
	if password:
		from frappe.utils.password import update_password

		update_password(user.name, password)


def _first_existing(doctype: str, names: list[str]) -> str:
	for name in names:
		if frappe.db.exists(doctype, name):
			return name
	frappe.throw(f"none of {names} exist in {doctype}")
