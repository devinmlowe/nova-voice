# Nova Voice

A locally-hosted, full-duplex voice assistant for the Mac mini M4 (10-core, 24 GB) — a local equivalent of OpenAI's GPT-Live, driven by the research synthesis on [[Home]] and built with bot attribution per fleet policy.

## Goal

Match GPT-Live's three qualities locally, on 24 GB of unified memory:

1. **Backchannels** — "uh-huh"/"mm-hmm" acknowledgment while the user talks.
2. **Natural barge-in** — full-duplex interruption, not half-duplex turn-taking.
3. **Conversational disfluency** — thinking pauses and natural delivery, not flat radio-announcer TTS.

## The verdict that shapes this repo (research synthesis, 2026-12-07)

No single local stack does all three criteria **plus** tool calling within 24 GB. The architecture that matches GPT-Live is the one GPT-Live itself uses: **a full-duplex speech-to-speech front-end for feel, with a separate backend for brains.**

- **Pragmatic 80% path (today):** a Realtime-protocol **cascade** over the existing stack — whisper STT (:10300) → **afm** Apple Foundation Models (:9999) / LiteLLM (:4000) → Kokoro TTS. Matches GPT-Live on latency and barge-in; **backchannels bend first, architecturally** (a cascade cannot speak while listening).
- **Native path:** **Moshi-class S2S** at q8 (~8–10 GB) / q4 (~5 GB) — all three criteria natively, but no tool calling. Gate: two ~20-minute empirical tests (Moshi q8-mlx step time ≤80 ms/frame on the base M4; whether moshika-rl-seamless quantizes cleanly to q8).
- **End-state:** **hybrid** — Moshi front-end for feel + afm/LiteLLM backend for brains, mirroring GPT-Live's own design.

See [[Architecture]] for the component map, [[Containerization-and-Runtime]] for the container decision, [[Latency-Benchmark]] for measurement, [[CI-CD]] for the pipeline.

## Stack today (v0.9.0)

Browser mic → streaming STT (Parakeet MLX) → Hermes agent API (OpenAI-compatible) → sentence aggregation → Kokoro MLX TTS → browser audio. MLX-only audio stack, zero PyTorch. Runs as a macOS launchd service.
