from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def setup_order_source():
	create_custom_fields(
		{
			"Sales Order": [
				{
					"fieldname": "custom_order_source",
					"label": "Order source",
					"fieldtype": "Select",
					"insert_after": "order_type",
					"options": "\nPhone\nEmail\nField visit\nWalk-in\nNot recorded",
					"reqd": 0,
					"default": None,
					"no_copy": 1,
					"in_list_view": 1,
					"in_standard_filter": 1,
				}
			]
		},
		update=True,
	)


def set_order_source_on_insert(doc, method=None):
	if doc.get("custom_order_source") in (None, ""):
		doc.custom_order_source = "Not recorded"
