"""local_live_check (#10): probe Hermes Local Live the way somora will use it."""
import json

import httpx
import pytest

from cascade import local_live_check as llc

BASE = "http://localhost:9119/api/plugins/conduit_push/local-live"


def fake_hermes(key="k1", available=True, sse_chunks=("Hel", "lo.")):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, request.headers.get("authorization")))
        path = request.url.path
        if path.endswith("/local-live/status"):
            return httpx.Response(200, json={"ok": True, "available": available,
                                             "reason": "" if available else "no speech server",
                                             "in_call": False})
        if request.headers.get("authorization") != f"Bearer {key}":
            return httpx.Response(401, json={"error": {"message": "bad key"}})
        if path.endswith("/v1/models"):
            return httpx.Response(200, json={"object": "list", "data": [{"id": "conduit"}]})
        if path.endswith("/v1/chat/completions"):
            body = json.loads(request.content)
            assert body["stream"] is True
            lines = [f"data: {json.dumps({'choices': [{'delta': {'content': c}}]})}\n\n"
                     for c in sse_chunks]
            return httpx.Response(200, text="".join(lines) + "data: [DONE]\n\n",
                                  headers={"content-type": "text/event-stream"})
        return httpx.Response(404)

    return httpx.MockTransport(handler), seen


def run(transport, key="k1", prompt="Say hello."):
    with httpx.Client(transport=transport) as client:
        return llc.check(client, BASE, key, prompt)


def test_model_base_url_is_the_v1_path():
    assert llc.model_base_url(BASE + "/") == BASE + "/v1"


def test_happy_path_reports_models_and_streamed_reply():
    transport, seen = fake_hermes()
    r = run(transport)
    assert r.ok
    assert r.available
    assert r.models == ["conduit"]
    assert r.reply == "Hello."
    assert r.first_token_ms is not None
    # status needs no key; the two /v1 routes carry it
    assert seen[0] == ("GET", "/api/plugins/conduit_push/local-live/status", None)
    assert all(auth == "Bearer k1" for _, p, auth in seen if "/v1/" in p)


def test_unavailable_status_is_reported_and_stops_before_any_turn():
    transport, seen = fake_hermes(available=False)
    r = run(transport)
    assert not r.ok
    assert "no speech server" in r.problems[0]
    assert [p for _, p, _ in seen] == ["/api/plugins/conduit_push/local-live/status"]


def test_bad_key_is_reported_not_raised():
    transport, _ = fake_hermes(key="right")
    r = run(transport, key="wrong")
    assert not r.ok
    assert any("401" in p for p in r.problems)


def test_report_never_prints_the_key():
    transport, _ = fake_hermes(key="secret-key-123")
    r = run(transport, key="secret-key-123")
    assert "secret-key-123" not in llc.format_report(r)


@pytest.mark.parametrize("missing", ["NOVA_LOCAL_LIVE_URL", "NOVA_LOCAL_LIVE_KEY"])
def test_main_requires_env(monkeypatch, missing):
    monkeypatch.setenv("NOVA_LOCAL_LIVE_URL", BASE)
    monkeypatch.setenv("NOVA_LOCAL_LIVE_KEY", "k")
    monkeypatch.delenv(missing)
    assert llc.main([]) == 2


def test_example_settings_have_a_hermes_profile_on_localhost():
    from pathlib import Path
    settings = json.loads((Path(llc.__file__).parent / "rtv.settings.example.json").read_text())
    llm = settings["profiles"]["llm"]["hermes-local-live"]
    assert llm["base_url"].startswith("http://localhost")
    assert llm["base_url"].endswith("/api/plugins/conduit_push/local-live/v1")
    assert llm["api_key"] == ""
    conv = settings["conversation_profiles"]["hermes"]["spec"]
    assert conv["llm_profile"] == "hermes-local-live"
    assert conv["tts_profile"] == "kokoro-local"
