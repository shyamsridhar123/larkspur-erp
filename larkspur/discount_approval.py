"""Trusted Sales Order boundary for the framework-independent discount policy."""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from math import isfinite

import frappe
from erpnext.controllers.taxes_and_totals import calculate_taxes_and_totals
from erpnext.setup.utils import get_exchange_rate
from erpnext.stock.get_item_details import (
	get_conversion_factor,
	get_item_price,
	get_party_price_in_stock_uom,
	get_prices_fitting_packing_unit,
	is_party_price,
)
from frappe import _
from frappe.utils import get_datetime, now_datetime

from larkspur.discount_policy import discount_decision

FIELDS = (
	"custom_discount_approval_status",
	"custom_discount_approved_by",
	"custom_discount_approved_at",
	"custom_discount_approved_tier",
)


def _number(value):
	try:
		return Decimal(str(value))
	except InvalidOperation:
		frappe.throw(_("Invalid numeric value. Ask Finance to correct the order."))


def _finite(number):
	# ERPNext's pricing helpers and calculator use binary floats.
	return number.is_finite() and isfinite(float(number))


def _valid(value, positive=False):
	if value is None:
		return False
	number = _number(value)
	return _finite(number) and (number > 0 if positive else number >= 0)


def _read_rate(ctx, item_code):
	# Keep the selected UOM so a row-UOM price can be normalized to the stock
	# actually delivered, rather than assuming the Item master's factor.
	pctx = frappe._dict(ctx, item_code=item_code)
	prices = get_item_price(pctx, item_code, limit=None)
	selected = get_prices_fitting_packing_unit(prices, ctx.qty)
	if (prices or not ctx.qty) and not is_party_price(selected):
		selected = get_party_price_in_stock_uom(ctx, pctx, item_code) or selected
	if not selected and (not prices or not ctx.qty) and ctx.uom != ctx.stock_uom:
		selected = get_item_price(frappe._dict(pctx, uom=ctx.stock_uom), item_code, limit=None)
		if not ctx.qty:
			selected = get_prices_fitting_packing_unit(selected, 0)
	if not selected:
		return None
	price = selected[0]
	if price.uom == ctx.uom:
		factor = get_conversion_factor(item_code, ctx.uom)["conversion_factor"]
		if not _valid(factor, positive=True):
			return None
		return _number(price.price_list_rate) * _number(ctx.conversion_factor) / _number(factor)
	if ctx.price_list_uom_dependant:
		return price.price_list_rate
	return _number(price.price_list_rate) * _number(ctx.conversion_factor)


def reference_rate(doc, row, evaluation_date):
	"""Read-only ERPNext resolution; never use the price auto-insertion wrapper."""
	item = frappe.get_cached_doc("Item", row.item_code)
	price_list = frappe.get_cached_doc("Price List", doc.selling_price_list)
	ctx = frappe._dict(
		doctype=doc.doctype,
		price_list=price_list.name,
		customer=doc.customer,
		uom=row.uom,
		stock_uom=item.stock_uom,
		qty=row.qty,
		conversion_factor=row.conversion_factor,
		transaction_date=evaluation_date,
		batch_no=row.get("batch_no"),
		price_list_uom_dependant=price_list.price_not_uom_dependent,
	)
	rate = _read_rate(ctx, item.name)
	if rate is None and item.variant_of:
		rate = _read_rate(ctx, item.variant_of)
	if rate is None or not _valid(rate, positive=True):
		return None
	exchange = (
		1
		if price_list.currency == doc.currency
		else get_exchange_rate(price_list.currency, doc.currency, evaluation_date, "for_selling")
	)
	if not _valid(exchange, positive=True):
		frappe.throw(_("Cannot resolve the price-list currency conversion. Ask Finance to correct it."))
	converted = _number(rate) * _number(exchange)
	return converted if _valid(converted, positive=True) else None


