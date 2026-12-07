# nova-voice

Fresh rebuild of the Nova voice pipeline. The previous v0.9.0 implementation and
its full history live in the private [`nova-voice-legacy`](https://github.com/devinmlowe/nova-voice-legacy)
repo (prior art — not ported).

## Layout

- `Containerfile`, `compose.yaml` — container/protocol layer
- `.github/` — CI, PR title check, agent review, issue triage, wiki sync
- `docs/wiki/` — mirrored to the repo wiki by `wiki-sync.yml`

## Status

Scaffold only — the voice-cascade implementation lands separately.
