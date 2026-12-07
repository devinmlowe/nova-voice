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

## Backchannel fillers (issue #7)

A cascade cannot speak while it listens, so `cascade/backchannel_proxy.py`
sits in front of somora as a transparent Realtime WS proxy (default
`:10313` → `:10312`). It relays everything unchanged, watches the appended
mic audio, and in a mid-turn pause (after ~2 s of talking, before the 420 ms
end-of-turn) sends the client a pre-rendered "mm-hmm". somora never sees it.
Timing lives in `cascade/backchannel.py`.

1. With the Kokoro server up: `python -m cascade.render_fillers --voice af_heart`
2. `python -m cascade.backchannel_proxy`, and point clients at `:10313`.

| Variable | Default | Effect |
|---|---|---|
| `NOVA_BACKCHANNEL_UPSTREAM` | `ws://127.0.0.1:10312/v1/realtime` | somora endpoint |
| `NOVA_BACKCHANNEL_PORT` | `10313` | proxy listen port (loopback) |
| `NOVA_BACKCHANNEL_DIR` | `cascade/fillers` | 24 kHz mono WAV clips; none = plain relay |
| `NOVA_BACKCHANNEL_EVENT` | `event` | `event` sends `nova.backchannel`; `delta` sends `response.output_audio.delta` (`response_id: "backchannel"`) |

Measured numbers: see `docs/wiki/Cascade-Local-Voice.md` and
`docs/wiki/Latency-Benchmark.md`.
