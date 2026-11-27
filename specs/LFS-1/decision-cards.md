# Decision cards: LFS-1

## D1: What happens when an approved order is changed afterwards?

Requirement: R10
Why it matters: The approval may cease to cover the order submitted, and the pure function needs explicit revision/state inputs once this is decided.

Context: The policy explicitly leaves this undecided. The current local Sales Order hook only defaults order source and has no approval invalidation behavior.

```python
# larkspur\hooks.py:170-174
doc_events = {
	"Sales Order": {
		"before_insert": "larkspur.setup.sales_order.set_order_source_on_insert",
	}
}
```

Options:
- A. Invalidate approval on changes to pricing, quantities, items, customer, company, currency or price list, but retain it for unrelated text changes (recommended). Consequence: specify the exact covered snapshot, reject stale approval on submit and require reapproval.
- B. Invalidate on every saved edit. Consequence: simpler revision matching but even harmless edits need reapproval.
- C. Retain approval while the effective discount stays in the approved tier. Consequence: fewer approvals but materially different orders may reuse one approval.

Answer: Approval happens at submission (D2), so a draft never carries an approval and draft edits need no invalidation rule. After submission, a change through Update Items is checked again: if the new discount needs a higher tier than the approval on record (or any approval, when the order needed none), the change is refused, and the order must be cancelled and amended; the amendment needs its own approval at submission. The written policy leaves this open; this is the simulated Sales Operations decision for the sandbox.
Approved by: sandbox-operator (simulated Larkspur approver)

## D2: How does an authorized person approve an order?

Requirement: R10
Why it matters: A candidate being eligible is not evidence that they actually approved, and the choice determines actions, persisted states and UI.

Context: Sales users and managers already have submit permission; no approval action exists in the local customization. Approval must precede submission, but the policy does not say whether these are separate actions.

```python
# larkspur\setup\sales_order.py:25-27
def set_order_source_on_insert(doc, method=None):
	if doc.get("custom_order_source") in (None, ""):
		doc.custom_order_source = "Not recorded"
```

Options:
- A. Separate explicit Approve action on a saved draft, followed by ordinary submission (recommended). Consequence: add an authenticated server action and a button; the submitter may differ from the approver.
- B. An eligible non-creator explicitly confirms approval as part of Submit. Consequence: record approval before the submit transition in the same transaction, with no reusable draft approval.
- C. Use a configured Frappe Workflow. Consequence: agree exact states and transition permissions before adding workflow data and revising the pure contract.

Answer: B. Submitting is the approval. When the discount needs approval, only an eligible person who did not create the order may submit it, and the server records that person and the server time as the approver in the same transaction as the submit. No separate Approve button and no stored draft approval.
Approved by: sandbox-operator (simulated Larkspur approver)

## D3: How are fractional basis points rounded to the policy's two decimal places?

Requirement: R9
Why it matters: A raw value of 10.005% can fall on different sides of the manager threshold depending on rounding.

Context: The order percentage field is a Float with no field-specific precision; the policy specifies two decimal places, not a tie-breaking rule or intermediate rounding.

```python
# .ontofactory\upstream\erpnext\selling\doctype\sales_order\sales_order.json:894-900
  {
   "fieldname": "additional_discount_percentage",
   "fieldtype": "Float",
   "hide_days": 1,
   "hide_seconds": 1,
   "label": "Additional Discount Percentage",
   "print_hide": 1
```

Options:
- A. Decimal half-up once on the final aggregate ratio (recommended). Consequence: 10.005% becomes 10.01%; retain intermediate precision and test all threshold ties.
- B. Decimal half-even once on the final ratio. Consequence: 10.005% becomes 10.00%; some ties need no approval.
- C. Round upward to the next basis point. Consequence: no positive fraction escapes escalation, but the measurement is systematically conservative.

Answer: A. Round half-up once, on the final total discount ratio, to whole basis points (two decimal places of a percent). 10.005% becomes 10.01% and needs a Sales Manager.
Approved by: sandbox-operator (simulated Larkspur approver)

## D4: Which price-list value is authoritative for measuring the reduction?

Requirement: R8
Why it matters: Client-supplied or stale reference rates can conceal a discount, while live repricing can change the tier after approval.

Context: Item rows store a read-only price-list rate, but read-only metadata alone is not proof of server-side provenance. The source does not establish whether Finance means a saved snapshot or the current price list.

