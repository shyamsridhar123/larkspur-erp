"""Settled discount tiers and candidate eligibility for LFS-1.

Lifecycle, activation and conversion rules await D1-D12. An eligible candidate
is not evidence of approval and this kernel alone cannot authorize submission.
"""

from ontofactory.pdd.spec import Spec, finite, subsets

spec = Spec(target="larkspur.discount_policy:discount_decision", item="LFS-1")
spec.domain(
	discount_bp=finite(range(0, 10001)),
	approver_roles=finite(subsets(["Sales Manager", "Sales Director", "Other Role"])),
	approver_is_creator=finite([False, True]),
)


# R2: At or below 10.00%, approval is not required for any candidate.
@spec.ensures("C1", requirement="R2", text="10.00% or less needs no approval")
def no_approval_tier(discount_bp, approver_roles, approver_is_creator, result):
	return discount_bp > 1000 or result == "not_required"


# R3: A non-creator lacking either approval role cannot approve the manager tier.
@spec.ensures("C2", requirement="R3", text="above 10.00% through 20.00% needs a Sales Manager")
def manager_role_required(discount_bp, approver_roles, approver_is_creator, result):
	return not (
		1000 < discount_bp <= 2000
		and not approver_is_creator
		and "Sales Manager" not in approver_roles
		and "Sales Director" not in approver_roles
	) or result == "needs_manager"


# R6: A non-creator manager or director is eligible to approve the manager tier.
@spec.ensures("C3", requirement="R6", text="a Sales Director may also approve the Sales Manager tier")
def manager_or_director_eligible(discount_bp, approver_roles, approver_is_creator, result):
	return not (
		1000 < discount_bp <= 2000
		and not approver_is_creator
		and ("Sales Manager" in approver_roles or "Sales Director" in approver_roles)
	) or result == "eligible"


# R4: A non-creator without the director role cannot approve the director tier.
@spec.ensures("C4", requirement="R4", text="above 20.00% through 35.00% needs the Sales Director")
def director_role_required(discount_bp, approver_roles, approver_is_creator, result):
	return not (
		2000 < discount_bp <= 3500
		and not approver_is_creator
		and "Sales Director" not in approver_roles
	) or result == "needs_director"


# R4: A non-creator director is eligible to approve through exactly 35.00%.
@spec.ensures("C5", requirement="R4", text="a non-creator Sales Director may approve through 35.00%")
def director_eligible(discount_bp, approver_roles, approver_is_creator, result):
	return not (
		2000 < discount_bp <= 3500
		and not approver_is_creator
		and "Sales Director" in approver_roles
	) or result == "eligible"


# R5: No role, including an otherwise authorized director, permits more than 35.00%.
@spec.ensures("C6", requirement="R5", text="more than 35.00% is refused for everyone")
def maximum_is_absolute(discount_bp, approver_roles, approver_is_creator, result):
	return discount_bp <= 3500 or result == "refused"


# R7: The creator cannot approve their own order in the manager tier.
@spec.ensures("C7", requirement="R7", text="the creator still needs another manager-tier approver")
def creator_needs_manager(discount_bp, approver_roles, approver_is_creator, result):
	return not (1000 < discount_bp <= 2000 and approver_is_creator) or result == "needs_manager"


# R7: The creator cannot approve their own order in the director tier.
@spec.ensures("C8", requirement="R7", text="the creator still needs another Sales Director")
def creator_needs_director(discount_bp, approver_roles, approver_is_creator, result):
	return not (2000 < discount_bp <= 3500 and approver_is_creator) or result == "needs_director"


# R8, R9: The integer discount must measure the actual combined reduction under D3-D6.
spec.trusted(
	"T1",
	guards="ERPNext pricing pipeline, Sales Order item/reference/discount fields and basis-point conversion",
	assumes="the adapter supplies the authoritative combined discount in integer basis points under the approved rounding and amount rules and explicitly rejects unrepresentable inputs",
	test="larkspur/setup/test_discount_approval.py::test_discount_measurement_boundary",
)

# R3, R4, R6, R7: Framework identity, roles and persisted ownership define the candidate inputs.
spec.trusted(
	"T2",
	guards="frappe.session.user, frappe.get_roles and persisted Sales Order owner reads",
	assumes="session identity and stored creator identity cannot be client-forged and role lookup includes current direct and profile roles before normalization into the finite role domain",
	test="larkspur/setup/test_discount_approval.py::test_identity_roles_and_creator_boundary",
)

# R1, R2, R10: Framework access checks remain separate from the policy decision.
spec.trusted(
	"T3",
	guards="authenticated framework dispatch and Sales Order check_permission",
	assumes="server entry points enforce document permissions for the requested action without treating policy eligibility as a permission grant",
	test="larkspur/setup/test_discount_approval.py::test_permission_boundary",
)

# R1, R2, R3, R4, R5, R10: Real pre-transition hooks enforce the kernel result.
spec.trusted(
	"T4",
	guards="larkspur.hooks.doc_events Sales Order pre-transition handlers and frappe.ValidationError",
	assumes="supported Sales Order save and submit paths call the imported policy function before the guarded transition and validation errors leave refused transitions unpersisted",
	test="larkspur/setup/test_discount_approval.py::test_transition_and_error_boundary",
)

# R3, R4, R7, R10, R11, R12: Stored evidence must correspond to this exact order revision.
spec.trusted(
	"T5",
	guards="Sales Order approval-history database reads/writes, revision checks and transaction boundaries",
	assumes="only successful authorized server actions persist approval evidence for the checked revision and concurrent changes, copied data or client writes cannot manufacture valid approval",
	test="larkspur/setup/test_discount_approval.py::test_approval_evidence_boundary",
)

# R12, R13: Server time supplies evidence timestamps and the approved activation classification.
spec.trusted(
	"T6",
	guards="frappe.utils.now_datetime and site timezone/date conversion",
	assumes="server-derived time is stored and classified under the approved effective-date rule without using client-provided approval timestamps",
	test="larkspur/setup/test_discount_approval.py::test_time_and_activation_boundary",
)

# R1, R11, R12: Installation and migration provide the approved metadata on real sites.
spec.trusted(
	"T7",
	guards="create_custom_fields, after_install and larkspur.patches.txt post_model_sync migration",
	assumes="fresh installation and repeated upgrades create the intended approval metadata idempotently without removing existing order-source fields or hooks",
	test="larkspur/setup/test_discount_approval.py::test_schema_installation_boundary",
)

# R11, R12: Finance must actually be able to read the persisted evidence.
spec.trusted(
	"T8",
	guards="Sales Order and approval-history field permissions and normal document reads",
	assumes="the approved Finance audience can read correct approval identity and time while unauthorized reads and client changes to evidence remain denied",
	test="larkspur/setup/test_discount_approval.py::test_finance_visibility_boundary",
)

# R10, R11: Lifecycle glue must report changes and states faithfully to the revised kernel.
spec.trusted(
	"T9",
	guards="Sales Order lifecycle doc_events and stored revision/docstatus/history values",
	assumes="supported edit, cancel, amend and delete routes expose the actual prior and proposed states to the imported policy function before enforcing the approved lifecycle decision",
	test="larkspur/setup/test_discount_approval.py::test_lifecycle_boundary",
)
