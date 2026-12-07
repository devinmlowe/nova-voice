"""Fast tests for the Kokoro TTS server's time-to-first-audio behaviour.

The real Kokoro model never loads here: a fake model stands in for it, so
these run in the cloud fast lane. Real-audio latency is measured on the Mac
with perf/roundtrip_test.py.
"""
import struct

import numpy as np
from fastapi.testclient import TestClient

from cascade import kokoro_speech_server as kss

RATE = 24000


class FakeModel:
    """Stands in for kokoro_onnx.Kokoro: 10 samples of audio per character."""

    def __init__(self):
        self.calls = []

    def create(self, text, voice, speed=1.0, lang="en-us"):
        self.calls.append(text)
        return np.full(len(text) * 10, 0.5, dtype=np.float32), RATE


def make_engine(clock=None):
    loads = []
    model = FakeModel()

    def loader():
        loads.append(1)
        return model

    kwargs = {"clock": clock} if clock else {}
    return kss.Engine(loader, **kwargs), model, loads


# --- splitting text so the first chunk of audio comes early -----------------

def test_short_sentence_is_one_chunk():
    assert kss.split_for_first_audio("Sure, I can do that.") == ["Sure, I can do that."]


def test_sentences_are_separate_chunks():
    assert kss.split_for_first_audio("Hi there. How are you? Good!") == [
        "Hi there.", "How are you?", "Good!",
    ]


def test_long_first_sentence_splits_at_first_clause_pause():
    text = ("Well, the weather in the mountains this weekend looks mostly clear, "
            "with a chance of light snow on Sunday night.")
    chunks = kss.split_for_first_audio(text, first_max_chars=60, min_chars=12)
    assert chunks == [
        "Well, the weather in the mountains this weekend looks mostly clear,",
        "with a chance of light snow on Sunday night.",
    ]


def test_long_first_sentence_without_pause_is_not_cut_mid_phrase():
    text = "The quick brown fox jumps over the lazy dog and keeps on running far away"
    assert kss.split_for_first_audio(text, first_max_chars=20) == [text]


def test_only_the_first_sentence_is_clause_split():
    text = "Okay. Then the second sentence is long, but it is not split at its comma at all."
    assert kss.split_for_first_audio(text, first_max_chars=20) == [
        "Okay.", "Then the second sentence is long, but it is not split at its comma at all.",
    ]


def test_empty_text_gives_no_chunks():
    assert kss.split_for_first_audio("   ") == []


def test_chunks_rejoin_to_the_input_words():
    text = "First, a clause here that runs long enough to split, then more. And another one."
    chunks = kss.split_for_first_audio(text, first_max_chars=30)
    assert " ".join(chunks).split() == text.split()


# --- engine: load once, keep warm --------------------------------------------

def test_engine_loads_model_once():
    engine, model, loads = make_engine()
    engine.synth("one", "af_heart")
    engine.synth("two", "af_heart")
    assert len(loads) == 1
    assert model.calls == ["one", "two"]


def test_synth_returns_pcm16():
    engine, _, _ = make_engine()
    pcm, rate = engine.synth("abc", "af_heart")
    assert rate == RATE
    assert len(pcm) == 30 * 2
    assert struct.unpack("<h", pcm[:2])[0] == int(0.5 * 32767)


def test_keepalive_due_before_first_use_and_after_idle():
    now = [100.0]
    engine, _, _ = make_engine(clock=lambda: now[0])
    assert engine.keepalive_due(60)
    engine.synth("x", "af_heart")
    now[0] += 30
    assert not engine.keepalive_due(60)
    now[0] += 31
    assert engine.keepalive_due(60)


def test_keepalive_tick_warms_only_when_idle():
    now = [0.0]
    engine, model, _ = make_engine(clock=lambda: now[0])
    engine.synth("request", "af_heart")
    assert not kss.keepalive_tick(engine, 60, "af_heart")
    now[0] += 61
    assert kss.keepalive_tick(engine, 60, "af_heart")
    assert model.calls == ["request", kss.WARMUP_TEXT]


# --- HTTP: warm at startup, stream PCM per chunk ------------------------------

def test_startup_loads_and_warms_the_model():
    engine, model, loads = make_engine()
    app = kss.create_app(engine, warmup=True, keepalive_secs=0)
    with TestClient(app):
        assert len(loads) == 1
        assert model.calls == [kss.WARMUP_TEXT]


def test_startup_warmup_can_be_disabled():
    engine, _, loads = make_engine()
    with TestClient(kss.create_app(engine, warmup=False, keepalive_secs=0)):
        assert loads == []


def test_pcm_response_streams_each_chunk_in_order():
    engine, model, _ = make_engine()
    app = kss.create_app(engine, warmup=False, keepalive_secs=0)
    with TestClient(app) as client:
        r = client.post("/v1/audio/speech",
                        json={"input": "Hi there. How are you?", "response_format": "pcm"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("audio/pcm")
    assert model.calls == ["Hi there.", "How are you?"]
    assert len(r.content) == (len("Hi there.") + len("How are you?")) * 10 * 2


def test_pcm_stream_yields_first_chunk_before_synthesizing_the_rest():
    engine, model, _ = make_engine()
    gen = kss.pcm_chunks(engine, ["One.", "Two."], "af_heart", 1.0)

    async def first():
        return await gen.__anext__()

    import asyncio
    pcm = asyncio.run(first())
    assert len(pcm) == len("One.") * 10 * 2
    assert model.calls == ["One."]


def test_wav_response_is_a_single_sized_wav():
    engine, _, _ = make_engine()
    with TestClient(kss.create_app(engine, warmup=False, keepalive_secs=0)) as client:
        r = client.post("/v1/audio/speech", json={"input": "Hi there. Bye."})
    body = r.content
    assert body[:4] == b"RIFF" and body[8:12] == b"WAVE"
    data_size = struct.unpack("<I", body[40:44])[0]
    assert data_size == (len("Hi there.") + len("Bye.")) * 10 * 2
    assert len(body) == 44 + data_size
