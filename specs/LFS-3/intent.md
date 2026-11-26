# Intent: LFS-3

## Requirements
- R1: Add a field on the Sales Order for how the order came in: Phone, Email, Field visit, Walk-in.
- R2: Make the reps fill it in.
- R3: Show it in the Sales Order list so we can filter by it.

## Not promised
- No changes to prices, money calculations, approvals, permissions, or downstream documents; this records order provenance only.
- No invented sources or historical backfill. Existing orders remain blank until a user supplies the source; saving an editable order requires a selection. Submitted orders retain their existing edit restrictions.
- No automatic source inference or default selection; phone numbers, email addresses, and marketing attribution do not establish how an order came in.
- No exemption for API-created or imported orders: the same required selection applies regardless of entry point, without adding role-specific rules.
