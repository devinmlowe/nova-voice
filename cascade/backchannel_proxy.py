"""Backchannel sidecar (#7): a transparent Realtime WS proxy in front of somora.

    client  <->  backchannel_proxy (:10313)  <->  somora_realtimevoice (:10312)

Every message is relayed unchanged in both directions. The proxy also reads
the mic audio the client appends, runs a cheap per-20 ms RMS speech check,
and feeds `BackchannelPolicy`; when the policy fires, a pre-rendered filler
("mm-hmm") goes to the client only. somora never sees it, so it never enters
the conversation.

Fillers go out as a `nova.backchannel` event (`audio` = base64 PCM16 24 kHz
mono) by default; standard Realtime clients ignore unknown events, so this is
safe. `NOVA_BACKCHANNEL_EVENT=delta` sends them as
`response.output_audio.delta` with `response_id: "backchannel"` instead, for
clients that play any delta they get.

Fillers are 24 kHz mono PCM16 WAVs in `NOVA_BACKCHANNEL_DIR` (default
`cascade/fillers/`); render them on the Mac with `render_fillers.py`. With
none present the proxy is a plain relay.
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import itertools
import json
import os
import wave
from collections.abc import Callable
from pathlib import Path

import numpy as np
import websockets

from cascade.backchannel import BackchannelPolicy

RATE = 24000
FRAME_SAMPLES = RATE // 50  # 20 ms
ASSISTANT_START = {"response.created", "response.output_audio.delta"}
ASSISTANT_END = {"response.done", "response.cancelled"}


def speech_flags(pcm: bytes, threshold_rms: float) -> list[bool]:
    """One loudness verdict per whole 20 ms frame of PCM16 mono."""
    samples = np.frombuffer(pcm[: len(pcm) - len(pcm) % 2], dtype="<i2").astype(np.float64)
    whole = len(samples) // FRAME_SAMPLES
    if whole == 0:
        return []
    frames = samples[: whole * FRAME_SAMPLES].reshape(whole, FRAME_SAMPLES)
    rms = np.sqrt(np.mean(frames ** 2, axis=1))
    return [bool(r >= threshold_rms) for r in rms]


def load_fillers(directory: Path) -> list[bytes]:
    """PCM of every 24 kHz mono PCM16 WAV in `directory`, sorted by name."""
    directory = Path(directory)
    if not directory.is_dir():
        return []
    clips = []
    for path in sorted(directory.glob("*.wav")):
        with wave.open(str(path)) as w:
            if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (RATE, 1, 2):
                print(f"backchannel: skipping {path.name} (need 24 kHz mono PCM16)", flush=True)
                continue
            clips.append(w.readframes(w.getnframes()))
    return clips


class BackchannelSession:
    """Per-connection state: audio clock, policy, filler rotation.

    Time is audio time (samples appended so far), not wall time, so decisions
    follow the talker exactly however the network batches the chunks.
    """

    def __init__(self, policy: BackchannelPolicy, fillers: list[bytes], *,
                 threshold_rms: float = 350.0, event_mode: str = "event"):
        self.policy = policy
        self._fillers = itertools.cycle(fillers) if fillers else None
        self._threshold = threshold_rms
        self._event_mode = event_mode
        self._frames = 0

    def on_upstream_message(self, msg: str | bytes) -> None:
        kind = _event_type(msg)
        if kind in ASSISTANT_START:
            self.policy.set_assistant_speaking(True)
        elif kind in ASSISTANT_END:
            self.policy.set_assistant_speaking(False)

    def on_client_message(self, msg: str | bytes) -> list[str]:
        """Messages to send back to the client (fillers) for one client message."""
        if self._fillers is None or _event_type(msg) != "input_audio_buffer.append":
            return []
        try:
            pcm = base64.b64decode(json.loads(msg).get("audio", ""))
        except (binascii.Error, ValueError, TypeError):
            return []
        out = []
        for is_speech in speech_flags(pcm, self._threshold):
            self._frames += 1
            if self.policy.on_frame(is_speech, self._frames * FRAME_SAMPLES / RATE):
                out.append(self._filler_event(next(self._fillers)))
        return out

    def _filler_event(self, clip: bytes) -> str:
        audio = base64.b64encode(clip).decode()
        if self._event_mode == "delta":
            return json.dumps({"type": "response.output_audio.delta",
                               "response_id": "backchannel", "item_id": "backchannel",
                               "output_index": 0, "content_index": 0, "delta": audio,
                               "audio": audio})
        return json.dumps({"type": "nova.backchannel", "audio": audio})


def _event_type(msg: str | bytes) -> str | None:
    if not isinstance(msg, str):
        return None
    try:
        ev = json.loads(msg)
    except ValueError:
        return None
    return ev.get("type") if isinstance(ev, dict) else None


_FORWARD_HEADERS = ("Authorization",)


def make_handler(upstream_url: str, new_session: Callable[[], BackchannelSession]):
    """A websockets server handler that proxies one client to `upstream_url`."""

    async def handler(client):
        headers = {k: client.request.headers[k] for k in _FORWARD_HEADERS
                   if k in client.request.headers}
        subprotocols = client.request.headers.get_all("Sec-WebSocket-Protocol")
        url = upstream_url.rstrip("/") + _query(client.request.path)
        async with websockets.connect(
            url, additional_headers=headers,
            subprotocols=[p.strip() for s in subprotocols for p in s.split(",")] or None,
            max_size=None,
        ) as upstream:
            session = new_session()

            async def up():
                async for msg in client:
                    await upstream.send(msg)
                    for filler in session.on_client_message(msg):
                        await client.send(filler)

            async def down():
                async for msg in upstream:
                    session.on_upstream_message(msg)
                    await client.send(msg)

            tasks = [asyncio.create_task(up()), asyncio.create_task(down())]
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for t in pending:
                t.cancel()
            for t in done:
                if t.exception() and not isinstance(t.exception(), websockets.ConnectionClosed):
                    raise t.exception()

    return handler


def echo_subprotocol(_conn, offered):
    """Accept the client's first offered subprotocol (e.g. "realtime").

    Browsers drop a connection whose requested subprotocol is not answered,
    and the proxy cannot know in advance which one the client will use.
    """
    return offered[0] if offered else None


def serve(handler, host: str, port: int):
    return websockets.serve(handler, host, port, max_size=None,
                            select_subprotocol=echo_subprotocol)


def _query(path: str) -> str:
    return path[path.index("?"):] if "?" in path else ""


def main() -> None:
    here = Path(__file__).parent
    fillers = load_fillers(Path(os.environ.get("NOVA_BACKCHANNEL_DIR", here / "fillers")))
    upstream = os.environ.get("NOVA_BACKCHANNEL_UPSTREAM", "ws://127.0.0.1:10312/v1/realtime")
    port = int(os.environ.get("NOVA_BACKCHANNEL_PORT", "10313"))
    mode = os.environ.get("NOVA_BACKCHANNEL_EVENT", "event")
    print(f"backchannel proxy :{port} -> upstream, {len(fillers)} fillers, mode={mode}",
          flush=True)

    def new_session() -> BackchannelSession:
        return BackchannelSession(BackchannelPolicy(), fillers, event_mode=mode)

    async def run():
        async with serve(make_handler(upstream, new_session), "127.0.0.1", port):
            await asyncio.Future()

    asyncio.run(run())


if __name__ == "__main__":
    main()
