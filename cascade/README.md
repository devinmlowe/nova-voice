# Local voice cascade (protocol layer + host-native model services)

OpenAI-Realtime-protocol voice cascade running entirely on-host: somora_realtimevoice
(the Realtime WS server, VAD, barge-in) over whisper.cpp STT + Apple Foundation
Models (afm) LLM + Kokoro TTS.

**Architecture rule (see Containerfile header):** Metal-critical model processes
whisper.cpp / afm / Kokoro / Moshi stay **bare-metal macOS processes**. Only the
protocol/orchestration layer (somora_realtimevoice) is containerizable.

## Host model services (port map, from .env.local — never committed)

| Service | Default port | Source |
|---|---|---|
| whisper.cpp server | 10301 | `whisper-server -m ggml-base.en.bin --convert` |
| whisper OpenAI-path proxy | 10311 | `cascade/whisper_proxy.py` (whisper.cpp serves `/inference`; somora expects `/v1/audio/transcriptions`) |
| afm (Apple Foundation Models) | 9999 | existing `com.local.afm` LaunchAgent (binds loopback) |
| afm forwarder to containers | 9990 | `cascade/afm_forwarder.py` (only needed when the protocol layer runs in a container) |
| Kokoro TTS | 10302 | `cascade/kokoro_speech_server.py` (`/v1/audio/speech`, WAV 24 kHz PCM16) |
| somora_realtimevoice | 10312 | upstream `thenaxon/somora_realtimevoice` + `cascade/rtv.settings.example.json` |

`.env.local` (gitignored) carries real endpoint values on this machine
(LAN-IP form preferred over Tailscale hostnames per fleet policy).
`NOVA_RTV_TOKEN` holds the somora instance Bearer token for `perf/` scripts.

## Running

1. `uv venv && uv pip install -e .` in a checkout of somora_realtimevoice;
   point `data/settings.json` at the three backends (see
   `cascade/rtv.settings.example.json`, substituting real endpoints from
   `.env.local`).
2. Start the three host services (each is a bare `python` launch, intended to
   become launchd agents):
   `whisper_proxy.py` (10311), `kokoro_speech_server.py` (10302),
   and afm stays up from its LaunchAgent.
3. `python -m realtimevoice --host 127.0.0.1 --port 10312` with
   `REALTIMEVOICE_AUTH_TOKEN` from `.env.local`.

## Hermes Local Live as the LLM (issue #10)

Hermes' Conduit plugin serves an OpenAI-compatible model at
`<dashboard>/api/plugins/conduit_push/local-live/v1` (spec: issue #10). The
`hermes` conversation profile in `rtv.settings.example.json` uses it through
somora's `openai_http` adapter in place of afm:

- `base_url`: the Mac dashboard address as the mini reaches it (LAN or
  Tailscale) + that path. Real host goes in `.env.local` only.
- `api_key`: the per-profile key from `POST /local-live/key` (valid on the
  `/v1` routes only). Hermes keeps history and uses only the newest user
  message; one live call per profile at a time.

Check reachability from the mini before switching profiles:
`NOVA_LOCAL_LIVE_URL=… NOVA_LOCAL_LIVE_KEY=… python -m cascade.local_live_check`
(status, models, and one streamed reply with time-to-first-token; the key is
never printed).

Measured numbers: see `docs/wiki/Cascade-Local-Voice.md` and
`docs/wiki/Latency-Benchmark.md`.
