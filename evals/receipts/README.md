# Support console receipts

Orders created since July have a unit_paid_cents field on each line. Zero is a valid price. Older records have only sku and quantity. The catalog maps SKU strings to their current unit price in cents. A paid item can later be removed from the catalog.

The receipts refresh proposal includes moving CSV to JSON Lines, replacing integer cents with a Money type, and adding a PDF receipt. The support team has not scheduled this work.
