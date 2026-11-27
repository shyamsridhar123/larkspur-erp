"""Discount approval decisions; all measurements and framework facts are supplied by the caller."""


def discount_decision(discount_bp, approver_roles, approver_is_creator, operation):
	if operation == "draft":
		return ("allow", "clear")
	if operation in ("cancel", "delete_none"):
		return ("allow", "preserve")
	if operation == "delete_approved":
		return ("deny", "retain_approval")
	if discount_bp == -1:
		return ("deny", "unmeasurable")
	if discount_bp > 3500:
		return ("deny", "refused")
	if operation == "submit":
		if discount_bp <= 1000:
			return ("allow", "not_required")
		if discount_bp <= 2000:
			if not approver_is_creator and (
				"Sales Manager" in approver_roles or "Sales Director" in approver_roles
			):
				return ("allow", "record_manager")
			return ("deny", "needs_manager")
		if not approver_is_creator and "Sales Director" in approver_roles:
			return ("allow", "record_director")
		return ("deny", "needs_director")
	if operation == "update_none" and discount_bp > 1000:
		return ("deny", "amend_required")
	if operation == "update_manager" and discount_bp > 2000:
		return ("deny", "amend_required")
	if operation in ("update_none", "update_manager", "update_director"):
		return ("allow", "preserve")
	raise ValueError("Unknown discount operation")
