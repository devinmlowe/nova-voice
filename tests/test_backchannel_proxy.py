"""Backchannel sidecar proxy (#7): relays Realtime WS traffic, injects fillers."""
import asyncio
import base64
import json

import numpy as np
import websockets

from cascade import backchannel_proxy as bp
from cascade.backchannel import BackchannelPolicy

RATE = 24000


def pcm(secs, amplitude):
    n = int(secs * RATE)
    return (np.full(n, amplitude, dtype="<i2")).tobytes()


def append(pcm_bytes):
    return json.dumps({"type": "input_audio_buffer.append",
                       "audio": base64.b64encode(pcm_bytes).decode()})


def session(fillers=(b"\x01\x00" * 240,), **kw):
    policy = BackchannelPolicy(min_speech_secs=2.0, gap_secs=0.24, end_of_turn_secs=0.42,
                               cooldown_secs=4.0, max_per_turn=2)
    return bp.BackchannelSession(policy, list(fillers), **kw)


# --- frame-level speech flags --------------------------------------------------

def test_speech_flags_per_20ms_frame():
    flags = bp.speech_flags(pcm(0.04, 2000) + pcm(0.02, 10), threshold_rms=350)
    assert flags == [True, True, False]


def test_speech_flags_ignore_trailing_partial_frame():
    assert bp.speech_flags(pcm(0.03, 2000), threshold_rms=350) == [True]


# --- session: decides on audio time, emits filler events -----------------------

def test_filler_event_after_speech_then_pause():
    s = session()
    out = s.on_client_message(append(pcm(2.5, 2000)))
    assert out == []
    out = s.on_client_message(append(pcm(0.3, 0)))
    assert len(out) == 1
    ev = json.loads(out[0])
    assert ev["type"] == "nova.backchannel"
    assert base64.b64decode(ev["audio"]) == b"\x01\x00" * 240


def test_delta_mode_sends_output_audio_delta():
    s = session(event_mode="delta")
    s.on_client_message(append(pcm(2.5, 2000)))
    ev = json.loads(s.on_client_message(append(pcm(0.3, 0)))[0])
    assert ev["type"] == "response.output_audio.delta"
    assert ev["response_id"] == "backchannel"


def test_no_filler_while_assistant_speaks():
    s = session()
    s.on_upstream_message(json.dumps({"type": "response.created"}))
    s.on_client_message(append(pcm(2.5, 2000)))
    assert s.on_client_message(append(pcm(0.3, 0))) == []
    s.on_upstream_message(json.dumps({"type": "response.done"}))
    s.on_client_message(append(pcm(2.5, 2000)))
    assert len(s.on_client_message(append(pcm(0.3, 0)))) == 1


def test_fillers_rotate():
    s = session(fillers=(b"\x01\x00", b"\x02\x00"))
    s.policy.cooldown_secs = 0
    got = []
    for _ in range(2):
        s.on_client_message(append(pcm(2.5, 2000)))
        got += [json.loads(m)["audio"] for m in s.on_client_message(append(pcm(0.3, 0)))]
    assert len(set(got)) == 2


def test_no_fillers_means_disabled():
    s = session(fillers=())
    s.on_client_message(append(pcm(2.5, 2000)))
    assert s.on_client_message(append(pcm(0.3, 0))) == []


def test_non_audio_and_bad_messages_pass_without_effect():
    s = session()
    assert s.on_client_message(json.dumps({"type": "session.update"})) == []
    assert s.on_client_message("not json") == []
    assert s.on_client_message(b"\x00\x01") == []


# --- end to end over real sockets: transparent relay + injection ---------------

def test_proxy_relays_both_ways_and_injects_filler():
    async def scenario():
        upstream_got = []
        seen_headers = {}

        async def fake_upstream(ws):
            seen_headers["auth"] = ws.request.headers.get("Authorization")
            seen_headers["proto"] = ws.request.headers.get("Sec-WebSocket-Protocol")
            await ws.send(json.dumps({"type": "session.created"}))
            async for msg in ws:
                upstream_got.append(json.loads(msg)["type"])

        async with websockets.serve(fake_upstream, "127.0.0.1", 0) as up:
            up_port = up.sockets[0].getsockname()[1]
            handler = bp.make_handler(f"ws://127.0.0.1:{up_port}/v1/realtime",
                                      lambda: session())
            async with bp.serve(handler, "127.0.0.1", 0) as px:
                px_port = px.sockets[0].getsockname()[1]
                async with websockets.connect(
                    f"ws://127.0.0.1:{px_port}/v1/realtime",
                    additional_headers={"Authorization": "Bearer t"},
                    subprotocols=["realtime"],
                ) as client:
                    assert client.subprotocol == "realtime"
                    assert json.loads(await client.recv())["type"] == "session.created"
                    await client.send(append(pcm(2.5, 2000)))
                    await client.send(append(pcm(0.3, 0)))
                    ev = json.loads(await asyncio.wait_for(client.recv(), 2))
                    assert ev["type"] == "nova.backchannel"
                    await asyncio.sleep(0.05)
        return upstream_got, seen_headers

    got, headers = asyncio.run(scenario())
    assert got == ["input_audio_buffer.append", "input_audio_buffer.append"]
    assert headers["auth"] == "Bearer t"
    assert headers["proto"] == "realtime"


def test_load_fillers_reads_24k_mono_wavs(tmp_path):
    import wave
    with wave.open(str(tmp_path / "mm-hmm.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"\x05\x00" * 100)
    with wave.open(str(tmp_path / "wrong-rate.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x05\x00" * 100)
    assert bp.load_fillers(tmp_path) == [b"\x05\x00" * 100]


def test_load_fillers_missing_dir_is_empty(tmp_path):
    assert bp.load_fillers(tmp_path / "nope") == []
