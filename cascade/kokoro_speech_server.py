"""Kokoro-onnx TTS server exposing OpenAI-compatible POST /audio/speech.

Streams a WAV (24 kHz PCM16 mono) built from the synthesized float32 audio.
Host-native model process (Metal/CPU outside containers) per nova-voice policy.
"""
from __future__ import annotations

import io
import time
import wave
import numpy as np
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from kokoro_onnx import Kokoro
from pydantic import BaseModel

HERE = Path(__file__).parent
app = FastAPI()
_k = None


def kokoro() -> Kokoro:
    global _k
    if _k is None:
        t0 = time.time()
        _k = Kokoro(str(HERE / "kokoro-v1.0.onnx"), str(HERE / "voices.bin"))
        print(f"kokoro loaded in {time.time()-t0:.1f}s", flush=True)
    return _k


class SpeechReq(BaseModel):
    model: str = "kokoro"
    input: str
    voice: str = "af_heart"
    speed: float = 1.0
    response_format: str = "wav"
    stream: bool = False


def encode_wav(pcm: bytes, rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


@app.post("/v1/audio/speech")
def speech(req: SpeechReq):
    t0 = time.time()
    samples, sr = kokoro().create(req.input, voice=req.voice, speed=req.speed, lang="en-us")
    pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype("int16").tobytes()
    first_ms = (time.time() - t0) * 1000
    print(f"tts: {len(req.input)} chars -> {len(pcm)/2/sr:.2f}s audio, synth {first_ms:.0f}ms", flush=True)
    body = encode_wav(pcm, int(sr))
    return StreamingResponse(
        iter([body]),
        media_type="audio/wav",
        headers={"X-TTS-First-Audio-Ms": str(round(first_ms))},
    )


@app.get("/v1/models")
def models():
    return {"data": [{"id": "kokoro", "object": "model"}]}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=10302, log_level="warning")
