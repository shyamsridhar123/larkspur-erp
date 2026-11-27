# Intent: INC-9

## Requirements
- R1: The new order created with Duplicate starts with no order source, so the rep has to choose how this order came in before saving.

## Not promised
- Amend must keep the original source: an amendment is the same order, not a new order intake.
- Existing orders keep their stored sources, including historical blanks. No backfill.
- No changes to the available channels, existing Desk validation, API/import defaults, prices, approvals, permissions, or downstream documents; this fixes copying field metadata only.

