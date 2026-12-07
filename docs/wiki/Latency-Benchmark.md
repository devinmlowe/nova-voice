# Latency benchmark

Living page — every number gets a date, a host, and a method. Nothing goes in without a measurement.

## Baselines (from the 2026-12-07 research synthesis, external sources)

| Path | Listener latency | Source tier |
|---|---|---|
| GPT-Live (reference) | median 2,444.8 ms | T1 (arXiv 2611.19118) |
| Well-built Pipecat cascade | median 2,616.0 ms (CI incl. zero vs GPT-Live) | T1 |
| OpenAI Realtime barge-in stop | 350–430 ms | T4 (Speko, 158 trials) |
| Local echo-cancel + truncate | 80–200 ms | T2 |
| afm warm short completion | ~210 ms | measured on-host |
| Moshi q8-mlx step target | ≤80 ms/frame | **unproven on base M4 — first test** |
| Kokoro TTS | ~0.07× RTF on M4 | measured on-host (repo perf/) |

## On-host measurements (this repo)

2026-12-07, Mac mini base M4, full service stack resident (45–42% nominal free,
swap 9→16 GB across the Moshi run). Method: scripted OpenAI-Realtime WS client
feeding a pre-recorded question at realtime pace (`perf/roundtrip_test.py`).

1. **Cascade end-to-end (host-native protocol layer)** — TTFA
   (speech_stopped → first `response.output_audio.delta`) **1,528 ms**;
   STT (whisper.cpp base.en) ~140 ms; e2e from speech start 7,482 ms
   (includes the 3.1 s utterance + trailing-silence VAD settle). Sub-2.5 s
   TTFA pass-1 target: **met**. Barge-in cancellation ~**250 ms** after the
   interrupting speech_started (`response_cancelled reason:"barge_in"`).
2. **Container overhead (Apple native `container`, kata 4.3.1)** — same
   cascade through the containerized protocol layer: TTFA **2,516 ms**
   (~+1.0 s vs host-native: vmnet + afm TCP-forwarder hop). Protocol layer
   runs in Apple's runtime and in Docker Desktop; Apple's runtime preferred
   (no LinuxKit VM resident). Host model services must bind `0.0.0.0` or be
   TCP-forwarded (afm) for containers to reach them at the vmnet gateway.
3. **Moshi q8-mlx step time on base 10-core M4** — sustained
   **105.3 ms/frame mean** (median 104.1, p95 118.1, max 231.8, N=1,000
   frames) vs ≤80 ms/frame target: **FAIL, 1.32× realtime**. Swap grew ~7 GB
   during the run, so paging inflation is included; margin to target remains
   negative even discounting it. `perf/moshi_bench.py`.
4. **RL-seamless q8 quant** — no community q8 exists (only 2024-base q8
   artifacts); shipped checkpoints are bf16-only (~15.4 GB file, ~18 GB
   resident): **not loadable in 24 GB** alongside services. Stopped per scope.

Method note from the repo's own history: validate the instrument before trusting the measurement (pitch-tracker octave errors; VAD bench fragment splitting). Keep a slow round-trip veto for decisions.

## Related

[[Home]] · [[Architecture]] · [[Containerization-and-Runtime]]