```python
# .ontofactory\upstream\erpnext\selling\doctype\sales_order_item\sales_order_item.json:272-283
  {
   "fieldname": "price_list_rate",
   "fieldtype": "Currency",
   "label": "Price List Rate",
   "oldfieldname": "ref_rate",
   "oldfieldtype": "Currency",
   "options": "currency",
   "print_hide": 1,
   "print_width": "70px",
   "read_only": 1,
   "width": "70px"
  },
```

Options:
- A. Capture server-resolved price-list rates for each item/UOM/currency at approval and bind them to the approved revision (recommended). Consequence: stable evidence; new pricing-relevant edits require a fresh resolution under D1.
- B. Re-resolve the current price list on every submission. Consequence: policy follows current prices, but a price-list change can invalidate approval without an order edit.
- C. Use stored item price-list rates after independently validating their provenance. Consequence: less repricing work, but the implementation must demonstrate they cannot be forged.

Answer: B. Measure against the current price list at submission, which is the moment of approval under D2. Do not trust a price-list rate sent by a client. A line whose item has no price in the order's price list cannot be measured (D6).
Approved by: sandbox-operator (simulated Larkspur approver)

## D5: How should taxes and currency affect the combined line and order discount?

Requirement: R8
Why it matters: Adding the additional percentage to line percentages is incorrect, and subtracting an order discount twice overstates the reduction.

Context: ERPNext can distribute an order discount into item net amounts and supports both Grand Total and Net Total. Tax-inclusive pricing makes a naive reference-total minus net-total formula ambiguous.

```python
# .ontofactory\upstream\erpnext\controllers\taxes_and_totals.py:1090-1101
					adjusted_net_amount = (
						net_amount - flt(self.doc.discount_amount) * net_amount / total_for_discount_amount
					)
					item._unrounded_net_amount = adjusted_net_amount if use_unrounded_net else None
					net_total.unrounded += adjusted_net_amount
					distributed_amount = item.net_amount - flt(
						adjusted_net_amount, item.precision("net_amount")
					)
					item.net_amount = flt(adjusted_net_amount, item.precision("net_amount"))
					item.distributed_discount_amount = flt(
						distributed_amount, item.precision("distributed_discount_amount")
					)
```

Options:
- A. Compare tax-exclusive price-list merchandise value with final tax-exclusive merchandise value after all discounts in one transaction currency (recommended). Consequence: exclude taxes and charges; verify ERPNext's allocation for both discount modes without double counting.
- B. Compare tax-inclusive before/after order totals. Consequence: taxes and charges affect escalation; document how they enter the price-list denominator.
- C. Have Finance provide an explicit alternate allocation formula. Consequence: defer amount conversion and its empirical expectations until that formula is approved.

Answer: A. Compare the tax-exclusive price-list value of the merchandise with the final tax-exclusive merchandise value after line and order discounts, in the order's transaction currency. Taxes and charges do not count. This applies to both Grand Total and Net Total discounts.
Approved by: sandbox-operator (simulated Larkspur approver)

## D6: What should happen to zero reference values and other amounts outside ordinary positive-price orders?

Requirement: R8
Why it matters: A zero denominator has no percentage; free lines, negative rates, surcharges and non-finite numeric values cannot silently become a zero discount.

Context: Quantity is a Float, and zero/negative/exceptional reference values are not addressed by the policy. The finite kernel only covers an already valid 0-100% measurement.

```python
# .ontofactory\upstream\erpnext\selling\doctype\sales_order_item\sales_order_item.json:213-224
  {
   "columns": 1,
   "fieldname": "qty",
   "fieldtype": "Float",
   "in_list_view": 1,
   "label": "Quantity",
   "non_negative": 1,
   "oldfieldname": "qty",
   "oldfieldtype": "Currency",
   "print_width": "100px",
   "reqd": 1,
   "width": "100px"
```

Options:
- A. Reject unmeasurable orders at the policy gate with an explicit error and Finance remediation; treat measurable surcharges as no reduction (recommended). Consequence: define exact valid amount conditions before implementing conversion, including free-line treatment and discounts beyond 100%.
- B. Permit zero-value orders without approval, reject other unmeasurable inputs. Consequence: add an explicit zero-value exception and prove it in the kernel.
- C. Route unmeasurable orders for separate Finance review. Consequence: define a new role/action/state and expand the spec before implementation.

Answer: A. If the order's price-list value is zero, or a line has no price-list rate, refuse the submit with a message to ask Finance to price the item. A line sold above its price-list rate counts as no reduction for that line and does not offset discounts on other lines. A free line (rate 0 against a positive price-list rate) counts as a full reduction for that line.
Approved by: sandbox-operator (simulated Larkspur approver)

## D7: How does the effective date apply to existing and newly submitted orders?

