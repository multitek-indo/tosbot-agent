# TosBot v1.14.0-rc.1 — R1–R10

Agent 1.14.0-rc.1 · Dashboard 0.4.0-rc.1.

This is an official **prerelease**, not a stable production certification.

## Changes
- Consistent financial reports and PDF/Excel export; one-click confirmation and audit history.
- Invoice receivables, payments, offer conversion, historical receipt search and reversible document cleanup.
- Daily briefing, recurring reminders, snooze, Telegram invoice-payment selection and confirmation.
- Groq-first fallback with rate-limit cooldown, NLU benchmark and action-evidence validation.
- Unified fresh VPS installer with core-only or full knowledge options; runtime version and cache update.

## Installation
Download the source archive for this tag, or clone the repository at this exact tag. On a new Ubuntu 24.04 systemd VPS, run `sudo bash scripts/install_production.sh --core-only` or supply a verified private semantic model directory instead. See [R10 installation guide](https://github.com/multitek-indo/tosbot-agent/blob/v1.14.0-rc.1/docs/R10_RELEASE_CANDIDATE.md).

Never run the fresh installer over an existing installation. Configure Telegram credentials, dashboard password and bridge separately. Private model weights, WebDAV credentials, company assets and existing data are not bundled.

## Acceptance and limitations
Publication is gated by Python 3.12/3.14 regression and fresh core installation CI. R1–R9.2 selective production deployment previously passed; the five-case R9.2 live Gemini retest passed 5/5, not a full-suite score. Live Telegram polling, browser interaction, full ONNX/WebDAV installation, actual knowledge retrieval and full-provider benchmark remain unverified for this candidate. No automatic migration of existing customized servers. See documentation for known limits.
