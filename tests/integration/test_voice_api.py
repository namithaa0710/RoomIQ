import io
import wave

def audio():
    b=io.BytesIO()
    with wave.open(b,"wb") as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(b"\x00\x00"*16000)
    return b.getvalue()


def test_voice_routes_default_off(client):
    state=client.get("/api/v1/voice/status").json()
    assert not any(state[k] for k in ("groq","polly","gemini","archive"))
    assert "ta" in state["languages"] and "bn" in state["languages"]
    p=client.post("/api/v1/voice/transcribe",files={"file":("speech.wav",audio(),"audio/wav")})
    assert p.status_code==403
    p=client.post("/api/v1/voice/transcribe",files={"file":("speech.wav",audio(),"audio/wav")},
                  data={"consent":"true","allow_live":"true"})
    assert p.status_code==503
    p=client.post("/api/v1/voice/synthesize",json={"text":"வணக்கம்","language":"ta","provider":"browser"})
    assert p.status_code==200 and p.json()["use_browser_fallback"]
    p=client.post("/api/v1/voice/archive",data={"text":"hello","language":"en","consent":"true"})
    assert p.status_code==503


def test_voice_rejects_untrusted_origin_and_public_unauthenticated(client,test_settings):
    from app.main import create_app
    from fastapi.testclient import TestClient
    r=client.post("/api/v1/voice/synthesize",headers={"Origin":"https://untrusted.invalid"},json={"text":"hello"})
    assert r.status_code==403
    with TestClient(create_app(test_settings.model_copy(update={"roomiq_env":"production"}))) as public:
        r=public.post("/api/v1/voice/synthesize",json={"text":"hello"})
        assert r.status_code==401


def test_saved_room_spatial_uses_bundled_artifact(client):
    r=client.get("/api/v1/editor/examples/bed_room/spatial")
    assert r.status_code==200
    assert "region_details" in r.json()
    assert client.get("/api/v1/editor/examples/unknown/spatial").status_code==404
