# Cascade-Local-Voice

Design notes and measured results for the local OpenAI-Realtime-protocol voice
cascade (2026-12-07, dev-builder task t_c5fab2ad). Host: Mac mini M4 (10-core,
24 GB unified).

## Architecture

```
Browser/Conduit ──WS──> somora_realtimevoice (OpenAI Realtime protocol, VAD,
                        barge-in, cancellation fencing)   ← containerizable
                          │        │         │
                 STT  ▼      LLM ▼        TTS ▼
        whisper.cpp        afm @9999     Kokoro 82M onnx
        (base.en, proxy    (Apple Fndtn  (/v1/audio/speech,
        :10311/:10301)     Models, 3B)   WAV 24 kHz PCM16)
        └────── all three bare-metal macOS host processes ──────┘
```

## Measured round-trip (host-native protocol layer)

Spoken question "What is the weather forecast for tomorrow in Saint Charles?"
fed at realtime pace over the WS; measured from the client:

| Metric | Value |
|---|---|
| VAD speech_started | +187 ms from first audio |
| speech_stopped | +5.95 s (3.1 s utterance + trailing silence) |
| STT (whisper.cpp base.en) | ~140 ms |
| **TTFA** (speech_stopped → first `response.output_audio.delta`) | **1,528 ms** |
| e2e (speech start → first audio) | 7,482 ms |
| Answer transcript | correct, spoken (Kokoro `af_heart`) |

**Pass 1 verdict: sub-2.5 s TTFA target met** (1.53 s). LLM first-audio
`first_audio_delta_at` recorded by the server at ~1.4 s after response start.

## Barge-in (cancellation)

Streaming new speech while the answer plays: server log shows
`response_cancelled reason:"barge_in"` ~250 ms after the barge speech_started;
the old response's TTS is cut and the new utterance is STT'd and answered.
Works. Note: with no echo path in the test rig the answer audio can re-trigger
the VAD (spurious barge-in) — production needs the client mic to suppress
playback (echo cancellation) or the orchestrator's ducking.

## Criteria scorecard (vs GPT-Live: backchannels, barge-in, disfluency)

| Criterion | Cascade verdict |
|---|---|
| Backchannels | **Bends first** (architectural: half-duplex). Canned-filler hack possible. |
| Barge-in | **Works** — engineered cancellation, ~250 ms. |
| Disfluency | Partial: afm prompted for fillers; Kokoro renders them stiffly. |

## Container-runtime feasibility (macOS 26.6)

| Runtime | Protocol layer runs? | Findings |
|---|---|---|
| **Apple native `container`** (Containerization framework, brew `container`, kata 4.3.1 kernel) | **Yes** — image built with `container build`, server up, full WS round trip works | Cleanest fit: no Docker Desktop VM tax; needs host model services reachable from the vmnet. Containers reach the host at the **vmnet gateway** (address in `.env.local`; Apple's runtime has no `host.docker.internal`/`host.lima.internal` alias) — services must bind `0.0.0.0` (whisper proxy, Kokoro) or be forwarded (afm loopback-only → tiny TCP forwarder on port 9990). |
| **Docker Desktop** (linuxkit VM) | **Yes** — same image serves `/ui/` 200 | Works via well-known `host.docker.internal`; heavier (full LinuxKit VM resident), adds RAM pressure on a 24 GB host that also runs model processes. |

**Recommendation:** Apple native `container` for the protocol layer; Docker
Desktop stays installed for tooling but need not run for the cascade.
Latency cost of containerization measured: TTFA 2,516 ms through the Apple
container vs 1,528 ms host-native (~1 s: vmnet + afm forwarder hop).

## Test A: Moshi q8-mlx sustained step time (base M4)

`perf/moshi_bench.py` over `kyutai/moshika-mlx-q8` (8 GB q8 safetensors),
quantize(8, group 64) + `warmup()`, then 1,200 sustained `LmGen.step()` frames
with zeroed audio input:

| mean | median | p95 | max | verdict vs ≤80 ms/frame |
|---|---|---|---|---|
| **105.3 ms** | 104.1 | 118.1 | 231.8 | **FAIL** (1.32× realtime) |

Caveats: measured with the full service stack resident; swap was already
9 GB before the run and grew to ~16 GB during it, so paging inflation is
included. Even optimistically, the margin to 80 ms is negative — q8 Moshi on
a **base** M4 does not sustain the 160–200 ms-class full-duplex latency target.
Memory note: loading q8 pushed system free memory below the ~2 GB floor after
accounting for swap — on this host q4 (~5 GB) is the only sane next probe, and
the hybrid (Moshi front-end + afm backend) is **no-go on this hardware** at q8.

## Test B: RL-seamless q8 quant feasibility

`kyutai/moshika-rl-seamless` (2026-06 RL post-training of moshika, arXiv
2606.11167) ships **bf16 safetensors only** (model.safetensors, 15.4 GB,
~18 GB resident). No community q8 quant exists on HF as of 2026-12-07: the q8
artifacts that do exist (`moshika-mlx-q8`, `moshika-candle-q8`,
`moshiko-*-q8`) are all the **2024 base models**, not the RL checkpoints; the
RL repo has no MLX/Candle layout at all. Verdict: **not loadable within 24 GB
alongside the service stack — stop** (no self-quantization, per task scope).
The RL-seamless direction wants a 32–48 GB M-Pro/Max.

## Overall go/no-go

- **Cascade (whisper + afm + Kokoro behind somora_realtimevoice): GO** —
  working today, TTFA 1.53 s, barge-in ~250 ms. Backchannels need the
  canned-filler hack.
- **Hybrid Moshi front-end + afm backend: NO-GO** on base M4 at q8 (step-time
  fail + RAM floor); only revisit with q4 Moshi or bigger RAM.
