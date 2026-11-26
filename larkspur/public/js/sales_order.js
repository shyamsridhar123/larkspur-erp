frappe.ui.form.on("Sales Order", {
	refresh(frm) {
		frm.toggle_reqd("custom_order_source", frm.doc.docstatus === 0);
	},

	validate(frm) {
		if (
			frm.doc.docstatus === 0 &&
			!["Phone", "Email", "Field visit", "Walk-in"].includes(frm.doc.custom_order_source)
		) {
			frappe.throw(__("Choose an order source: Phone, Email, Field visit or Walk-in."));
		}
	},
});
