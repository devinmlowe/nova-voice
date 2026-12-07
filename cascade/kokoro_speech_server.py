"""Kokoro-onnx TTS server exposing OpenAI-compatible POST /v1/audio/speech.

Host-native model process (Metal/CPU outside containers) per nova-voice policy.

Time-to-first-audio (issue #6) is shaped here in three ways:

1. **Warm at startup.** The model loads and runs one throwaway synthesis
   before the server accepts requests, so the first user turn never pays the
   ONNX load + first-inference cost.
2. **Keep-alive.** When idle for `NOVA_TTS_KEEPALIVE_SECS` (default 120 s) a
   tiny synthesis runs, so the weights stay resident under memory pressure
   instead of being paged out between turns. 0 disables it.
3. **Streaming PCM.** With `response_format: "pcm"` the input is split into
   sentences (and a long first sentence at its first clause pause) and each
   piece is sent as soon as it is synthesized. `"wav"` keeps the old
   one-shot, fully-sized WAV for clients that need it.
"""
from __future__ import annotations

import asyncio
import io
import os
import re
import threading
import time
import wave
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, suppress
from pathlib import Path

import numpy as np
from fastapi import FastAPI
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel

HERE = Path(__file__).parent
DEFAULT_VOICE = "af_heart"
WARMUP_TEXT = "Ready."
FIRST_MAX_CHARS = 60  # a first sentence longer than this is clause-split
MIN_CHUNK_CHARS = 12  # never send a first piece shorter than this

_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")
_CLAUSE_PAUSE = re.compile(r"(?<=[,;:—–])\s+")


def split_for_first_audio(text: str, first_max_chars: int = FIRST_MAX_CHARS,
                          min_chars: int = MIN_CHUNK_CHARS) -> list[str]:
    """Split text into synthesis chunks so the first one is short.

    Sentences become separate chunks. If the first sentence is longer than
    `first_max_chars`, it is split once at the first clause pause (comma,
    semicolon, colon, dash) that leaves at least `min_chars` in front. It is
    never cut mid-phrase: no pause, no split. Later sentences are left whole,
    because synthesis outruns playback once the first chunk is playing.
    """
    sentences = [s.strip() for s in _SENTENCE_END.split(text) if s.strip()]
    if not sentences or len(sentences[0]) <= first_max_chars:
        return sentences
    first = sentences[0]
    for match in _CLAUSE_PAUSE.finditer(first):
        head = first[:match.start()].strip()
        if len(head) >= min_chars:
            tail = first[match.end():].strip()
            return [head, tail, *sentences[1:]] if tail else sentences
    return sentences


