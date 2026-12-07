# Architecture

## Hybrid end-state (target)

```
                  ┌──────────── Metal-critical (bare-metal macOS, launchd) ────────────┐
   mic ──────────►│  Moshi-class S2S front-end (q8/q4)  OR  Parakeet MLX STT           │
                  │  Kokoro MLX TTS                                     ← Metal/GPU    │
                  └───────────────┬────────────────────────────────────────────────────┘
                                  │ OpenAI Realtime WS / text
                  ┌───────────────▼────────────────────────────────────────────────────┐
                  │  Protocol/orchestration layer  (containerized — portable)          │
                  │  Realtime protocol server · VAD routing · barge-in glue            │
                  └───────────────┬────────────────────────────────────────────────────┘
                                  │ OpenAI-compatible HTTP
                  ┌───────────────▼────────────────────────────────────────────────────┐
                  │  Backend brain (bare-metal host services)                          │
                  │  afm :9999 (Apple Foundation Models, ~3B, tools, 4k ctx)           │
                  │  LiteLLM :4000 (aux-local routing)  ·  whisper :10300 (STT)        │
                  └────────────────────────────────────────────────────────────────────┘
```

**Why this split:** on Apple Silicon, containers run inside a Linux VM and cannot touch Metal/GPU. Model processes must stay bare-metal; the orchestration layer is pure I/O and gains reproducibility from containerization.

## Current v0.9.0 flow

Browser (WS :8765) → `main.py: handle_browser_connection()` → VAD/PTT via `stt_streaming.StreamingSTT` (Parakeet MLX + adaptive SNR gate) → `gateway.py` → Hermes Agent API :8642 (SSE streaming) → `sentence_aggregator.py` → `tts_mlx.MlxTTS` (Kokoro) → browser.

State machine: `listening | processing | speaking`. One shared Parakeet instance for streaming + batch. `mlx_lock.py` serializes Metal access.

## Capability criteria vs architecture

| Criterion | Cascade | Native Moshi | Verdict |
|---|---|---|---|
| Backchannels | Bends **first** (architecturally impossible half-duplex) | Native | Moshi-class only |
| Barge-in | Engineered (echo-cancel + truncate/cancel, 80–200 ms local) | Native full-duplex | Cascade ≥ GPT-Live's measured 350–430 ms |
| Disfluency | Bends second (Kokoro renders fillers poorly) | Native (Mimi codec prosody) | Moshi-class only |

Canned-filler fallback for backchannels in cascade mode: orchestrator fires short WAVs during user VAD — mechanically works, not content-aware.

## Related

[[Home]] · [[Containerization-and-Runtime]] · [[Latency-Benchmark]] · [[CI-CD]]
