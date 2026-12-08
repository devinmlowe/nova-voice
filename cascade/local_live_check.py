"""Check that the cascade can reach Hermes Local Live (issue #10).

Hermes' Conduit plugin serves an OpenAI-compatible model under
`<dashboard>/api/plugins/conduit_push/local-live/v1`. somora uses it as the
cascade's LLM through its `openai_http` adapter (profile
`hermes-local-live` in rtv.settings.example.json). This script probes it the
same way, from the machine somora runs on:

  1. GET  /local-live/status            (no key): available? why not?
  2. GET  /local-live/v1/models         (key)
  3. POST /local-live/v1/chat/completions, stream=true (key): time to first
     token and the reply

    NOVA_LOCAL_LIVE_URL=<dashboard>/api/plugins/conduit_push/local-live \\
    NOVA_LOCAL_LIVE_KEY=<per-profile key> python -m cascade.local_live_check

Both come from the gitignored .env.local; the key is never printed.
Note: the chat call is a real turn. Hermes keeps history and allows one live
call per profile, so don't run this during a call.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import dataclass, field

import httpx

DEFAULT_PROMPT = "Reply with one short sentence: are you there?"


@dataclass
class Result:
    available: bool = False
    status_reason: str = ""
    models: list[str] = field(default_factory=list)
    reply: str = ""
    first_token_ms: float | None = None
    total_ms: float | None = None
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def model_base_url(local_live_url: str) -> str:
    return local_live_url.rstrip("/") + "/v1"


def _fail(r: Result, what: str, resp: httpx.Response) -> None:
    try:
        msg = resp.json().get("error", {}).get("message", "")
    except (ValueError, AttributeError):
        msg = ""
    r.problems.append(f"{what}: HTTP {resp.status_code} {msg}".strip())


def check(client: httpx.Client, local_live_url: str, key: str,
          prompt: str = DEFAULT_PROMPT) -> Result:
    r = Result()
    base = local_live_url.rstrip("/")
    auth = {"Authorization": f"Bearer {key}"}

    resp = client.get(f"{base}/status", timeout=10)
    if resp.status_code != 200:
        _fail(r, "status", resp)
        return r
    status = resp.json()
    r.available = bool(status.get("available"))
    r.status_reason = str(status.get("reason") or "")
    if not r.available:
        r.problems.append(f"Local Live not available: {r.status_reason or 'no reason given'}")
        return r  # no turn into Hermes history when it says it can't serve one
    if status.get("in_call"):
        r.problems.append("a live call is in progress; skipping the chat probe")
        return r

    resp = client.get(f"{base}/v1/models", headers=auth, timeout=10)
    if resp.status_code != 200:
        _fail(r, "models", resp)
        return r
    r.models = [m.get("id", "") for m in resp.json().get("data", [])]

    body = {"model": "conduit", "stream": True,
            "messages": [{"role": "user", "content": prompt}]}
    t0 = time.perf_counter()
    with client.stream("POST", f"{base}/v1/chat/completions", headers=auth, json=body,
                       timeout=httpx.Timeout(None, connect=10)) as resp:
        if resp.status_code != 200:
            resp.read()
            _fail(r, "chat", resp)
            return r
        parts = []
        for line in resp.iter_lines():
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                delta = json.loads(data)["choices"][0].get("delta", {}).get("content") or ""
            except (ValueError, KeyError, IndexError):
                continue
            if delta and r.first_token_ms is None:
                r.first_token_ms = (time.perf_counter() - t0) * 1000
            parts.append(delta)
    r.total_ms = (time.perf_counter() - t0) * 1000
    r.reply = "".join(parts)
    if not r.reply:
        r.problems.append("chat stream returned no text")
    return r


def format_report(r: Result) -> str:
    # The probed host is deliberately not echoed: reports get pasted into
    # issues and chat, and real hosts stay in .env.local.
    lines = [
        f"model base_url for somora: {model_base_url('<dashboard>/api/plugins/conduit_push/local-live')}",
        f"available: {r.available}" + (f" ({r.status_reason})" if r.status_reason else ""),
        f"models: {', '.join(r.models) or '-'}",
    ]
    if r.first_token_ms is not None:
        lines.append(f"first token: {r.first_token_ms:.0f} ms, total: {r.total_ms:.0f} ms")
    if r.reply:
        lines.append(f"reply: {r.reply[:120]}")
    lines += [f"PROBLEM: {p}" for p in r.problems]
    lines.append("OK" if r.ok else "FAILED")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Probe Hermes Local Live for the cascade.")
    p.add_argument("--prompt", default=DEFAULT_PROMPT)
    a = p.parse_args(argv)
    url, key = os.environ.get("NOVA_LOCAL_LIVE_URL"), os.environ.get("NOVA_LOCAL_LIVE_KEY")
    if not url or not key:
        print("set NOVA_LOCAL_LIVE_URL and NOVA_LOCAL_LIVE_KEY (in .env.local)", file=sys.stderr)
        return 2
    with httpx.Client() as client:
        try:
            r = check(client, url, key, a.prompt)
        except httpx.HTTPError as exc:
            print(f"cannot reach Local Live: {type(exc).__name__}", file=sys.stderr)
            return 1
    print(format_report(r))
    return 0 if r.ok else 1


if __name__ == "__main__":
    sys.exit(main())
