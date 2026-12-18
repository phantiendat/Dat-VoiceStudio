#!/bin/bash
# Explicit launch only: no installs, no model downloads, no killing shared services.
set -euo pipefail
[[ "$(uname -s)" == Darwin && "$(uname -m)" == arm64 ]] || {
  echo "Run the DAT profile on your Apple Silicon Mac." >&2; exit 1;
}
cd "$(dirname "$0")/.."
ROOT="$(pwd -P)"
case "$ROOT/" in */workspace/*|*/scratch/*|*/.codex/*) echo "Move checkout outside Codex/workspace." >&2; exit 1;; esac
DAT_HOME="${DAT_AI_HOME:-$HOME/Library/Application Support/DAT-AI}"
PY="${DAT_VOICESTUDIO_PYTHON:-$DAT_HOME/VoiceStudio/venv/bin/python}"
[[ -x "$PY" ]] || { echo "Point DAT_VOICESTUDIO_PYTHON at the already-approved VoiceStudio environment." >&2; exit 1; }
[[ -d node_modules ]] || { echo "Install locked frontend dependencies explicitly after approval." >&2; exit 1; }
export OMNIVOICE_DATA_DIR="${DAT_VOICESTUDIO_DATA:-$DAT_HOME/VoiceStudio/data}"
export DAT_SHARED_AI=1
export DAT_VIENEU_PORT="${DAT_VIENEU_PORT:-18766}"
export DAT_WHISPERX_PORT="${DAT_WHISPERX_PORT:-18767}"
export DAT_WHISPERX_LANGUAGE="${DAT_WHISPERX_LANGUAGE:-en}"
export OMNIVOICE_ASR_BACKEND=dat-whisperx
export OMNIVOICE_LLM_BACKEND=openai-compat
export LLM_DEFAULT_PROVIDER=custom
export TRANSLATE_PROVIDER=openai
export TRANSLATE_BASE_URL=http://127.0.0.1:8000/v1
export TRANSLATE_API_KEY=local
export HF_HOME="${HF_HOME:-$HOME/.cache/huggingface}"
export HF_HUB_CACHE="${HF_HUB_CACHE:-$HF_HOME/hub}"
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
export OMNIVOICE_ANALYTICS_DISABLED=1
export OMNIVOICE_BIND_HOST=127.0.0.1
export OMNIVOICE_PORT="${OMNIVOICE_PORT:-3900}"
# Avoid local API requests being sent via a corporate HTTP_PROXY.
export NO_PROXY="127.0.0.1,localhost,${NO_PROXY:-}"
export no_proxy="$NO_PROXY"
# Exactly the ID advertised by the installed oMLX runtime; do not guess or download a model.
export TRANSLATE_MODEL="${DAT_GEMMA_MODEL:?Set DAT_GEMMA_MODEL to the exact Gemma 4 E4B 8-bit oMLX model ID}"
# Fail before launch if services are mismatched or disk reserve breached.
"$PY" - <<'PY'
import sys, os, shutil, json, http.client
sys.path.insert(0, "backend")
from services.dat_shared_client import health
for service, clone in (("dat-vieneu", True), ("dat-whisperx", False)):
    health(service, cloning=clone)
conn = http.client.HTTPConnection("127.0.0.1", 8000, timeout=5)
try:
    conn.request("GET", "/v1/models")
    with conn.getresponse() as r:
        if r.status != 200:
            raise RuntimeError("oMLX models endpoint unavailable")
        ids = [m["id"] for m in json.loads(r.read(2_000_000))["data"]]
    if os.environ["TRANSLATE_MODEL"] not in ids:
        raise RuntimeError("DAT_GEMMA_MODEL was not advertised by oMLX")
finally:
    conn.close()
for path in (os.environ["OMNIVOICE_DATA_DIR"], os.environ["HF_HUB_CACHE"]):
    while not os.path.exists(path):
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    if shutil.disk_usage(path).free < 200 * 1024**3:
        raise RuntimeError("Keep at least 200 GiB free; no deployment")
print("Shared model endpoints ready; no weights loaded by this preflight.")
PY
# External interpreter: bypass dev .venv lookup and automatic environment setup.
export OMNIVOICE_BACKEND_CMD="$("$PY" -c 'import json,sys,os; print(json.dumps([sys.argv[1], "-B", "-m", "uvicorn", "main:app", "--app-dir", "backend", "--host", "127.0.0.1", "--port", os.environ["OMNIVOICE_PORT"]]))' "$PY")"
exec bun run --cwd electron dev
