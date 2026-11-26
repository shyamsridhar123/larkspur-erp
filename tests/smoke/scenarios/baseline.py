"""Baseline scenarios that hold before any factory work item: the firm exists and can sell."""

import json


def scenario_firm_master_data(ctx):
    for doctype, n in (("Customer", 3), ("Item", 4)):
        status, body = ctx.admin.call("GET", f"/api/resource/{doctype}", query={"limit_page_length": 50})
        assert status == 200 and len(body["data"]) >= n, f"expected >= {n} {doctype}"


def scenario_sales_user_can_submit_undiscounted_order(ctx):
    order = ctx.make_order(ctx.as_role["sales_user"], 0)
    status, body = ctx.submit(ctx.as_role["sales_user"], "Sales Order", order["name"])
    assert status == 200, f"plain order did not submit: {status} {json.dumps(body)[:300]}"
