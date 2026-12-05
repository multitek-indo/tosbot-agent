# R5 reliability, first wave

Active invoice payment links are checked against the source income amount and
timestamp. Missing, changed or voided income and impossible invoice balances
are excluded from verified balances and marked for review. Duplicate invoice
numbers within one source are flagged. Existing payment history is accessible
for review and a mistaken link can be cancelled without changing original
income. No automatic financial repair or duplicate merging occurs.

Run scripts/verify_production.py --backup /path/to/existing-backup as root on
an installed VPS. It uses read-only SQLite and localhost GET requests, compares
independent month/day cash and counts against APIs, checks PDF response, and
restores existing backups into private temporary files for integrity/row count
checks. It prints only pass/warning status and counts, no customer names,
payment amounts, tokens or business data. Concurrent changes may require
rerunning. It is not a full disaster recovery or fresh VPS installation test.
No change to root/group access. Release and exact model provenance remain pending.