Requirement: R13
Why it matters: The policy says effective 2026-12-01 but does not choose creation date, transaction date or submission time, timezone, or grandfathering.

Context: Existing Sales Orders can already be submitted without this check; the sandbox has a configured local timezone. The table says approval is needed before submission.

```python
# larkspur\setup\firm.py:39-43
SETUP_ARGS = {
	"language": "English",
	"country": "United States",
	"timezone": "America/Chicago",
	"currency": "USD",
```

Options:
- A. Apply from midnight 2026-12-01 in the site's timezone to all submissions thereafter, including old drafts, leaving already submitted records unchanged (recommended). Consequence: model activation explicitly; do not fabricate historical approvals.
- B. Apply only to orders created on or after that date. Consequence: old drafts remain exempt and the kernel needs a trusted creation-date classification.
- C. Activate on deployment for all drafts. Consequence: the policy owner must approve a rollout exception to the written effective date.

Answer: C. Enforce from deployment for every submission after it, including old drafts; already submitted orders are unchanged. The simulated policy owner approves this rollout exception to the written 2026-12-01 date so the sandbox can exercise the rule now.
Approved by: sandbox-operator (simulated Larkspur approver)

## D8: Who in Finance must see the approval and through which surface?

Requirement: R11
Why it matters: The issue names a department, not a permission role or a report; broadening read permissions could expose other sales information.

Context: The Sales Order permission table grants Accounts User read/report, but no confirmed role named Finance. The existing app has no approval display.

```python
# .ontofactory\upstream\erpnext\selling\doctype\sales_order\sales_order.json:1834-1840
  {
   "email": 1,
   "print": 1,
   "read": 1,
   "report": 1,
   "role": "Accounts User"
  },
```

Options:
- A. Existing Accounts User readers see read-only approval identity/time/history on Sales Order (recommended). Consequence: no new broad role or report; test an actual Accounts User.
- B. Named Finance readers use a dedicated report with approved narrow permissions. Consequence: identify the existing role or authorize a new one and revise the file plan before implementation.
- C. Both document history and a dedicated report are required. Consequence: larger UI/report scope and additional permission boundaries must be specified.

Answer: A. Accounts User readers see who approved and when, read-only, on the Sales Order itself. No new role and no new report.
Approved by: sandbox-operator (simulated Larkspur approver)

## D9: What should Finance see on discounted orders that need no approval?

Requirement: R11
Why it matters: "Each discounted order" includes 0.01-10.00%, while the policy explicitly says those orders need no approval.

Context: No approval fields exist in the local customization. Recording the submitter as approver would create misleading evidence of an approval that never occurred.

No existing code.

Options:
- A. Show "Approval not required", with no approver or approval timestamp (recommended). Consequence: preserve no-approval submission and make the absence explicit for Finance.
- B. Record a distinct system policy evaluation identity/time, clearly not a human approval. Consequence: add separate evaluation metadata and matching kernel outcome/state.
- C. Require an explicit optional acknowledgement for every positive discount. Consequence: the owner must reconcile the additional workflow with "no approval needed" before building it.

Answer: A. Orders at 10.00% or less show Approval not required, with no approver and no approval time.
Approved by: sandbox-operator (simulated Larkspur approver)

## D10: What approval history survives cancellation, amendment and deletion?

Requirement: R11
Why it matters: Copying an old approval to an amended order can authorize a different transaction; deletion can erase Finance's evidence.

Context: Standard Sales User permissions include amend, cancel and delete. There is no local approval retention rule.

```python
# .ontofactory\upstream\erpnext\selling\doctype\sales_order\sales_order.json:1790-1803
  {
   "amend": 1,
   "cancel": 1,
   "create": 1,
   "delete": 1,
   "email": 1,
   "print": 1,
   "read": 1,
   "report": 1,
   "role": "Sales User",
   "share": 1,
   "submit": 1,
   "write": 1
  },
```

Options:
- A. Retain approval history on cancellation, require a new approval for an amendment and prevent deletion of approval-bearing orders (recommended). Consequence: server-controlled history, no-copy approval data and lifecycle guards become specified behavior.
- B. Retain cancellation history but allow normal deletion. Consequence: Finance visibility is guaranteed only while the order exists.
- C. Require independently retained approval records even after order deletion. Consequence: specify a separate audit DocType, retention period and permissions before revising this plan.

Answer: A. Cancelling keeps the approval fields on the cancelled order. An amendment starts with no approval (the fields are not copied) and needs its own approval at submission. A cancelled order that carries an approval cannot be deleted.
Approved by: sandbox-operator (simulated Larkspur approver)

