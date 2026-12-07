# Containerization and runtime decision

Devin's requirement: the service must be containerized — native Mac containers, virtualization, or Docker — "whichever lends the most native hardware experience and reduces latency."

## The constraint that decides everything

On Apple Silicon, **Docker Desktop runs containers inside a Linux VM and cannot reach Metal/GPU.** Containerizing the model processes (Parakeet STT, Kokoro MLX TTS, Moshi S2S) would destroy the hardware-native latency advantage. Therefore:

1. **Metal-critical components stay bare-metal macOS host processes** (launchd LaunchAgents, as today).
2. **The portable protocol/orchestration layer is containerized** (Realtime protocol server, VAD routing glue, health endpoints) for reproducibility and CI/CD.

`Containerfile` + `compose.yaml` at the repo root carry the protocol layer only — no MLX, no parakeet, no mlx-audio in the image.

## Runtime comparison

| | Apple native container runtime (Containerization framework, `container` CLI, macOS 26) | Docker Desktop |
|---|---|---|
| VM model | Lightweight per-container Linux VM (Virtualization.framework) | One Linux VM (VZ) running a shared dockerd |
| Overhead | Lowest; near-native boot, minimal memory tax | Daemon + VM overhead, higher idle RAM |
| GPU/Metal | Still none (Linux VM) | Still none (Linux VM) |
| Orchestration | Single-host, simple CLI | Compose, broad ecosystem |
| Fit for this repo | **Preferred** — lightest native experience for a 1-container protocol layer | Fallback / parity check |

**Decision: Apple's native container runtime** for the host (lightest, most native hardware experience, per Devin's requirement). `compose.yaml` targets either runtime. **Latency benchmark in-container vs host: pending — record it in [[Latency-Benchmark]] before treating the container path as production-locked.**

## CI

The `container` job in `.github/workflows/ci.yml` builds the image and smoke-boots it on every PR and push to production.
