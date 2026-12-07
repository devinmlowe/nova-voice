"""Realtime-protocol round trip through the local cascade.

Drives ws://127.0.0.1:<port>/v1/realtime with OpenAI Realtime events, feeds a
pre-recorded spoken question (24 kHz PCM16 mono, chunked like a live mic), and
measures:
  TTFA  - speech_stopped -> first response.output_audio.delta
  e2e   - first input audio append -> first audio delta
plus STT/LLM/TTS internals when the server reports them in logs (read offline).

Usage: .venv/bin/python roundtrip_test.py --wav speech.wav [--port 10312]
"""
import argparse
import asyncio
import base64
import os
import json
import time
import wave

import websockets

URL = "ws://127.0.0.1:10312/v1/realtime"
TOKEN = os.environ["NOVA_RTV_TOKEN"]


def load_pcm24(path):
    with wave.open(path) as w:
        rate = w.getframerate()
        frames = w.readframes(w.getnframes())
    import audioop
    if rate != 24000:
        frames, _ = audioop.ratecv(frames, 2, 1, 1, rate, 24000)[:2]
    return frames


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--wav", required=True)
    p.add_argument("--port", type=int, default=10312)
    a = p.parse_args()
    url = URL.replace(":10312", f":{a.port}")
    pcm = load_pcm24(a.wav)
    chunk = 2400  # 100 ms frames
    events = []
    t_start = None
    t_speech_stopped = None
    t_first_delta = None
    transcript = []

    async with websockets.connect(
        url,
        additional_headers={"Authorization": f"Bearer {TOKEN}"},
        subprotocols=["realtime"],
    ) as ws:
        hello = await ws.recv()
        print("session:", json.loads(hello)["type"])

        async def sender():
            nonlocal t_start
            await asyncio.sleep(0.2)
            for i in range(0, len(pcm), chunk):
                if t_start is None:
                    t_start = time.perf_counter()
                await ws.send(json.dumps({
                    "type": "input_audio_buffer.append",
                    "audio": base64.b64encode(pcm[i:i + chunk]).decode(),
                }))
                await asyncio.sleep(0.09)  # near-realtime pace
            for _ in range(12):  # 1.2 s trailing silence to settle the VAD
                await ws.send(json.dumps({
                    "type": "input_audio_buffer.append",
                    "audio": base64.b64encode(b"\x00\x00" * chunk).decode(),
                }))
                await asyncio.sleep(0.09)

        send_task = asyncio.create_task(sender())
        while True:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=60)
            except (asyncio.TimeoutError, websockets.ConnectionClosed):
                break
            ev = json.loads(raw)
            et = ev["type"]
            events.append(et)
            now = time.perf_counter()
            if et == "input_audio_buffer.speech_started":
                print(f"speech_started at +{(now - t_start) * 1000:.0f}ms" if t_start else "speech_started")
            elif et == "input_audio_buffer.speech_stopped":
                t_speech_stopped = now
                print(f"speech_stopped at +{(now - t_start) * 1000:.0f}ms")
            elif et == "conversation.item.input_audio_transcription.completed":
                print("STT:", ev.get("transcript", ""))
            elif et == "response.output_audio_transcript.delta":
                transcript.append(ev.get("delta", ""))
            elif et == "response.output_audio.delta" and t_first_delta is None:
                t_first_delta = now
                print(f"first audio delta at +{(now - t_start) * 1000:.0f}ms from speech start")
                if t_speech_stopped:
                    print(f"TTFA (speech_stopped -> first audio): {(t_first_delta - t_speech_stopped) * 1000:.0f}ms")
            elif et == "response.done":
                print("response.done; transcript:", "".join(transcript))
                break
            elif et == "error":
                print("ERROR:", ev)
                break
        send_task.cancel()

    print("events:", ",".join(events))


asyncio.run(main())
