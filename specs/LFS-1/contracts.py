"""LFS-1: approval at submission and the lifecycle decisions approved in D1-D21.

D22-D25 remain open. In particular, lower-tier updates are allowed, but their
evidence directive is intentionally not pinned until D23 is answered.
"""

from ontofactory.pdd.spec import Spec, finite, subsets

spec = Spec(target="larkspur.discount_policy:discount_decision", item="LFS-1")
spec.domain(
	discount_bp=finite(range(-1, 10001)),
	approver_roles=finite(subsets(["Sales Manager", "Sales Director", "Other Role"])),
	approver_is_creator=finite([False, True]),
	operation=finite(
		[
			"draft",
			"submit",
			"update_none",
			"update_manager",
			"update_director",
			"cancel",
			"delete_none",
			"delete_approved",
		]
	),
)


# R2: Submission at 10.00% or less needs no approval or approval timestamp (D9).
@spec.ensures("C1", requirement="R2", text="10.00% or less submits without approval")
def no_approval_tier(discount_bp, approver_roles, approver_is_creator, operation, result):
	return not (operation == "submit" and 0 <= discount_bp <= 1000) or result == (
		"allow", "not_required"
	)


# R3: A non-creator without either approval role cannot submit in the manager tier.
@spec.ensures("C2", requirement="R3", text="above 10.00% through 20.00% needs a Sales Manager")
def manager_role_required(discount_bp, approver_roles, approver_is_creator, operation, result):
	return not (
		operation == "submit"
		and 1000 < discount_bp <= 2000
		and not approver_is_creator
		and "Sales Manager" not in approver_roles
		and "Sales Director" not in approver_roles
	) or result == ("deny", "needs_manager")


# R6: A non-creator manager or director submits and records manager-tier approval.
@spec.ensures("C3", requirement="R6", text="a Sales Director may also approve the Sales Manager tier")
def manager_or_director_approves(discount_bp, approver_roles, approver_is_creator, operation, result):
	return not (
		operation == "submit"
		and 1000 < discount_bp <= 2000
		and not approver_is_creator
		and ("Sales Manager" in approver_roles or "Sales Director" in approver_roles)
	) or result == ("allow", "record_manager")


# R4: A non-creator without the director role cannot submit in the director tier.
@spec.ensures("C4", requirement="R4", text="above 20.00% through 35.00% needs the Sales Director")
def director_role_required(discount_bp, approver_roles, approver_is_creator, operation, result):
	return not (
		operation == "submit"
		and 2000 < discount_bp <= 3500
		and not approver_is_creator
		and "Sales Director" not in approver_roles
	) or result == ("deny", "needs_director")


# R4: A non-creator director submits through exactly 35.00% and records approval.
@spec.ensures("C5", requirement="R4", text="a non-creator Sales Director approves through 35.00%")
def director_approves(discount_bp, approver_roles, approver_is_creator, operation, result):
	return not (
		operation == "submit"
		and 2000 < discount_bp <= 3500
		and not approver_is_creator
		and "Sales Director" in approver_roles
	) or result == ("allow", "record_director")


# R5: No role or creator identity permits submission above 35.00% (D12).
@spec.ensures("C6", requirement="R5", text="more than 35.00% is refused for everyone at submit")
def maximum_is_absolute(discount_bp, approver_roles, approver_is_creator, operation, result):
	return not (operation == "submit" and discount_bp > 3500) or result == ("deny", "refused")


# R7: The creator cannot approve their own manager-tier order by submitting it.
@spec.ensures("C7", requirement="R7", text="the creator still needs another manager-tier submitter")
def creator_needs_manager(discount_bp, approver_roles, approver_is_creator, operation, result):
	return not (
		operation == "submit" and 1000 < discount_bp <= 2000 and approver_is_creator
	) or result == ("deny", "needs_manager")


# R7: Even a director cannot submit their own approval-required director-tier order.
@spec.ensures("C8", requirement="R7", text="the creator still needs another Sales Director")
def creator_needs_director(discount_bp, approver_roles, approver_is_creator, operation, result):
	return not (
		operation == "submit" and 2000 < discount_bp <= 3500 and approver_is_creator
	) or result == ("deny", "needs_director")