## D11: Does an approval expire or cease to count when the approver loses their role or account access?

Requirement: R10
Why it matters: Eligibility at approval time and eligibility at submit time are different policies, and time-based expiry needs explicit pure inputs.

Context: Roles can change, including through profiles. The policy does not state an expiry or a recheck rule.

```python
# .ontofactory\upstream\frappe-core\doctype\user\user.py:286-293
		new_roles = set()
		for role_profile in self.role_profiles:
			role_profile = frappe.get_cached_doc("Role Profile", role_profile.role_profile)
			new_roles.update(role.role for role in role_profile.roles)

		# Remove invalid roles and add new ones
		self.roles = [r for r in self.roles if r.role in new_roles]
		self.append_roles(*new_roles)
```

Options:
- A. Record authority at approval time with no time expiry; apply D1 for order changes (recommended). Consequence: later role removal does not rewrite historical authority, but subsequent approvals use current roles.
- B. Recheck that the approver is enabled and authorized at submit time. Consequence: role removal can block a previously approved unchanged order.
- C. Add a fixed expiry as well as a role recheck. Consequence: a person must supply the duration and timezone rules, followed by finite age/state domains in the contract.

Answer: A. Authority is checked once, at approval, which is the submit under D2. No expiry. A later role change does not undo a past approval.
Approved by: sandbox-operator (simulated Larkspur approver)

## D12: Must the 35% maximum also prevent saving a draft?

Requirement: R5
Why it matters: "Nothing above 35%" may prohibit even drafts, whereas the policy table specifically governs approval before submission.

Context: The existing smoke helper expects draft creation to succeed before it tries submission; enforcing the maximum during draft validation would require refusal scenarios to create requests directly.

```python
# tests\smoke\run.py:134-137
		doc.update(extra)
		status, body = session.call("POST", "/api/resource/Sales Order", doc)
		assert status == 200, f"create Sales Order ({discount_pct}%): {status} {str(body)[:300]}"
		return body["data"]
```

Options:
- A. Reject approval and submission above 35%, but allow drafts to be corrected (recommended). Consequence: use direct REST submit refusal with a successful draft save as an intentional distinction.
- B. Reject every draft save above 35% as well. Consequence: apply the same kernel refusal to validation and test creation/update refusal without changing the protected smoke runner.

Answer: A. Drafts above 35.00% may be saved so they can be corrected. Submission above 35.00% is refused for everyone, with a message that Finance must change the price list instead.
Approved by: sandbox-operator (simulated Larkspur approver)

## D13: Do you accept that the ERPNext pricing pipeline and discount-to-basis-point adapter supply the policy's authoritative total discount without double counting?

Requirement: R8
Why it matters: The proof only receives an integer; an incorrect conversion makes a correct threshold decision protect the wrong amount.

Context: T1 depends on approved D3-D6. Tax allocation and price-list provenance must be tested against real documents, not mocked totals. `test_discount_measurement_boundary` checks line-only, order-only, combined, amount-based, tax-inclusive, currency/UOM, forged reference rates and malformed/zero inputs.

```python
# .ontofactory\upstream\erpnext\selling\doctype\sales_order\sales_order.json:869-876
   "default": "Grand Total",
   "fieldname": "apply_discount_on",
   "fieldtype": "Select",
   "hide_days": 1,
   "hide_seconds": 1,
   "label": "Apply Additional Discount On",
   "options": "\nGrand Total\nNet Total",
   "print_hide": 1
```

Options:
- A. Accept (recommended). Consequence: T1 is carried by `larkspur\setup\test_discount_approval.py::test_discount_measurement_boundary` on the real test site after D3-D6 are answered.
- B. Do not accept. Consequence: investigate an authoritative server calculator and revise the conversion boundary/spec before implementation.

Answer: A. Accept, with the measurement rules in D3 to D6.
Approved by: sandbox-operator (simulated Larkspur approver)

## D14: Do you accept that authenticated session identity, stored order ownership and Frappe role lookup supply the true approver roles and creator comparison?

Requirement: R7
Why it matters: Trusting client identity, a modified owner or incomplete profile roles would defeat role authorization or separation of duties.

Context: T2 uses `frappe.session.user`, `frappe.get_roles` and persisted ownership, not request-supplied approval data. The local snapshot contains call sites, not the implementation of session or role lookup. `test_identity_roles_and_creator_boundary` checks real sessions, role profiles, director-only authority, attempted ownership spoofing and self-approval.

