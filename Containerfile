# Nova Voice — protocol-layer container
#
# Deliberately EXCLUDES the Metal-critical model processes. On Apple Silicon,
# Docker (and any Linux-VM container runtime) cannot reach the GPU: Parakeet
# STT, Kokoro/MLX TTS and Moshi stay bare-metal macOS host processes run by
# launchd. This image carries only the portable orchestration layer:
# the Realtime/WebSocket protocol server, VAD routing glue, and health
# endpoints — the parts that benefit from reproducible builds and CI.
#
# Preferred runtime on the host: Apple's native container runtime
# (Containerization framework, `container` CLI) — a lightweight Linux VM per
# container, no Docker Desktop daemon overhead. Docker Desktop works as a
# fallback (compose.yaml targets either). Benchmark:
# docs/wiki/Latency-Benchmark.md
FROM python:3.11-slim

WORKDIR /app

# Protocol layer only: HTTP + WebSocket server. No MLX, no parakeet, no
# mlx-audio — those never run inside a container on this architecture.
RUN pip install --no-cache-dir aiohttp python-dotenv numpy

COPY config.py gateway.py main.py middleware.py media_store.py \
     sentence_aggregator.py ./
# stt_streaming.py and tts_mlx.py import MLX and stay on the host; the
# containerized protocol server runs with NOVA_* env pointing audio at the
# host endpoints once the bridge is wired (docs/wiki/Architecture.md).

ENV NOVA_HOST=0.0.0.0 NOVA_WS_PORT=8765 NOVA_HTTP_PORT=8766

EXPOSE 8765 8766

HEALTHCHECK --interval=30s --timeout=3s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8766/health')" || exit 1

CMD ["python", "main.py"]
