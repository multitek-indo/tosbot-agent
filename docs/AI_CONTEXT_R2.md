# Functional R2 — finance intent and context

An AI finance_add plan now creates a local 15-minute proposal rather than a
financial transaction. The exact preview displays date, category, amount and
note. Confirm with the Telegram inline **Simpan** button or cancel with **Batal**.
Type `transaksi tertunda` to redisplay the buttons. Internal proposal identity
is carried by callback_data, not shown in the preview. Legacy code-based
commands remain supported for compatibility, but are not advertised. Confirmation writes the finance
row, proposal receipt and existing audit row in one SQLite transaction;
retrying the same code returns the original transaction ID. A trusted group
shares its own proposals; other chats cannot confirm them. No changes to root
console, trusted group permissions or dashboard configuration. Existing direct
backend helper _finance_add is retained for compatibility; AI no longer calls it.

Relative finance periods are resolved to absolute dates before the report is
executed, so a PDF conversion across midnight/month-end keeps the same filters.
The data can still change if a transaction is added/corrected in the meantime.
Finance and reminder actions are not passed through invoice-specific postprocessing.
A clear instruction not to create a document leaves the active draft untouched.
The proposal table is additive and is created on first use.

Remaining: cross-channel duplicate detection, complete natural-language context
management, multi-item creation improvements, production browser/provider
acceptance. No claim of general AI accuracy from these synthetic tests.
