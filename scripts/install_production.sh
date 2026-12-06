#!/usr/bin/env bash
# Fresh VPS only. No replacement of customized production source.
set -Eeuo pipefail
umask 077
cd "$(dirname "${BASH_SOURCE[0]}")/.."
[[ "$EUID" == 0 ]] || { echo 'Run with sudo'; exit 1; }
[[ $# == 1 ]] || { echo 'Usage: sudo bash scripts/install_production.sh --core-only | /path/to/verified/multilingual-e5-small'; exit 1; }
CORE_ONLY=false
if [[ "$1" == --core-only ]]; then
  CORE_ONLY=true
else
  MODEL="$(realpath -e "$1")"
  [[ -d "$MODEL/onnx" ]] || { echo 'Model directory missing'; exit 1; }
fi
# Fresh-only: include state/config, not just source directories. Do not overwrite
# a partially installed or customized deployment.
for p in /opt/tosbot-ai /opt/tosbot-dashboard /opt/tosbot-semantic /etc/tosbot-ai /etc/tosbot-dashboard /var/lib/tosbot-ai /var/lib/tosbot-dashboard /var/lib/tosbot-ai-admin /var/lib/tosbot-terminal /etc/systemd/system/tosbot-ai.service /etc/systemd/system/tosbot-dashboard.service /etc/systemd/system/tosbot-dashboard-sync.timer /etc/systemd/system/tosbot-knowledge-sync.timer /etc/systemd/system/tosbot-semantic-index.timer; do
  [[ ! -e "$p" && ! -L "$p" ]] || { echo "Existing installation: $p; use a reviewed migration instead"; exit 1; }
done
[[ -d /run/systemd/system ]] || { echo 'A running systemd host is required'; exit 1; }
[[ ! -L /home/tosbot ]] || { echo 'Refusing symlink /home/tosbot'; exit 1; }
[[ ! -e /home/tosbot || -d /home/tosbot ]] || { echo '/home/tosbot is not a directory'; exit 1; }
for p in src/tosbot_ai/brain.py src/tosbot_ai/knowledge_ocr.py semantic/rc4/semantic.py semantic/rc5b_query.py semantic/requirements.lock semantic/model-manifest/SHA256SUMS; do
  test -f "$p"
done
MANIFEST="$PWD/semantic/model-manifest/SHA256SUMS"
if ! $CORE_ONLY; then (cd "$MODEL"; sha256sum --strict -c "$MANIFEST"); fi
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends curl util-linux
if ! $CORE_ONLY; then
  apt-get install -y --no-install-recommends poppler-utils tesseract-ocr tesseract-ocr-eng tesseract-ocr-ind tesseract-ocr-chi-sim tesseract-ocr-jpn tesseract-ocr-chi-tra
fi
# The agent's BindPaths requires a real directory even on a blank host.
if [[ ! -d /home/tosbot ]]; then install -d -o root -g root -m 0755 /home/tosbot; fi
if [[ ! -e /home/tosbot/script && ! -L /home/tosbot/script ]]; then install -d -o root -g root -m 0755 /home/tosbot/script; fi
bash install.sh
/opt/tosbot-ai/venv/bin/python -m pip check
if ! $CORE_ONLY; then
install -d -o root -g root -m 0755 /opt/tosbot-semantic /opt/tosbot-semantic/rc4 /opt/tosbot-semantic/models/multilingual-e5-small/onnx
install -m 0644 semantic/rc4/semantic.py /opt/tosbot-semantic/rc4/semantic.py
install -m 0644 semantic/rc5b_query.py /opt/tosbot-semantic/rc5b_query.py
install -m 0644 semantic/requirements.lock /opt/tosbot-semantic/requirements.lock
for p in model.onnx tokenizer.json config.json; do
  install -m 0644 "$MODEL/onnx/$p" "/opt/tosbot-semantic/models/multilingual-e5-small/onnx/$p"
done
install -m 0644 "$MANIFEST" /opt/tosbot-semantic/models/multilingual-e5-small/SHA256SUMS
(cd /opt/tosbot-semantic/models/multilingual-e5-small; sha256sum --strict -c SHA256SUMS)
(
  umask 022
  python3 -m venv /opt/tosbot-semantic/venv
  /opt/tosbot-semantic/venv/bin/python -m pip install -r semantic/requirements.lock
)
/opt/tosbot-semantic/venv/bin/python -m pip check
runuser -u tosbot-ai -- /opt/tosbot-semantic/venv/bin/python -c 'import numpy, onnxruntime, tokenizers'
fi
install -d -o tosbot-ai -g tosbot-ai -m 0700 /var/lib/tosbot-ai/intelligence /var/lib/tosbot-ai/semantic /var/lib/tosbot-ai/intelligence-library
if [[ ! -e /etc/tosbot-ai/intelligence.json ]]; then
  install -o root -g tosbot-ai -m 0640 deployment/intelligence.example.json /etc/tosbot-ai/intelligence.json
fi
install -d -o root -g root -m 0755 /etc/systemd/system/tosbot-ai.service.d
install -m 0644 deployment/systemd/90-production-memory.conf /etc/systemd/system/tosbot-ai.service.d/90-production-memory.conf
if ! $CORE_ONLY; then
  for unit in tosbot-knowledge-sync.service tosbot-knowledge-sync.timer tosbot-semantic-index.service tosbot-semantic-index.timer; do
    install -m 0644 "deployment/systemd/$unit" "/etc/systemd/system/$unit"
  done
fi
systemctl daemon-reload
bash dashboard/install.sh
/opt/tosbot-dashboard/venv/bin/python -m pip check
curl -fsS --retry 12 --retry-connrefused --retry-delay 1 http://127.0.0.1:8765/healthz
echo
echo 'Core installed. Configure /etc/tosbot-ai/tosbot.env, dashboard account, then run /opt/tosbot-dashboard/scripts/connect_telegram.sh.'
if $CORE_ONLY; then
  echo 'Core-only: semantic model and knowledge timers not installed. Local private memory remains available; do not run enable_knowledge.sh.'
else
  echo 'For knowledge, configure /etc/tosbot-ai/intelligence.json and a private DAV password file; then run sudo bash scripts/enable_knowledge.sh.'
fi
echo 'No inactive Social Gateway/Worker or experimental pilot is installed.'
