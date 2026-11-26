# Intent: LFS-1

## Requirements
- R1: This is for Sales Orders.
- R2: At 10.00% or less, no approval is needed; any sales user may submit.
- R3: More than 10.00%, up to 20.00%, needs a Sales Manager.
- R4: More than 20.00%, up to 35.00%, needs the Sales Director.
- R5: Nothing above 35.00% is allowed.
- R6: The Sales Director may approve any order a Sales Manager may approve.
- R7: The person who approves must not be the person who created the order.
- R8: The discount is the total reduction from the price-list value: line discounts plus the order-level discount, as a percentage of the price-list value.
- R9: The discount is measured to two decimal places.
- R10: Required approval must happen before the order is submitted.
- R11: Finance needs to see who approved each discounted order.
- R12: Finance needs to see when each discounted order was approved.
- R13: The policy is effective 2026-12-01.

## Intent map
- R1 -> T3, T4, T7
- R2 -> C1, T3, T4, T5
- R3 -> C2, C3, T2, T4, T5
- R4 -> C4, C5, T2, T4, T5
- R5 -> C6, C10, T1, T4
- R6 -> C3, T2
- R7 -> C7, C8, T2, T5
- R8 -> C9, T1, T6, T9
- R9 -> T1
- R10 -> C11, C12, C13, C14, C15, C16, C17, C18, C19, C20, T3, T4, T5, T9
- R11 -> C1, C11, C15, C16, C17, C18, C19, C20, T5, T7, T8, T9
- R12 -> T5, T6, T7, T8, T9
- R13 -> T4, T6, T7, T9

## Not promised
- Requirements quote the issue and `docs\policy\discounts.md`. Binding answers D1-D26 refine them; they are not new requester requirements. D26 authorizes this planning revision to incorporate D22-D25 with no other business-rule changes. In particular D7 expressly replaces R13's written date with enforcement from deployment for every subsequent submission, including old drafts. Already submitted orders are not backfilled.
- D2 makes Submit itself the approval: only the eligible non-creator submits an approval-required order, and that transaction records their identity and server time. There is no separate approval action, draft approval, reusable approval token, or approval-history DocType. D9 requires "Approval not required" and blank approver/time at 10.00% or less on submission.
- The pure target covers integer measurements from 0 to 10,000 basis points plus -1 for the cannot-measure classification approved in D6, D22 and D26: missing prices, zero order reference total, non-finite numeric values, negative quantities or rates, non-positive reference rates, or total reduction above 100%. A zero-quantity row is policy-eligible only if its other values are valid and the order reference total is positive; existing framework restrictions still apply. One basis point is 0.01 percentage point. The target also covers role subsets of Sales Manager, Sales Director and the abstract "Other Role", creator equality, and eight operation/state classifications documented in the build plan. Product: 1,280,256 inputs. "Other Role" is not a new Frappe Role; no role bypasses the maximum or creator rule.
- Raw monetary values, floating-point inputs, arbitrary role names, malformed operation strings and measurements outside these domains are not proved. T1 carries authoritative price resolution, tax/currency/UOM normalization, numeric validation into -1, the approved per-line non-offsetting reduction formula and final half-up conversion, not the threshold proof. D24 requires fresh current reference prices for all rows on every submitted update; D25 uses entries valid on the server's site-local evaluation date with normal customer/UOM/quantity precedence in the order's selling price list, including negotiated customer entries. No stored price snapshot or backdated reference-date selection is promised. T6 checks the server date source; unexpected lookup/conversion failures must surface explicitly, not become -1 or zero through a broad catch.
- D1 permits submitted updates only within the approval tier on record; increasing beyond it requires cancellation and amendment even when the editor is a director. D10 retains evidence on cancellation, clears it on amendment/duplication, and prevents deletion of approval-bearing cancelled orders. D11 preserves historical authority after role removal. D23 preserves original approver, time and tier on every allowed submitted update, including reductions to 10.00% or less; D9's no-approval presentation applies only at submission. All existing cards remain unchanged and approved; no implementation gate remains on D22-D26. Future unresolved policy changes still require a person's decision and planning revision; implement/fix cannot edit `specs\`.
- D8 gives existing Accounts User readers read-only identity/time on Sales Order, not a new report or broader access. Notifications, email delivery, a new dashboard, and changes to other transaction types are not promised.
- Authentication, permissions, storage/transactions, schema, hooks, clock and real Desk/API visibility are empirical obligations T1-T9, not conclusions of the pure proof. Direct database writes or custom code deliberately bypassing document events are outside the guarantee; supported Desk, REST, document and Update Items paths are not excluded.
