"""Barge-in: start a question, wait for the answer audio, then barge in with
new speech mid-answer and observe whether audio deltas stop (cancellation).
"""
import asyncio
import base64
import json
import os
import time
import wave

import websockets

TOKEN = os.environ["NOVA_RTV_TOKEN"]


def load_pcm24(path):
    with wave.open(path) as w:
        rate = w.getframerate()
        frames = w.readframes(w.getnframes())
    import audioop
    if rate != 24000:
        frames, _ = audioop.ratecv(frames, 2, 1, 1, rate, 24000)[:2]
    return frames


async def stream_speech(ws, pcm):
    chunk = 2400
    for i in range(0, len(pcm), chunk):
        await ws.send(json.dumps({
            "type": "input_audio_buffer.append",
            "audio": base64.b64encode(pcm[i:i + chunk]).decode(),
        }))
        await asyncio.sleep(0.09)
    for _ in range(10):
        await ws.send(json.dumps({
            "type": "input_audio_buffer.append",
            "audio": base64.b64encode(b"\x00\x00" * chunk).decode(),
        }))
        await asyncio.sleep(0.09)


async def main(qwav, bargewav):
    pcm_q, pcm_b = load_pcm24(qwav), load_pcm24(bargewav)
    n_audio_delta_after_barge = 0
    barge_sent = False
    t0 = None

    async with websockets.connect(
        "ws://127.0.0.1:10312/v1/realtime",
        additional_headers={"Authorization": f"Bearer {TOKEN}"},
        subprotocols=["realtime"],
    ) as ws:
        await ws.recv()

        async def run():
            await stream_speech(ws, pcm_q)

        send_task = asyncio.create_task(run())
        start = time.perf_counter()
        while time.perf_counter() - start < 45:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=45)
            except (asyncio.TimeoutError, websockets.ConnectionClosed):
                break
            ev = json.loads(raw)
            et = ev["type"]
            if et == "response.output_audio.delta" and not barge_sent:
                # first answer audio: launch the barge-in utterance
                barge_sent = True
                send_task = asyncio.create_task(stream_speech(ws, pcm_b))
                print("BARGE-IN speech sent now")
            elif et == "response.output_audio.delta" and barge_sent:
                n_audio_delta_after_barge += 1
            elif et in ("response.output_audio.done", "response.output_audio_transcript.done"):
                print(et)
                if barge_sent:
                    break
            elif et == "response.done":
                print("response.done")
                break
        await send_task
    print(f"audio deltas after barge-in: {n_audio_delta_after_barge}")


asyncio.run(main("/tmp/speech.wav", "/tmp/barge.wav"))