```python
# larkspur\setup\firm.py:32-36
PERSONAS = [
	# email, first name, last name, roles
	("mara.quill@larkspur.example", "Mara", "Quill", ["Sales User"]),
	("theo.brandt@larkspur.example", "Theo", "Brandt", ["Sales User", "Sales Manager"]),
	("ines.okafor@larkspur.example", "Ines", "Okafor", ["Sales User", "Sales Manager", DIRECTOR_ROLE]),
```

Options:
- A. Accept (recommended). Consequence: T2 is carried by `larkspur\setup\test_discount_approval.py::test_identity_roles_and_creator_boundary`; map every unrelated role to the abstract other-role value.
- B. Do not accept. Consequence: obtain and verify authoritative identity/ownership/role APIs before binding the glue.

Answer: A. Accept.
Approved by: sandbox-operator (simulated Larkspur approver)

## D15: Do you accept that document permission checks and authenticated framework dispatch deny unauthorized approval and submission calls?

Requirement: R10
Why it matters: A valid policy role does not itself grant access to another person's order; a hidden button is not access control.

Context: T3 depends on real permission enforcement at server entry points. The existing controller explicitly checks write permission in a whitelisted action. `test_permission_boundary` tests guest, no-access and permitted users through real dispatch; it must not replace permission APIs with mocks.

```python
# .ontofactory\upstream\erpnext\selling\doctype\sales_order\sales_order.py:947-956
	@frappe.whitelist()
	def create_stock_reservation_entries(
		self,
		items_details: list[dict] | None = None,
		from_voucher_type: Literal["Pick List", "Purchase Receipt"] = None,
		notify=True,
	) -> None:
		"""Whitelisted entry point: authorise the caller, then reserve."""
		self.check_permission("write")
		self._create_stock_reservation_entries(items_details, from_voucher_type, notify)
```

Options:
- A. Accept (recommended). Consequence: T3 is carried by `larkspur\setup\test_discount_approval.py::test_permission_boundary`; keep framework permission checks distinct from business eligibility.
- B. Do not accept. Consequence: inspect real dispatcher and permission implementations and revise the guarded entry point before building.

Answer: A. Accept.
Approved by: sandbox-operator (simulated Larkspur approver)

## D16: Do you accept that Sales Order document hooks run before the guarded transition and a validation error prevents that transition atomically?

Requirement: R10
Why it matters: A hook that does not run, runs after submission, or fails to block persistence leaves unapproved orders submitted.

Context: T4 covers hook wiring, real docstatus transitions, kernel invocation and validation-error propagation on supported Desk/API/document paths. Event names appear in the framework source, but full Document internals are absent from this snapshot. `test_transition_and_error_boundary` exercises the installed framework and checks the database after refusal.

```python
# .ontofactory\upstream\frappe-core\doctype\server_script\server_script_utils.py:14-23
	"before_submit": "Before Submit",
	"on_submit": "After Submit",
	"before_cancel": "Before Cancel",
	"on_cancel": "After Cancel",
	"before_discard": "Before Discard",
	"on_discard": "After Discard",
	"on_trash": "Before Delete",
	"after_delete": "After Delete",
	"before_update_after_submit": "Before Save (Submitted Document)",
	"on_update_after_submit": "After Save (Submitted Document)",
```

Options:
- A. Accept (recommended). Consequence: T4 is carried by `larkspur\setup\test_discount_approval.py::test_transition_and_error_boundary`; preserve the existing before_insert hook and scope new hooks to Sales Order.
- B. Do not accept. Consequence: verify controller/Document ordering and choose a different pre-transition integration point before implementing.

Answer: A. Accept. The check runs before submit, and before an update after submit for Update Items (D1).
Approved by: sandbox-operator (simulated Larkspur approver)

## D17: Do you accept that protected database approval records and transactional revision checks return untampered evidence for the exact order being submitted?

Requirement: R10
Why it matters: Forged fields, replayed approval rows and concurrent edits could otherwise count as approval of an unseen revision.

Context: T5 covers trusted reads/writes, server-controlled history, no-copy behavior, rollback and concurrency. The schema is new, not an existing approval facility. `test_approval_evidence_boundary` uses actual saved documents and competing transactions according to D1, D2, D10 and D11.

No existing code.

Options:
- A. Accept (recommended). Consequence: T5 is carried by `larkspur\setup\test_discount_approval.py::test_approval_evidence_boundary`; use real storage and lock/revision facilities, not client trust or an in-memory flag.
- B. Do not accept. Consequence: specify an independently persisted authorization record and locking strategy before revising the plan.

Answer: A. Accept, simplified by D2: no draft approval is stored, so there is nothing to replay. The approval fields live on the Sales Order, are written only by the server in the submit transaction, are read-only, and are not copied on amend or duplicate. No separate approval history DocType.
Approved by: sandbox-operator (simulated Larkspur approver)

