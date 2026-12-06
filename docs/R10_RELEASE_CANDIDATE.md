# R10 — release candidate v1.14.0-rc.1

Agent version 1.14.0-rc.1; Dashboard version 0.4.0-rc.1. This source integrates the R1–R9.2 changes; release tag/publication is separate. Production baseline log: R9.2 33 staged tests passed, five services/timers active, targeted Gemini N05/R01/R02/R03/R04 5/5. Initial Groq run had 32 HTTP 429 out of 38; Gemini passed 33/38 and all residual cases passed in later targeted runs. No single full-suite R9.2 score or live provider fallback acceptance. Dashboard/Telegram UI and full knowledge installation still need manual verification.

## New Ubuntu 24.04 VPS only

1. Install git, clone repository and check out the exact verified release commit/tag. Do not execute legacy full installers on existing servers.
2. Choose one command: `sudo bash scripts/install_production.sh --core-only` (agent + dashboard, local memory, no OCR/semantic service) OR `sudo bash scripts/install_production.sh /path/to/verified/multilingual-e5-small` (adds OCR and semantic model/units). Full installation checks the three original model files against the committed SHA256SUMS; no model download is implied. Do not run both sequentially. The installer refuses existing source, state and config directories, including partial installs. If installation fails, inspect the failure and recover deliberately rather than deleting state or rerunning blindly.
3. Edit `/etc/tosbot-ai/tosbot.env` with your BotFather token, owner ID, model provider keys and company profile. Use a different Telegram token if the old bot remains online. Configure dashboard admin via `sudo -u tosbot-dashboard /opt/tosbot-dashboard/venv/bin/python /opt/tosbot-dashboard/scripts/set_password.py`; set company settings in dashboard. Never put live secrets, model weights, company assets or databases in Git.
4. Run `sudo bash /opt/tosbot-dashboard/scripts/connect_telegram.sh` to provision a matching local bridge token and start/restart both services. The optional --configure-only mode configures both env files and restarts only dashboard (use before starting Telegram; it does not reload an already-running bot). Start sync after bot database is ready: `sudo systemctl start tosbot-dashboard-sync.service`.
5. Access dashboard through your own HTTPS reverse proxy/tunnel. Configure DNS/TLS yourself. Local health: `curl -fsS http://127.0.0.1:8765/healthz`.
6. Full mode only: configure private WebDAV and run `sudo bash scripts/enable_knowledge.sh`; verify knowledge index and actual semantic search. Root/trusted group setup is opt-in on each new machine; see existing admin/technician docs. Existing VPS policies are not altered by this release candidate.
7. Test owner and trusted group if enabled, live finance preview/Cancel, report PDF, reminder list, archive/restore with a test document, invoice payment draft/Cancel, and actual provider availability. Use distinct synthetic records; avoid modifying real payments during acceptance.
8. Take private backups of state and config. Do not upload them to GitHub. Do not perform migration by running the fresh installer over live source.

## Acceptance boundary

CI includes Python 3.12/3.14 regression, public-source heuristic and actual core installer on a disposable Ubuntu runner with systemd. Smoke test compares installed source, imports all active modules, creates an empty bot DB as runtime user, syncs snapshot, checks authenticated local bridge, PDF and new tables. Telegram service intentionally not started without credentials. No full model install, live bot/provider, browser or actual knowledge indexing claimed. Requirements are bounded ranges (semantic lock separate), not a fully reproducible transitive lock. Release candidate tag may be published only after reviewing CI and manual acceptance limits. No official stable release claim.

## Changes since v1.13.1

- R1–R2: consistent finance reports, filters and exports, safe one-click finance confirmation.
- R3–R6: tracked receivables, payment history and corrections, offer conversion, daily briefing, production reconciliation and historical receipt selection.
- Document cleanup: reversible archive across dashboard and Telegram snapshots, excluded from active totals, no silent cash deletion.
- R7–R8: daily/weekly reminders, snooze and Telegram invoice payment drafts.
- R9–R9.2: live NLU benchmark, provider cooldown, evidence gate for missing reminder intent/time.
- R10: fresh-only guard, core/full mode, runtime version and cache-busting, generic fresh company defaults and fresh core acceptance job.

Known limits: no arbitrary reminder schedules or split invoice payments, no full Groq benchmark under rate limit, no permanent deletion from original Telegram history. The action-evidence gate does not verify every conversion of expressed times. Source is canonical integration, not a byte-for-byte clone of the customized production VPS.

Publication: the CI job `publish-r10-rc1` is restricted to the explicitly named R10 merge on main, and requires all regression and fresh-core jobs to succeed. It creates a prerelease, not a stable/latest release; never moves an existing tag. Runtime libraries are installed with a scoped 022 umask so service users can import them; surrounding private state/config permissions are retained.

Fresh-core CI keeps a synthetic Agent SQLite WAL connection open during snapshot sync to emulate the active agent. Synchronizing after the last WAL connection is closed has not been validated in the service's read-only sandbox. A failed sync retains the existing snapshot. The test prints synthetic VM systemd diagnostics on failure; it does not change production sync privileges.
