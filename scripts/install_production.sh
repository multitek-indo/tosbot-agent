#!/usr/bin/env bash
# Fresh VPS only. No replacement of customized production source.
set -Eeuo pipefail
umask 077
cd "$(dirname "${BASH_SOURCE[0]}")/.."
[[ "$EUID" == 0 ]] || { echo 'Run with sudo'; exit 1; }
[[ $# == 1 ]] || { echo 'Usage: sudo bash scripts/install_production.sh /path/to/verified/multilingual-e5-small'; exit 1; }
MODEL="$(realpath "$1")"
[[ -d "$MODEL/onnx" ]] || { echo 'Model directory missing'; exit 1; }
for p in /opt/tosbot-ai /opt/tosbot-dashboard /opt/tosbot-semantic; do
  [[ ! -e "$p" ]] || { echo "Existing installation: $p; use a reviewed migration instead"; exit 1; }
done
for p in src/tosbot_ai/brain.py src/tosbot_ai/knowledge_ocr.py semantic/rc4/semantic.py semantic/rc5b_query.py semantic/requirements.lock semantic/model-manifest/SHA256SUMS; do
  test -f "$p"
done
MANIFEST="$PWD/semantic/model-manifest/SHA256SUMS"
(cd "$MODEL"; sha256sum --strict -c "$MANIFEST")
apt-get update
apt-get install -y --no-install-recommends poppler-utils tesseract-ocr tesseract-ocr-eng tesseract-ocr-ind tesseract-ocr-chi-sim tesseract-ocr-jpn tesseract-ocr-chi-tra util-linux
bash install.sh
install -d -o root -g root -m 0755 /opt/tosbot-semantic /opt/tosbot-semantic/rc4 /opt/tosbot-semantic/models/multilingual-e5-small/onnx
install -m 0644 semantic/rc4/semantic.py /opt/tosbot-semantic/rc4/semantic.py
install -m 0644 semantic/rc5b_query.py /opt/tosbot-semantic/rc5b_query.py
install -m 0644 semantic/requirements.lock /opt/tosbot-semantic/requirements.lock
for p in model.onnx tokenizer.json config.json; do
  install -m 0644 "$MODEL/onnx/$p" "/opt/tosbot-semantic/models/multilingual-e5-small/onnx/$p"
done
install -m 0644 "$MANIFEST" /opt/tosbot-semantic/models/multilingual-e5-small/SHA256SUMS
(cd /opt/tosbot-semantic/models/multilingual-e5-small; sha256sum --strict -c SHA256SUMS)
python3 -m venv /opt/tosbot-semantic/venv
/opt/tosbot-semantic/venv/bin/python -m pip install -r semantic/requirements.lock
/opt/tosbot-semantic/venv/bin/python -m pip check
/opt/tosbot-semantic/venv/bin/python -c 'import numpy, onnxruntime, tokenizers'
install -d -o tosbot-ai -g tosbot-ai -m 0700 /var/lib/tosbot-ai/intelligence /var/lib/tosbot-ai/semantic /var/lib/tosbot-ai/intelligence-library
if [[ ! -e /etc/tosbot-ai/intelligence.json ]]; then
  install -o root -g tosbot-ai -m 0640 deployment/intelligence.example.json /etc/tosbot-ai/intelligence.json
fi
install -d -o root -g root -m 0755 /etc/systemd/system/tosbot-ai.service.d
install -m 0644 deployment/systemd/90-production-memory.conf /etc/systemd/system/tosbot-ai.service.d/90-production-memory.conf
for unit in tosbot-knowledge-sync.service tosbot-knowledge-sync.timer tosbot-semantic-index.service tosbot-semantic-index.timer; do
  install -m 0644 "deployment/systemd/$unit" "/etc/systemd/system/$unit"
done
systemctl daemon-reload
bash dashboard/install.sh
echo 'Core installed. Configure /etc/tosbot-ai/tosbot.env, dashboard account, then run /opt/tosbot-dashboard/scripts/connect_telegram.sh.'
echo 'For knowledge, configure /etc/tosbot-ai/intelligence.json and a private DAV password file; then run sudo bash scripts/enable_knowledge.sh.'
echo 'No inactive Social Gateway/Worker or experimental pilot is installed.'
