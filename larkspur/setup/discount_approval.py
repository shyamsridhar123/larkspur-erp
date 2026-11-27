from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def setup_discount_approval():
	fields = []
	for name, label, fieldtype, options in (
		("status", "Approval at submission", "Select", "\nApproval not required\nApproved"),
		("by", "Approved at submission by", "Link", "User"),
		("at", "Submission approval time", "Datetime", None),
		("tier", "Approval tier at submission", "Select", "\nmanager\ndirector"),
	):
		fieldname = (
			"custom_discount_approval_status" if name == "status" else f"custom_discount_approved_{name}"
		)
		fields.append(
			{
				"fieldname": fieldname,
				"label": label,
				"fieldtype": fieldtype,
				"options": options,
				"insert_after": fields[-1]["fieldname"] if fields else "customer",
				"read_only": 1,
				"no_copy": 1,
				"reqd": 0,
				"permlevel": 0,
				"allow_on_submit": 1,
				"hidden": int(name == "tier"),
				"description": (
					"Original approval at submission; retained when the order is updated or cancelled."
				),
			}
		)
	create_custom_fields({"Sales Order": fields}, update=True)
