# R4 first wave: daily operational briefing

Ask "agenda hari ini" or "ringkasan bisnis hari ini" in private owner chat
or an addressed trusted group. Backend includes active jobs, scheduled visits
today, overdue visit schedules (not SLA), unscheduled tickets, today's and
month-to-date cash totals, verified receivables, due dates, unknown invoices,
snapshot warnings and pending reminders scoped to the current chat.

Private owner only: "aktifkan ringkasan harian jam 07:00", "status ringkasan
harian", "nonaktifkan ringkasan harian". Disabled by default. The bot checks
during its existing polling loop, uses persisted schedule state, retries data
fetch failures every five minutes within a two-hour window, and makes at most
one send attempt per local day (ambiguous delivery is not retried). No separate
timer or new dependency. Downtime and long synchronous requests can delay or
miss a delivery; manually ask for a briefing. Do not claim exact delivery time.
The report uses today and month-to-date including records dated later in the
current month as the existing finance report does; month label is current
calendar month. Recurring task reminders and automated customer messages are
not part of this wave. No root/group permission changes.