## D18: Do you accept that server time and site timezone provide authentic approval timestamps and effective-date classifications?

Requirement: R12
Why it matters: A client timestamp could fabricate approval timing, and a wrong timezone could enable or disable enforcement on the wrong day.

Context: T6 covers the clock boundary only; D7 chooses the business activation rule. Framework user code obtains time server-side. `test_time_and_activation_boundary` compares persisted time with server bounds, rejects client timestamp replacement and exercises approved cutoff semantics.

```python
# .ontofactory\upstream\frappe-core\doctype\user\user.py:525-525
		self.db_set("last_reset_password_key_generated_on", now_datetime())
```

Options:
- A. Accept (recommended). Consequence: T6 is carried by `larkspur\setup\test_discount_approval.py::test_time_and_activation_boundary`; pass a plain activation classification to the revised kernel rather than reading a clock there.
- B. Do not accept. Consequence: select a trusted time source and representation before implementing timestamp or activation glue.

Answer: A. Accept. Approval time is server time. Activation is on deployment (D7), so no date classification is needed.
Approved by: sandbox-operator (simulated Larkspur approver)

## D19: Do you accept that custom-field installation and patch migration create the intended read-only approval schema without replacing existing Sales Order customization?

Requirement: R11
Why it matters: Missing metadata prevents recording/displaying evidence; replacing existing hooks or installers breaks unrelated order-source behavior.

Context: T7 follows the existing custom-field setup pattern and the existing post-model-sync patch convention. `test_schema_installation_boundary` checks clean install, upgrade, repeated migration, no-copy/read-only metadata and preservation of order-source behavior.

```python
# larkspur\setup\sales_order.py:1-7
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def setup_order_source():
	create_custom_fields(
		{
			"Sales Order": [
```

Options:
- A. Accept (recommended). Consequence: T7 is carried by `larkspur\setup\test_discount_approval.py::test_schema_installation_boundary`; add idempotent setup and a new patch without altering the existing patch.
- B. Do not accept. Consequence: agree an alternative metadata deployment mechanism and verify it on install and upgrade.

Answer: A. Accept.
Approved by: sandbox-operator (simulated Larkspur approver)

## D20: Do you accept that normal Sales Order reads expose persisted approval identity and time to the approved Finance audience without allowing them to forge it?

Requirement: R11
Why it matters: Persisting data alone does not meet Finance visibility; field permissions may hide it or incorrectly permit edits.

Context: T8 depends on D8 and D9. The current permissions permit Accounts User read/report. `test_finance_visibility_boundary` reloads the actual record as the approved audience, checks values and forbidden writes, and verifies unrelated users still lack access.

```python
# .ontofactory\upstream\erpnext\selling\doctype\sales_order\sales_order.json:1834-1840
  {
   "email": 1,
   "print": 1,
   "read": 1,
   "report": 1,
   "role": "Accounts User"
  },
```

Options:
- A. Accept (recommended). Consequence: T8 is carried by `larkspur\setup\test_discount_approval.py::test_finance_visibility_boundary`; add a real UI smoke check as well.
- B. Do not accept. Consequence: specify and test a different Finance read surface before declaring the requirement covered.

Answer: A. Accept, with the Accounts User audience in D8.
Approved by: sandbox-operator (simulated Larkspur approver)

## D21: Do you accept that lifecycle hooks and stored revision data expose edits, cancellations, amendments and approval-history changes to the pure decision function before persistence?

Requirement: R10
Why it matters: Even correct lifecycle rules are ineffective if the adapter misses a change or an amendment copies approval evidence.

Context: T9 is separate from the submit gate: it covers state extraction and lifecycle wiring after D1, D10 and D11 are answered. Existing local wiring contains no such guards. `test_lifecycle_boundary` saves relevant/irrelevant edits, updates submitted documents through supported APIs, cancels and amends orders, and attempts history deletion.

```python
# larkspur\hooks.py:170-174
doc_events = {
	"Sales Order": {
		"before_insert": "larkspur.setup.sales_order.set_order_source_on_insert",
	}
}
```

Options:
- A. Accept (recommended). Consequence: T9 is carried by `larkspur\setup\test_discount_approval.py::test_lifecycle_boundary`; use the revised kernel's decisions, never independent lifecycle policy in hook code.
- B. Do not accept. Consequence: inspect supported mutation routes and select a complete lifecycle interception mechanism before implementation.

Answer: A. Accept, with the lifecycle rules in D1 and D10.
Approved by: sandbox-operator (simulated Larkspur approver)