def _calculated_copy(doc, rates, reference=False):
	copy = frappe.get_doc(doc.as_dict())
	copy.ignore_pricing_rule = 1
	if reference:
		copy.additional_discount_percentage = 0
		copy.discount_amount = 0
		copy.base_discount_amount = 0
	for row, rate in zip(copy.items, rates, strict=True):
		# Rates are already the agreed line prices. Rebuild derived values, not client net amounts.
		row.rate = float(rate)
		row.price_list_rate = float(rate)
		row.discount_percentage = 0
		row.discount_amount = 0
		row.margin_type = ""
		row.margin_rate_or_amount = 0
		row.pricing_rules = ""
		if reference:
			row.mapped_additional_discount_amount = 0
	calculator = calculate_taxes_and_totals(copy)
	return copy, calculator.get_total_for_discount_amount()


def measure_discount(doc, evaluation_date=None):
	"""Return whole basis points, or the approved cannot-measure classification."""
	evaluation_date = evaluation_date or now_datetime().date()
	for field in ("additional_discount_percentage", "discount_amount"):
		if not _finite(_number(doc.get(field) or 0)):
			return -1
	for row in doc.items:
		for field in ("qty", "rate"):
			if not _valid(row.get(field)):
				return -1
		if not _valid(row.conversion_factor, positive=True):
			return -1
		for field in (
			"price_list_rate",
			"net_rate",
			"net_amount",
			"amount",
			"mapped_additional_discount_amount",
		):
			if row.get(field) is not None and not _finite(_number(row.get(field))):
				return -1
	for tax in doc.get("taxes") or ():
		for field in ("rate", "tax_amount"):
			value = _number(tax.get(field) or 0)
			if not _finite(value):
				return -1
	rates = [reference_rate(doc, row, evaluation_date) for row in doc.items]
	if any(rate is None for rate in rates):
		return -1
	reference, _ = _calculated_copy(doc, rates, reference=True)
	actual_rates = [_number(row.rate) for row in doc.items]
	undiscounted, discount_base = _calculated_copy(doc, actual_rates, reference=True)
	percentage = _number(doc.get("additional_discount_percentage") or 0)
	if percentage > 100 and _number(undiscounted.net_total) > 0:
		return -1
	amount = _number(doc.get("discount_amount") or 0)
	if not percentage and amount > 0 and amount > _number(discount_base):
		return -1
	final, _ = _calculated_copy(doc, actual_rates)
	total = Decimal(0)
	reduction = Decimal(0)
	for listed, sold in zip(reference.items, final.items, strict=True):
		if not _valid(listed.net_rate, positive=True) or not _valid(sold.net_rate):
			return -1
		if not _valid(listed.net_amount) or not _valid(sold.net_amount):
			return -1
		# net_amount includes ERPNext's monetary precision and distributed header discount.
		value = _number(listed.net_amount)
		total += value
		reduction += max(value - _number(sold.net_amount), Decimal(0))
	if total <= 0 or reduction > total:
		return -1
	return int((10000 * reduction / total).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _stored(doc):
	if doc.is_new():
		return None
	stored = frappe.db.get_value(
		"Sales Order", doc.name, ["owner", "modified", "docstatus", *FIELDS], as_dict=True, for_update=True
	)
	if stored is None:
		frappe.throw(_("Sales Order no longer exists. Reload the document."))
	# Document's optimistic check precedes hooks; the lock closes the subsequent race window.
	original_modified = getattr(doc, "_original_modified", doc.modified)
	if get_datetime(stored.modified) != get_datetime(original_modified):
		frappe.throw(_("Sales Order changed. Reload before continuing."), frappe.TimestampMismatchError)
	return stored


def _update_operation(stored):
	tier = stored.get(FIELDS[3])
	if tier not in (None, "", "manager", "director"):
		frappe.throw(_("Invalid stored approval tier. Ask Finance to investigate."))
	return "update_" + (tier or "none")


def _pricing_changed(doc):
	# Update Items writes children before reloading/saving the parent, so its
	# persisted rows already contain the proposed values at this hook.
	if doc.flags.ignore_validate_update_after_submit:
		return True
	previous = doc.get_doc_before_save() or frappe.get_doc("Sales Order", doc.name)
	parent_fields = (
		"company",
		"customer",
		"selling_price_list",
		"currency",
		"conversion_rate",
		"apply_discount_on",
		"additional_discount_percentage",
		"discount_amount",
	)
	if any(doc.get(field) != previous.get(field) for field in parent_fields):
		return True
	child_fields = {
		"items": (
			"name",
			"item_code",
			"qty",
			"rate",
			"uom",
			"conversion_factor",
			"batch_no",
			"mapped_additional_discount_amount",
		),
		"taxes": (
			"name",
			"charge_type",
			"account_head",
			"row_id",
			"rate",
			"tax_amount",
			"included_in_print_rate",
			"add_deduct_tax",
			"category",
		),
	}
	for table, fields in child_fields.items():
		current_rows = [tuple(row.get(field) for field in fields) for row in doc.get(table) or ()]
		previous_rows = [tuple(row.get(field) for field in fields) for row in previous.get(table) or ()]
		if current_rows != previous_rows:
			return True
	return False


def check_discount_transition(doc, method=None):
	stored = _stored(doc)
	if method == "before_validate":
		if not stored or stored.docstatus == 0:
			operation = "draft"
		elif getattr(doc, "_action", None) == "cancel":
			operation = "cancel"
		else:
			operation = _update_operation(stored)
	elif method == "before_submit":
		operation = "submit"
	elif method == "before_update_after_submit":
		operation = _update_operation(stored)
	elif method == "before_cancel":
		operation = "cancel"
	elif method == "on_trash":
		operation = "delete_approved" if stored and any(stored.get(f) for f in FIELDS[1:]) else "delete_none"
	else:
		raise ValueError(f"Unknown discount hook: {method}")

	timestamp = now_datetime()
	priced = operation == "submit" or (operation.startswith("update_") and _pricing_changed(doc))
	discount_bp = measure_discount(doc, timestamp.date()) if priced else 0
	roles = frappe.get_roles(frappe.session.user) if priced else ()
	normalized = tuple(
		sorted({r if r in ("Sales Manager", "Sales Director") else "Other Role" for r in roles})
	)
	permission, directive = discount_decision(
		discount_bp=discount_bp,
		approver_roles=normalized,
		approver_is_creator=stored is None or stored.owner == frappe.session.user,
		operation=operation,
	)
	if permission == "deny":
		messages = {
			"needs_manager": _(
				"A Sales Manager or Sales Director other than the creator must submit this order."
			),
			"needs_director": _("A Sales Director other than the creator must submit this order."),
			"refused": _("Discount exceeds 35.00%. Finance must change the price list instead."),
			"unmeasurable": _(
				"Cannot measure this discount. Ask Finance to correct prices or invalid numeric values."
			),
			"amend_required": _(
				"This change exceeds the approval at submission. Cancel and amend the order."
			),
			"retain_approval": _("This order retains approval evidence and cannot be deleted."),
		}
		frappe.throw(messages[directive])
	if directive == "preserve":
		for field in FIELDS:
			doc.set(field, stored.get(field) if stored else None)
	elif directive == "clear":
		for field in FIELDS:
			doc.set(field, None)
	else:
		approved = directive in ("record_manager", "record_director")
		doc.set(FIELDS[0], "Approved" if approved else "Approval not required")
		doc.set(FIELDS[1], frappe.session.user if approved else None)
		doc.set(FIELDS[2], timestamp if approved else None)
		doc.set(FIELDS[3], directive.removeprefix("record_") if approved else None)
	doc.owner = stored.owner if stored else frappe.session.user