def to_pcm16(samples: np.ndarray) -> bytes:
    return (np.clip(samples, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()


def encode_wav(pcm: bytes, rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


class Engine:
    """The loaded Kokoro model, loaded once and serialized behind a lock.

    The lock keeps a keep-alive synthesis from competing with a request for
    CPU; `last_used` lets the keep-alive skip while requests keep it warm.
    """

    def __init__(self, loader: Callable[[], object],
                 clock: Callable[[], float] = time.monotonic):
        self._loader = loader
        self._clock = clock
        self._model = None
        self._lock = threading.Lock()
        self.last_used: float | None = None

    def _ensure_loaded(self):
        if self._model is None:
            t0 = time.perf_counter()
            self._model = self._loader()
            print(f"kokoro loaded in {time.perf_counter() - t0:.1f}s", flush=True)
        return self._model

    def synth(self, text: str, voice: str, speed: float = 1.0) -> tuple[bytes, int]:
        with self._lock:
            model = self._ensure_loaded()
            samples, rate = model.create(text, voice=voice, speed=speed, lang="en-us")
            self.last_used = self._clock()
        return to_pcm16(samples), int(rate)

    def warm(self, voice: str = DEFAULT_VOICE) -> None:
        t0 = time.perf_counter()
        self.synth(WARMUP_TEXT, voice)
        print(f"kokoro warm synth {(time.perf_counter() - t0) * 1000:.0f}ms", flush=True)

    def keepalive_due(self, interval_secs: float) -> bool:
        return self.last_used is None or self._clock() - self.last_used >= interval_secs


def keepalive_tick(engine: Engine, interval_secs: float, voice: str) -> bool:
    """Warm the engine if it has been idle for `interval_secs`. True if it ran."""
    if not engine.keepalive_due(interval_secs):
        return False
    engine.warm(voice)
    return True


async def _keepalive_loop(engine: Engine, interval_secs: float, voice: str) -> None:
    while True:
        await asyncio.sleep(interval_secs / 4)
        try:
            await asyncio.to_thread(keepalive_tick, engine, interval_secs, voice)
        except Exception as exc:  # noqa: BLE001 — keep-alive must never take the server down
            print(f"kokoro keep-alive failed: {exc}", flush=True)


async def pcm_chunks(engine: Engine, chunks: list[str], voice: str,
                     speed: float) -> AsyncIterator[bytes]:
    """Synthesize chunk by chunk, yielding each one's PCM as soon as it exists.

    A client that disconnects (barge-in) stops the generator between chunks,
    so the rest of the text is never synthesized.
    """
    t0 = time.perf_counter()
    for i, text in enumerate(chunks):
        pcm, _rate = await asyncio.to_thread(engine.synth, text, voice, speed)
        if i == 0:
            print(f"tts: first chunk {len(text)} chars in "
                  f"{(time.perf_counter() - t0) * 1000:.0f}ms", flush=True)
        yield pcm


class SpeechReq(BaseModel):
    model: str = "kokoro"
    input: str
    voice: str = DEFAULT_VOICE
    speed: float = 1.0
    response_format: str = "wav"
    stream: bool = False


def create_app(engine: Engine, *, warmup: bool, keepalive_secs: float,
               voice: str = DEFAULT_VOICE) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if warmup:
            await asyncio.to_thread(engine.warm, voice)
        task = None
        if keepalive_secs > 0:
            task = asyncio.create_task(_keepalive_loop(engine, keepalive_secs, voice))
        yield
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    app = FastAPI(lifespan=lifespan)

    @app.post("/v1/audio/speech")
    async def speech(req: SpeechReq):
        chunks = split_for_first_audio(req.input)
        if req.response_format == "pcm":
            return StreamingResponse(
                pcm_chunks(engine, chunks, req.voice, req.speed),
                media_type="audio/pcm",
            )
        t0 = time.perf_counter()
        pcm, rate = bytearray(), 24000
        for text in chunks:
            part, rate = await asyncio.to_thread(engine.synth, text, req.voice, req.speed)
            pcm += part
        synth_ms = (time.perf_counter() - t0) * 1000
        print(f"tts: {len(req.input)} chars -> {len(pcm) / 2 / rate:.2f}s audio, "
              f"synth {synth_ms:.0f}ms", flush=True)
        return Response(encode_wav(bytes(pcm), rate), media_type="audio/wav",
                        headers={"X-TTS-Synth-Ms": str(round(synth_ms))})

    @app.get("/v1/models")
    def models():
        return {"data": [{"id": "kokoro", "object": "model"}]}

    return app


def _load_kokoro():
    from kokoro_onnx import Kokoro  # imported lazily: tests run without it

    return Kokoro(str(HERE / "kokoro-v1.0.onnx"), str(HERE / "voices.bin"))


def main() -> None:
    import uvicorn

    app = create_app(
        Engine(_load_kokoro),
        warmup=os.environ.get("NOVA_TTS_WARMUP", "1") != "0",
        keepalive_secs=float(os.environ.get("NOVA_TTS_KEEPALIVE_SECS", "120")),
    )
    uvicorn.run(app, host="0.0.0.0", port=10302, log_level="warning")


if __name__ == "__main__":
    main()
