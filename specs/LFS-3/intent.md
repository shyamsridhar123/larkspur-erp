# Intent: LFS-3

## Requirements
- R1: Add a field on the Sales Order for how the order came in: Phone, Email, Field visit, Walk-in.
- R2: A person entering or editing a Sales Order in the desk must choose Phone, Email, Field visit or Walk-in before saving.
- R3: Show it in the Sales Order list so we can filter by it, including "Not recorded".
- R4: Orders created through the API or an import may leave it out. The server stores them as "Not recorded", an explicit unknown, not a guessed channel.
- R5: Existing orders are not backfilled.
- R6: Existing API clients and integrations that create orders must keep working unchanged.

## Not promised
- No changes to prices, money calculations, approvals, permissions, or downstream documents; this records order provenance only.
- No historical rewrite, including converting old blanks into "Not recorded" during migration or an unrelated API update. A person saving an editable historical order in Desk must choose a channel. Submitted orders retain their existing edit restrictions.
- No source inference or preselected channel in Desk; phone numbers, email addresses, and marketing attribution do not establish how an order came in.
- No server-wide mandatory channel, role-based exemption, or API payload change. "Not recorded" is an unknown value for non-Desk creation, not a fifth channel a rep can use to avoid choosing.
