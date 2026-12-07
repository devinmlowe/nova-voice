# Review guidelines

Read by the agent reviewer (`.github/scripts/agent-review.mjs`) on every pull
request. Keep it short: it is sent with every review.

## The project

Nova Voice is a local voice cascade in Python: Parakeet for ASR, Moshi for
turn-taking, Kokoro for TTS, MLX as the inference backend. Models run
bare-metal on the Apple Silicon Mac as macOS LaunchAgents; the portable
protocol/orchestration layer (`main.py`, `Containerfile`) is what gets built
and containerized. Metal-critical model processes never move into containers.

- `cascade/` the voice pipeline and its orchestration.
- `perf/` empirical live-stack tests (barge-in, roundtrip latency). These
  need the running local stack on Apple Silicon and belong to the mini's
  slow lane (`pytest -m slow`) — never to CI's fast lane.
- `docs/wiki/` the architecture notes, including
  Containerization-and-Runtime and Cascade-Local-Voice.

## What to hold a change to

- No secret, key or token in the repository. Endpoints live in `.env.local`
  (never committed); nothing committed may name an endpoint or key.
- The protocol layer must still build and boot in the container with no
  models present; the fast lane (`pytest -m "not slow" --ignore=perf`) must
  pass on a plain Linux runner.
- Text from models or from the local stack is untrusted at the protocol
  boundary: validate before it reaches subprocesses, files or the network.
- Latency budget is the product: TTFA and barge-in numbers in `perf/` only
  ever get worse with a merge if the diff says so explicitly.
- A behavior change to the cascade should come with a test in the fast lane
  unless the diff is config or docs only.

## What not to raise

- Choice of models, voices or latency targets: that is the builder's call.
- Long lines, dense one-liners and missing comments: that is the house style.
- Requests for a framework, TypeScript or moving models into containers.
