# Production Master — active runtime source

Source intake 2026-12-05: 64 manifest entries verified by SHA-256.
Included: private Brain RC5d-r1, Intelligence RC5c-local-r1, guarded local
retrieval, RC2 incremental WebDAV, RC3 OCR, RC4 vector indexing, RC5b query,
and previously merged finance/dashboard. The actual OCR service invokes
knowledge_ocr, not the earlier knowledge_sync entrypoint; knowledge_sync
remains an imported dependency. Social services and semantic pilots are
excluded (inactive/experimental). No production data, config values, secrets,
model weights, logos, or source intake archives belong in the public repo.

Retain public core security and document memory rather than replacing it with
older VPS copies. The master is functional integration, not a byte-for-byte
clone. Source merged to main at 1268dd35d5551cb580c68e27a80c602942c0a171. CI run 47549101834 passed on Python 3.12 and 3.14. Fresh VM acceptance is still required before declaring installer parity.

Fresh Ubuntu VPS only:
1. Provision a trusted local copy of multilingual-e5-small with the three
   exact files listed in semantic/model-manifest/SHA256SUMS. Model origin and
   revision were not captured; obtain from your trusted original installation
   or verify upstream provenance and every checksum before use. No model is
   downloaded automatically. Keep weights out of Git.
2. Run sudo bash scripts/install_production.sh /path/to/multilingual-e5-small.
   This installs the standard agent, dashboard, OCR and isolated semantic
   venv. Need sufficient RAM and disk: semantic code requires 10 GiB free
   disk at indexing time; the timers can run concurrently. Do not run on
   a customized existing installation.
3. Configure the Telegram owner, Groq/Gemini and company details in the
   private /etc/tosbot-ai/tosbot.env. Configure dashboard admin and HTTPS
   following README; run sudo bash /opt/tosbot-dashboard/scripts/connect_telegram.sh.
4. For local knowledge, edit /etc/tosbot-ai/intelligence.json (enabled true,
   source webdav, ai_enabled false, private DAV URL/user). Store the DAV
   password in the configured separate root:tosbot-ai 0640 file, not Git.
   Run sudo bash scripts/enable_knowledge.sh. Check /kbstatus.
   Without WebDAV configured, private memory works but index timers stay off.
5. Verify /brainstatus, /drafts, /kbstatus, owner finance text and PDF,
   dashboard exports, and unauthorized/group access. Restore production data
   separately only if migrating; use distinct bot tokens for concurrent VPS.

The canonical active source is merged. The unified installer remains a candidate until fresh-install acceptance with the verified ONNX model and private configuration is recorded. Older release tags do not include this source.

## R10 candidate

For a clean core-only installation without the private semantic model, use `sudo bash scripts/install_production.sh --core-only`. This does not install or enable semantic/OCR timers. Full mode remains checksum-gated. See [R10 guide](R10_RELEASE_CANDIDATE.md) for current version, test boundaries and post-install steps.
