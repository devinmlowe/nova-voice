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

**Pending.** Run and record here:

1. **Moshi q8-mlx step time on base 10-core M4** — official Rust CLI or rlx-moshi. Verdict criterion: ≤80 ms/frame sustained, alongside HAOS VM. ~8–10 GB resident vs ~11 GB free.
2. **Container overhead: protocol layer in-container vs bare host** — round-trip WS audio frame → response on `container` (Apple native runtime) vs host process, same machine, N≥100 frames, report p50/p95. This is the number that locks the runtime decision.
3. **Cascade end-to-end** — whisper :10300 → afm :9999 → Kokoro, VAD-settle and TTS-first-audio broken out separately.

Method note from the repo's own history: validate the instrument before trusting the measurement (pitch-tracker octave errors; VAD bench fragment splitting). Keep a slow round-trip veto for decisions.

## Related

[[Home]] · [[Architecture]] · [[Containerization-and-Runtime]]