# R8: A missing price or zero order reference total cannot authorize a priced transition (D6).
@spec.ensures("C9", requirement="R8", text="an unmeasurable order cannot submit or update its items")
def unmeasurable_is_denied(discount_bp, approver_roles, approver_is_creator, operation, result):
	return not (
		discount_bp == -1
		and operation in ("submit", "update_none", "update_manager", "update_director")
	) or result == ("deny", "unmeasurable")


# R5: A previous approval never permits a submitted-item update above the absolute cap.
@spec.ensures("C10", requirement="R5", text="Update Items cannot exceed 35.00%")
def update_maximum_is_absolute(discount_bp, approver_roles, approver_is_creator, operation, result):
	return not (
		operation in ("update_none", "update_manager", "update_director") and discount_bp > 3500
	) or result == ("deny", "refused")


# R10: Draft saves carry no approval and remain correctable even above the maximum (D2, D12).
@spec.ensures("C11", requirement="R10", text="drafts are allowed without storing approval")
def draft_has_no_approval(discount_bp, approver_roles, approver_is_creator, operation, result):
	return operation != "draft" or result == ("allow", "clear")


# R10: An unapproved submitted order cannot acquire approval through Update Items (D1).
@spec.ensures("C12", requirement="R10", text="an update needing new approval requires cancellation and amendment")
def update_without_approval(discount_bp, approver_roles, approver_is_creator, operation, result):
	return not (operation == "update_none" and 1000 < discount_bp <= 3500) or result == (
		"deny", "amend_required"
	)


# R10: Even a director editor cannot raise an order above its recorded manager tier (D1).
@spec.ensures("C13", requirement="R10", text="a manager-approved order cannot update into the director tier")
def update_needs_higher_tier(discount_bp, approver_roles, approver_is_creator, operation, result):
	return not (operation == "update_manager" and 2000 < discount_bp <= 3500) or result == (
		"deny", "amend_required"
	)


# R10: A same-manager-tier update preserves the original authority regardless of current roles (D1, D11).
@spec.ensures("C14", requirement="R10", text="same-manager-tier updates keep the original approval")
def manager_update_preserves(discount_bp, approver_roles, approver_is_creator, operation, result):
	return not (operation == "update_manager" and 1000 < discount_bp <= 2000) or result == (
		"allow", "preserve"
	)


# R10: A same-director-tier update needs no new approval or role recheck (D1, D11).
@spec.ensures("C15", requirement="R10", text="same-director-tier updates keep the original approval")
def director_update_preserves(discount_bp, approver_roles, approver_is_creator, operation, result):
	return not (operation == "update_director" and 2000 < discount_bp <= 3500) or result == (
		"allow", "preserve"
	)


# R10: Updates within the no-approval tier are allowed without inventing evidence (D1).
@spec.ensures("C16", requirement="R10", text="no-approval orders may update within 10.00%")
def no_approval_update(discount_bp, approver_roles, approver_is_creator, operation, result):
	return not (operation == "update_none" and 0 <= discount_bp <= 1000) or result == (
		"allow", "preserve"
	)


# R10: D1 allows movement down a tier, but D23 must settle the evidence directive.
@spec.ensures("C17", requirement="R10", text="updates to a lower required tier are allowed")
def lower_tier_update_allowed(discount_bp, approver_roles, approver_is_creator, operation, result):
	return not (
		(operation == "update_manager" and 0 <= discount_bp <= 1000)
		or (operation == "update_director" and 0 <= discount_bp <= 2000)
	) or (isinstance(result, tuple) and len(result) == 2 and result[0] == "allow")


# R11: Cancellation retains the original approval identity, time and tier (D10).
@spec.ensures("C18", requirement="R11", text="cancelling keeps the approval fields")
def cancellation_preserves(discount_bp, approver_roles, approver_is_creator, operation, result):
	return operation != "cancel" or result == ("allow", "preserve")


# R11: An approval-bearing cancelled order cannot be deleted, by any role (D10).
@spec.ensures("C19", requirement="R11", text="a cancelled order carrying approval cannot be deleted")
def approval_cannot_be_deleted(discount_bp, approver_roles, approver_is_creator, operation, result):
	return operation != "delete_approved" or result == ("deny", "retain_approval")


