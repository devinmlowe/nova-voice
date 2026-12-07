# launchd dev service (issue #9)

Runs the host-native cascade on the Mac mini as LaunchAgents, so the Remote
Control lane has a live system to test against. Model processes stay
bare-metal; nothing here is containerized.

| Label | Process | Port |
|---|---|---|
| `com.local.nova-voice.whisper-server` | whisper.cpp `whisper-server` | 10301 |
| `com.local.nova-voice.whisper-proxy` | `cascade/whisper_proxy.py` | 10311 |
| `com.local.nova-voice.kokoro` | `cascade/kokoro_speech_server.py` | 10302 |
| `com.local.nova-voice.rtv` | somora_realtimevoice | 10312 |

afm (`com.local.afm`) is already a production service and is **not**
managed here. `launchd.py` refuses any label outside `com.local.nova-voice.`,
so the Hermes fleet and production model services are out of reach.

## Setup (in the dev checkout on the mini)

1. `uv venv && uv pip install -r requirements-test.txt kokoro-onnx uvicorn`
   (the cascade's own `.venv`), plus the Kokoro model files in `cascade/`.
2. Add to the gitignored `.env.local`: `NOVA_WHISPER_SERVER_BIN`,
   `NOVA_WHISPER_MODEL`, `NOVA_RTV_DIR` (somora checkout with its own
   `.venv`), `NOVA_RTV_TOKEN`. `deploy/run-service.sh` loads it at start.
3. `python3 deploy/launchd.py install --dry-run` to review, then without
   `--dry-run`. `status` and `uninstall` take the same optional service list.

Logs: `~/Library/Logs/nova-voice/<service>.log` (not rotated; the mini's
disk is tight, so truncate them now and then). Agents run with
`ProcessType=Interactive` to keep the latency path out of background QoS,
restart on crash (`KeepAlive.SuccessfulExit=false`, 10 s throttle), and exit
78 if a required `.env.local` variable is missing.
