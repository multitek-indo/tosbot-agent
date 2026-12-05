# R3 — invoice and payment workflow

New Dashboard invoices start tracked with zero received and an optional due date.
Existing web and Telegram invoice records are **unverified** until the user enters
the actual opening amount received. Opening balances are not cash movements.
Unknown and changed/missing source documents are disclosed in reports.

Use Documents > Verifikasi saldo / Catat pembayaran / Histori. For a new
receipt, a dashboard income row and invoice payment are committed atomically.
If the payment was already recorded, select that existing income (dashboard or
Telegram) instead. Full existing receipts can be allocated to one invoice only.
Do not allocate a receipt already included in opening_paid. The UI currently
offers the latest 100 income records; older receipts and split allocations
need a subsequent workflow. A repeated payment request is idempotent; payment
over the outstanding amount is rejected. Cancel a mistaken payment with reason:
new cash created by that payment is excluded from cash reports but kept in
storage; a linked existing income is unchanged. Direct correction of a linked
dashboard finance record is blocked until its allocation is cancelled.

Dashboard offers may be converted once to an invoice, using original item
names, quantities, unit prices and recovered discount. Telegram snapshot offers
lack original items and are not eligible. A fresh PO and optional due date are
provided explicitly. No invented due dates, payment history, or bank balances.

Telegram owner and opted-in trusted groups can ask natural-language questions
about receivables. AI chooses query/status; backend calculates. Recording
payments is currently dashboard-only. This is an invoice receivables workflow,
not complete accounting, automatic reconciliation, or full service lifecycle.
No change to root/trusted group permissions. Synthetic CI is not live AI/browser
acceptance. New tables are additive; before any downgrade, note that old
reporting code would not exclude finance_voids.