# R10: The policy adds no deletion restriction to an order without approval (D10).
@spec.ensures("C20", requirement="R10", text="normal deletion remains available without approval evidence")
def unapproved_deletion(discount_bp, approver_roles, approver_is_creator, operation, result):
	return operation != "delete_none" or result == ("allow", "preserve")


# R8, R9: D3-D6 define the measurement conversion; remaining cases await D22, D24, D25.
spec.trusted(
	"T1",
	guards="ERPNext server price lookup, Sales Order item and discount fields, tax/UOM/currency and basis-point conversion",
	assumes="the adapter supplies the authoritative per-line non-offsetting combined reduction rounded half-up once to basis points and faithfully classifies missing prices or a zero reference total",
	test="larkspur\\setup\\test_discount_approval.py::test_discount_measurement_boundary",
)

# R3, R4, R6, R7: Session roles and stored ownership, not request payloads, identify the submitter.
spec.trusted(
	"T2",
	guards="frappe.session.user, frappe.get_roles and persisted Sales Order owner reads",
	assumes="session identity and stored creator identity cannot be client-forged and role lookup includes current direct and profile roles before normalization into the finite role domain",
	test="larkspur\\setup\\test_discount_approval.py::test_identity_roles_and_creator_boundary",
)

# R1, R2, R10: Policy eligibility never grants framework document access.
spec.trusted(
	"T3",
	guards="authenticated framework dispatch and Sales Order check_permission",
	assumes="server entry points enforce document permissions for the requested action independently of policy eligibility",
	test="larkspur\\setup\\test_discount_approval.py::test_permission_boundary",
)

# R1, R2, R3, R4, R5, R10, R13: Hook errors block real transitions from deployment onward.
spec.trusted(
	"T4",
	guards="larkspur.hooks.doc_events Sales Order before_submit and before_update_after_submit with frappe.ValidationError",
	assumes="supported submission and submitted-update paths invoke the imported policy before completion and a validation error atomically rolls back the parent and all item changes",
	test="larkspur\\setup\\test_discount_approval.py::test_transition_and_error_boundary",
)

# R3, R4, R7, R10, R11, R12: D2 records only authentic server-controlled submission evidence.
spec.trusted(
	"T5",
	guards="Sales Order approval-field database reads and writes, stored tier, revision checks and transaction boundaries",
	assumes="only an allowed submit transaction records its authenticated actor and time and concurrent edits or client field writes cannot manufacture or replace approval evidence",
	test="larkspur\\setup\\test_discount_approval.py::test_approval_evidence_boundary",
)

# R12, R13: D7 removes effective-date classification; D18 retains authentic server timestamps.
spec.trusted(
	"T6",
	guards="frappe.utils.now_datetime and server-side timestamp storage",
	assumes="persisted approval timestamps come from server time rather than the client without delaying enforcement to the policy date",
	test="larkspur\\setup\\test_discount_approval.py::test_time_and_activation_boundary",
)

# R1, R11, R12, R13: Idempotent setup adds parent fields without fabricated historical approvals.
spec.trusted(
	"T7",
	guards="create_custom_fields, after_install and larkspur.patches.txt post_model_sync migration",
	assumes="install and repeated upgrades create read-only no-copy approval fields without changing existing order-source customization or backfilling submitted orders",
	test="larkspur\\setup\\test_discount_approval.py::test_schema_installation_boundary",
)

# R11, R12: D8 and D9 require actual Accounts User reads, not merely stored columns.
spec.trusted(
	"T8",
	guards="Sales Order field permissions and normal document reads",
	assumes="existing Accounts User readers see correct approval identity and time or the approved no-approval presentation while unauthorized reads and client evidence writes are denied",
	test="larkspur\\setup\\test_discount_approval.py::test_finance_visibility_boundary",
)

# R10, R11, R13: Lifecycle adapters extract persisted facts and apply the kernel's directive.
spec.trusted(
	"T9",
	guards="Sales Order before_validate, before_cancel, on_trash and before_update_after_submit with stored docstatus and approval fields",
	assumes="supported lifecycle routes faithfully supply the operation and stored approval tier to the imported policy before persistence and clear draft copies while preserving cancellation evidence",
	test="larkspur\\setup\\test_discount_approval.py::test_lifecycle_boundary",
)
