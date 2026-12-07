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
| Kokoro TTS | 10302 | `cascade/kokoro_speech_server.py` (`/v1/audio/speech`; `pcm` streams 24 kHz PCM16 per sentence, `wav` is one-shot) |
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

### Kokoro time-to-first-audio knobs

The Kokoro server warms the model before it accepts requests and keeps it
warm while idle, and with `audio_format: "pcm"` (as in the example settings)
it streams each sentence as soon as it is synthesized, splitting a long first
sentence at its first clause pause. Environment variables:

| Variable | Default | Effect |
|---|---|---|
| `NOVA_TTS_WARMUP` | `1` | `0` skips the startup load + warm synthesis |
| `NOVA_TTS_KEEPALIVE_SECS` | `120` | idle seconds before a tiny keep-alive synthesis; `0` disables |

Measured numbers: see `docs/wiki/Cascade-Local-Voice.md` and
`docs/wiki/Latency-Benchmark.md`.
