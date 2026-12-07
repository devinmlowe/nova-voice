# CI/CD

Mirrors the devinmlowe/dustin-simulator pattern, adapted to a Python/MLX repo.

## Workflows (`.github/workflows/`)

| Workflow | Trigger | What it does |
|---|---|---|
| `ci.yml` | PR + push to production | **test** (ruff lint + `pytest -m "not slow"`) · **container** (builds `Containerfile`, smoke-boots) · **release** on production (Conventional-Commits versioning → GitHub Release) |
| `pr-title.yml` | PRs | Title must be a Conventional Commit (`feat:`/`fix:`/`feat!:`…) — the squash-merge title drives the release |
| `agent-review.yml` | PRs (`pull_request_target`) | Model reads the diff from main's copy of the script; posts a verdict. Needs `OPENROUTER_API_KEY` secret |
| `issue-triage.yml` | issues opened/reopened | Model gives each new issue labels, summary, duplicate check. Needs `OPENROUTER_API_KEY` |
| `wiki-sync.yml` | push to production touching `docs/wiki/` | Exact-mirrors `docs/wiki/` → the GitHub wiki. Needs `WIKI_PAT` secret (Contents: read/write, this repo only) |

## Intended required checks (ruleset on production)

`test`, `container`, `pr-title`, `agent-review` — same shape as dustin-simulator's `main` ruleset (deletion + non-fast-forward blocked, PR-only merges).

## Secrets to set (repo owner action)

- `OPENROUTER_API_KEY` — agent review + issue triage (same value as dustin-simulator).
- `WIKI_PAT` — fine-grained PAT, Contents read/write on this repo only, for wiki push.
- Optionally `TRIAGE_MODEL` / `REVIEW_MODEL` / `TRIAGE_REASONING` repository variables.

## Test policy (from CLAUDE.md, enforced by TDD directive)

`pytest -m "not slow" -q` (~10 s) is the fast gate CI runs. Slow/model-loading integration tests need Apple Silicon + Metal and run locally only (`pytest -q`).
