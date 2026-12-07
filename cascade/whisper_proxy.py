"""STT proxy: OpenAI-style /v1/audio/transcriptions -> whisper.cpp /inference."""
import time
import httpx
from fastapi import FastAPI, Request, Response

app = FastAPI()
UPSTREAM = "http://127.0.0.1:10301"


@app.post("/v1/audio/transcriptions")
async def transcriptions(request: Request):
    t0 = time.time()
    form = await request.form()
    body = {"file": (form["file"].filename or "a.wav", await form["file"].read(),
                     form["file"].content_type)}
    data = {}
    if "model" in form:
        data["model"] = form["model"]
    if "language" in form:
        data["language"] = form["language"]
    r = await httpx.AsyncClient().post(f"{UPSTREAM}/inference", files=body, data=data)
    ms = round((time.time() - t0) * 1000)
    print(f"stt: {ms}ms -> {r.text[:80]}", flush=True)
    return Response(r.content, r.status_code, media_type="application/json")


@app.get("/v1/models")
def models():
    return {"data": [{"id": "whisper-1", "object": "model"}]}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=10311, log_level="warning")
