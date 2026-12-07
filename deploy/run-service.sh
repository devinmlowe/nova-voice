#!/bin/bash
# Run one host-native cascade process in the foreground, for launchd (#9).
# Usage: deploy/run-service.sh <whisper-server|whisper-proxy|kokoro|rtv>
#
# Real endpoints, paths and tokens come from the gitignored .env.local at the
# repo root; nothing machine-specific is committed. Variables it reads:
#   NOVA_WHISPER_SERVER_BIN   whisper.cpp `whisper-server` binary
#   NOVA_WHISPER_MODEL        ggml model file (e.g. ggml-base.en.bin)
#   NOVA_RTV_DIR              somora_realtimevoice checkout (with its .venv)
#   NOVA_RTV_TOKEN            somora instance Bearer token
# The cascade's own Python services use the repo's .venv (uv venv).
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO"
if [ -f .env.local ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env.local
  set +a
fi
PY="$REPO/.venv/bin/python"

need() {
  if [ -z "${!1:-}" ]; then
    echo "run-service: $1 is not set (add it to .env.local)" >&2
    exit 78  # EX_CONFIG: launchd's KeepAlive still retries, throttled
  fi
}

case "${1:-}" in
  whisper-server)
    need NOVA_WHISPER_SERVER_BIN
    need NOVA_WHISPER_MODEL
    exec "$NOVA_WHISPER_SERVER_BIN" -m "$NOVA_WHISPER_MODEL" \
      --host 127.0.0.1 --port 10301 --convert
    ;;
  whisper-proxy)
    exec "$PY" cascade/whisper_proxy.py
    ;;
  kokoro)
    exec "$PY" cascade/kokoro_speech_server.py
    ;;
  rtv)
    need NOVA_RTV_DIR
    need NOVA_RTV_TOKEN
    export REALTIMEVOICE_AUTH_TOKEN="$NOVA_RTV_TOKEN"
    cd "$NOVA_RTV_DIR"
    exec "$NOVA_RTV_DIR/.venv/bin/python" -m realtimevoice --host 127.0.0.1 --port 10312
    ;;
  *)
    echo "usage: $0 <whisper-server|whisper-proxy|kokoro|rtv>" >&2
    exit 64
    ;;
esac
