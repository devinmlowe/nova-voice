"""Pre-render backchannel fillers (#7) with the local Kokoro server.

Run on the Mac with the Kokoro server up:
    python -m cascade.render_fillers [--voice af_heart] [--url http://localhost:10302/v1]
Writes 24 kHz mono WAVs to cascade/fillers/, which backchannel_proxy loads.
Use the same voice as the conversation so the fillers sound like the assistant.
"""
from __future__ import annotations

import argparse
import json
import re
import urllib.request
from collections.abc import Callable
from pathlib import Path

PHRASES = ["Mm-hmm.", "Uh-huh.", "Right.", "Okay.", "Yeah."]


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "", text.lower().replace(" ", "-"))


def render(phrases: list[str], voice: str, out_dir: Path,
           fetch: Callable[[str, str], bytes]) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for text in phrases:
        path = out_dir / f"{slug(text)}.wav"
        path.write_bytes(fetch(text, voice))
        paths.append(path)
    return paths


def http_fetch(base_url: str) -> Callable[[str, str], bytes]:
    def fetch(text: str, voice: str) -> bytes:
        body = json.dumps({"input": text, "voice": voice, "response_format": "wav"}).encode()
        req = urllib.request.Request(f"{base_url.rstrip('/')}/audio/speech", data=body,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.read()
    return fetch


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--voice", default="af_heart")
    p.add_argument("--url", default="http://localhost:10302/v1")
    p.add_argument("--out", default=str(Path(__file__).parent / "fillers"))
    a = p.parse_args()
    for path in render(PHRASES, a.voice, Path(a.out), http_fetch(a.url)):
        print(path)


if __name__ == "__main__":
    main()
