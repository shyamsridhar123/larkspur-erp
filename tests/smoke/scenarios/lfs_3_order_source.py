"""Order provenance stays optional for existing API clients."""

import json


def scenario_order_source_capture_and_filter(ctx):
	session = ctx.as_role["sales_user"]
	created = []
	try:
		order = ctx.make_order(session, 0)
		created.append(order["name"])
		unknown = ctx.get_doc(session, "Sales Order", order["name"])
		assert unknown["custom_order_source"] == "Not recorded", unknown
		status, body = ctx.submit(session, "Sales Order", order["name"])
		assert status == 200, f"source-omitting client could not submit: {status} {body}"
		expected = {"Not recorded": order["name"]}
		for source in ("Phone", "Email", "Field visit", "Walk-in", "Not recorded"):
			order = ctx.make_order(session, 0, custom_order_source=source)
			created.append(order["name"])
			reloaded = ctx.get_doc(session, "Sales Order", order["name"])
			assert reloaded["custom_order_source"] == source, reloaded
			expected[source] = order["name"]
		for source, name in expected.items():
			status, body = session.call(
				"GET",
				"/api/resource/Sales Order",
				query={
					"filters": json.dumps([["name", "in", created], ["custom_order_source", "=", source]]),
					"fields": json.dumps(["name", "custom_order_source"]),
					"limit_page_length": len(created),
				},
			)
			assert status == 200, f"filter {source}: {status} {body}"
			names = {row["name"] for row in body["data"]}
			matches = {name, created[0]} if source == "Not recorded" else {name}
			assert names == matches, f"filter {source}: expected {matches}, got {names}"
	finally:
		for name in reversed(created):
			doc = ctx.get_doc(ctx.admin, "Sales Order", name)
			if doc["docstatus"] == 1:
				status, body = ctx.admin.call(
					"POST", "/api/method/frappe.client.cancel", {"doctype": "Sales Order", "name": name}
				)
				assert status == 200, f"cleanup cancel {name}: {status} {body}"
			status, body = ctx.admin.call("DELETE", f"/api/resource/Sales Order/{name}")
			assert status in (200, 202), f"cleanup delete {name}: {status} {body}"