## D22: How should exceptional numeric inputs not settled by D6 be handled?

Requirement: R8
Why it matters: D6 settles a missing price, a zero order reference total, free lines and surcharges, but not negative quantities/rates, a zero reference rate on only one line, non-finite numbers or reductions beyond 100%.

Context: Row metadata disallows negative quantities but does not establish server rejection of every exceptional numeric input. D6's examples must not be extended silently. T1's measurement test must cover whichever classification is approved; the current -1 kernel input represents only the already agreed missing-price/zero-total case.

```python
# .ontofactory\upstream\erpnext\selling\doctype\sales_order_item\sales_order_item.json:213-224
  {
   "columns": 1,
   "fieldname": "qty",
   "fieldtype": "Float",
   "in_list_view": 1,
   "label": "Quantity",
   "non_negative": 1,
   "oldfieldname": "qty",
   "oldfieldtype": "Currency",
   "print_width": "100px",
   "reqd": 1,
   "width": "100px"
```

Options:
- A. Refuse non-finite values, negative quantities/rates, non-positive reference rates and reductions above 100%; allow zero-quantity rows only if all their numeric values are otherwise valid and the order has a positive reference total (recommended). Consequence: expand the kernel's invalid-measurement classification and give explicit Finance remediation; these unusual orders cannot submit.
- B. Refuse non-finite values but support signed and zero-reference lines with a Finance-supplied formula. Consequence: a person must supply the formula and allowed cases before the finite model and measurement tests can be completed.

Answer: A. Refuse the submit (and an Update Items change) when a value is not finite, a quantity or rate is negative, a reference rate is zero or negative, or the total reduction is above 100%, with a message to ask Finance. A zero-quantity row is allowed only when its other values are valid and the order's reference total is positive.
Approved by: sandbox-operator (simulated Larkspur approver)

## D23: What evidence should remain when Update Items lowers the order into a lower approval tier?

Requirement: R11
Why it matters: D1 allows updates that do not need a higher tier, but D9's blank approver/time at 10.00% or less may conflict with preserving the original submit approval; rewriting the stored tier could also reduce later update authority.

Context: D2 records approval only at submit and D10 retains original evidence on cancellation. No answer defines evidence after a director-approved order falls to the manager tier, or an approved order falls to no-approval. The pure contract allows these transitions but deliberately leaves their evidence directive unconstrained until this card is answered. T5, T8 and T9 must check the chosen behavior.

No existing code.

Options:
- A. Preserve the original approver, time and approved tier on every allowed submitted update, including reductions to 10.00% or less; D9 applies only at submission (recommended). Consequence: keep authentic historical evidence and original tier authority, and clearly label it as approval at submission.
- B. Clear identity/time and change the stored tier to none when the order reaches 10.00% or less, but otherwise retain the original evidence/tier. Consequence: Finance loses the original approval on low-tier orders and a later increase requires cancellation/amendment under D1.
- C. Retain identity/time as historical evidence but lower the stored authority to the current tier after each update. Consequence: keep provenance but disallow later increases above that lowered tier; specify low-tier presentation separately before implementation.

Answer: A. Keep the original approver, approval time and approved tier on every allowed Update Items change, including a change that lowers the discount to 10.00% or less. Approval not required (D9) is decided only at submission.
Approved by: sandbox-operator (simulated Larkspur approver)

## D24: Which reference prices apply when rechecking a submitted order through Update Items?

Requirement: R8
Why it matters: D4 chooses current prices at submission, while D1 adds later update checks without specifying whether reference prices are frozen or resolved again.

Context: Update Items recalculates totals and saves the parent, but that does not establish an authoritative policy reference price. A price-list change after submission could make an otherwise unchanged-rate update require a higher tier. T1 and T9 must exercise an actual intervening price change.

```python
# .ontofactory\upstream\erpnext\controllers\accounts_controller.py:5156-5159
	parent.flags.ignore_validate_update_after_submit = True
	parent.set_qty_as_per_stock_uom()
	parent.calculate_taxes_and_totals()
	parent.set_total_in_words()
```

Options:
- A. Resolve current server price-list rates again for all proposed rows on each Update Items operation (recommended). Consequence: no new snapshot schema, but price-list changes may require cancellation/amendment even when the editor changes only quantity.
- B. Reuse trusted submission-time reference rates for unchanged items/UOMs, resolving current rates only for newly added items/UOMs. Consequence: add server-controlled no-copy reference snapshots and revise the schema, trust tests and finite input classifications before implementation.
- C. Revalue both the previous and proposed order at current prices and compare their required tiers. Consequence: this changes D1's comparison against the approval on record and needs explicit reconciliation before implementation.

