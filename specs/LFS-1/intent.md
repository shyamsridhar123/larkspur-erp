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
- R2 -> C1, T3, T4; low-tier recording waits on D9
- R3 -> C2, C3, T2, T4, T5; workflow waits on D2
- R4 -> C4, C5, T2, T4, T5; workflow waits on D2
- R5 -> C6, T1, T4; draft enforcement waits on D12
- R6 -> C3, T2
- R7 -> C7, C8, T2, T5
- R8 -> T1; calculation details wait on D4, D5, D6
- R9 -> T1; rounding waits on D3
- R10 -> T3, T4, T5; lifecycle waits on D1, D2, D7, D10, D11
- R11 -> T5, T7, T8; audience and low-tier records wait on D8, D9
- R12 -> T5, T6, T7, T8; low-tier records wait on D9
- R13 -> T6; activation and legacy scope wait on D7

## Not promised
- Source of the requirements: the issue and `docs\policy\discounts.md`, including the policy's explicit tier endpoints, higher-role substitution and separation of duties. Those settled rules do not need new business choices.
- The contracts specify the settled tier and candidate-eligibility kernel, not a complete approval state machine. `eligible` means this candidate may approve this discount, not that an approval exists or that submission is authorized. Every card remains open; implementation must wait. A person must arrange a new planning revision after decisions so the contracts and plan incorporate all answers before implementation. Implement/fix stages may not edit `specs\`.
- The proof covers integer discounts from 0 to 10,000 basis points inclusive, role subsets of Sales Manager, Sales Director and one abstract other-role value, and a creator-identity equality boolean. One basis point is 0.01 percentage point. "Other Role" is a model stand-in, not a proposed Frappe Role. No policy exemption for privileged users is specified.
- The kernel does not calculate the discount from document amounts, authenticate users, read stored approvals, determine policy activation or obtain timestamps. Those are trusted boundaries, not proved by the finite model. No raw monetary domain or currency cap is silently assumed.
- Rounding ties, price-list provenance, tax/currency treatment, unusual amounts, legacy orders, draft limits, approval UX, approval expiry and post-approval lifecycle behavior remain unsettled in D1-D12. Neither recommended options nor proposed schema names are approved decisions.
- Notifications, email delivery, a new Finance dashboard, and changes to other transaction types are not requested or promised. Finance visibility still requires the explicit access/surface decision in D8.
- Direct database writes, custom code deliberately bypassing normal document events, and framework behavior beyond T1-T9 are outside the guarantee. Standard Desk, REST and document submit paths are within T3-T5 and must be tested.
