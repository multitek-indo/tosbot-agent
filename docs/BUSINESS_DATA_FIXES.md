# Business data accuracy — wave 1

Scope: no changes to owner/trusted group permissions or root console.
Natural-language finance in trusted groups now reaches AI NLU and the same
report API as private chat; explicit slash commands retain prior shortcut.
An explicit reference to the previous finance report can generate a PDF
using its saved filter (1-hour window). Plain invoice confirmations remain
independent. Dashboard transaction entry accepts historical dates; local
transactions have correction history and optimistic conflict checking.
A repeated request ID reuses the original transaction, not a new row.
Telegram snapshot rows remain read-only; cross-channel duplicate detection
is not implemented. Customer/job search filters before applying result limit,
document totals use aggregate queries, and job detail includes schedule.
Dashboard jobs can be edited; cancelling a document preview does not show
a false save success. Existing tables preserved; two additive tables are
created by dashboard startup. No production data copied.

Validation: CI covers synthetic examples. Real Groq/Gemini, browser UI,
production snapshot load, and deployment require acceptance on the VPS.