Answer: A. Resolve the current server price-list rates again for all rows on each Update Items change. No stored price snapshot.
Approved by: sandbox-operator (simulated Larkspur approver)

## D25: Which date and customer-price context defines the current price list for a backdated order?

Requirement: R8
Why it matters: D4's current server price list excludes client reference rates, but the normal resolver selects prices using a transaction date and customer; two valid price-list entries can produce different approval tiers.

Context: ERPNext's read-side resolver constructs an ItemPriceCtx using transaction_date and customer. Choosing a server lookup alone does not settle whether a backdated order uses a currently valid entry or an entry valid on its order date, or whether negotiated customer-specific entries count as Finance's reference.

```python
# .ontofactory\upstream\erpnext\stock\get_item_details.py:1599-1609
	pctx = ItemPriceCtx(
		{
			"item_code": item_code,
			"price_list": ctx.get("price_list"),
			"customer": ctx.get("customer"),
			"supplier": ctx.get("supplier"),
			"uom": ctx.get("uom"),
			"transaction_date": ctx.get("transaction_date"),
			"batch_no": ctx.get("batch_no"),
		}
	)
```

Options:
- A. Use entries valid on the server's site-local evaluation date, with normal ERPNext customer/UOM/quantity precedence in the selected selling price list (recommended). Consequence: a backdated document cannot select an expired reference price; T1 must check date and customer precedence and T6 must check date sourcing.
- B. Use normal ERPNext order transaction_date and customer/UOM/quantity precedence against current database entries. Consequence: consistent with ordinary order pricing, but changing an allowed order date can change the reference tier.
- C. Use site-local evaluation date and general price-list entries only, ignoring negotiated customer entries. Consequence: require approval against the general list even for negotiated customer pricing and explicitly test that exclusion.

Answer: A. Use price-list entries valid on the server's site-local date at evaluation, with ERPNext's normal customer, UOM and quantity precedence within the order's selling price list. A negotiated customer price in the price list is the reference for that customer, which matches the policy's remedy that Finance changes the price list.
Approved by: sandbox-operator (simulated Larkspur approver)

## D26: Should a planning revision expand the invalid-measurement classification to incorporate D22 before implementation?

Requirement: R8
Finding: contract cannot be met
Source: implement agent
Why it matters: Build-plan task 1 requires approved D22-D25 answers and a planning revision incorporating them before implementation. The answers exist, but the plan and contracts still reserve -1 exclusively for missing prices or a zero order reference total and explicitly prohibit guessing an expanded classification. Implementing D22 now would require either violating that classification or making an independent business decision in the adapter.

Context: D22 requires refusing a submit or Update Items change with any non-positive reference rate, even when the order reference total is positive. For example, two quantity-one rows with reference/final rates of 100/100 and 0/0 have an existing price on both rows, a positive reference total of 100 and an aggregate reduction of 0 basis points. C1 allows submission at 0 basis points, but D22 requires refusal for the zero-reference row. The plan does not permit classifying this case as -1, and no other invalid-measurement input exists. D23-D25 are also answered but remain described as open in the protected planning artifacts. A person must arrange the planning revision; the implement agent cannot edit the plan or contracts.

```python
# specs/LFS-1/contracts.py:195-200
spec.trusted(
	"T1",
	guards="ERPNext server price lookup, Sales Order item and discount fields, tax/UOM/currency and basis-point conversion",
	assumes="the adapter supplies the authoritative per-line non-offsetting combined reduction rounded half-up once to basis points and faithfully classifies missing prices or a zero reference total",
	test="larkspur\\setup\\test_discount_approval.py::test_discount_measurement_boundary",
)
```

Options:
- A. Arrange a planning revision that expands -1 to include all D22-invalid numeric cases, updates T1 and its tests accordingly, pins C17 to preserve under D23, and incorporates D24-D25's approved pricing context (recommended). Consequence: the existing refusal directive can cover invalid measurements without adding adapter business decisions, and implementation can proceed against a complete plan.
- B. Arrange a planning revision that adds a separate invalid-numeric input classification and explicit denial contract, while also incorporating D23-D25. Consequence: the finite domain and exhaustive verification size change, but exceptional numeric failures can have a distinct directive.

Answer: A. Revise the plan: the cannot-measure classification (-1) covers every D22 invalid numeric case, T1 and its tests follow it, C17 keeps the original evidence under D23, and D24 and D25 pricing context go into the plan. No other business rule changes.
Approved by: sandbox-operator (simulated Larkspur approver)
