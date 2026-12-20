"""Opt-in single speech request and cache replay. Default: offline status only."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from fastapi.testclient import TestClient
from app.main import create_app
from app.schemas.languages import LANGUAGE_NAMES


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--provider", choices=["groq", "polly", "gemini", "browser"], default="browser")
    p.add_argument("--language", choices=list(LANGUAGE_NAMES), default="en")
    p.add_argument("--audio", type=Path, help="Mono 16-bit 16 kHz WAV, 0.1–30 s")
    p.add_argument("--text", default="RoomIQ")
    p.add_argument("--live", action="store_true")
    p.add_argument("--consent", action="store_true")
    args = p.parse_args()
    if args.live and not args.consent:
        p.error("--live requires explicit --consent")
    if args.provider == "groq" and not args.audio:
        p.error("Groq requires --audio path to a PCM WAV file.")
    with TestClient(create_app()) as client:
        status = client.get("/api/v1/voice/status")
        print("Voice status:", status.json())
        def call(live):
            if args.provider == "groq":
                with args.audio.open("rb") as file:
                    return client.post("/api/v1/voice/transcribe",files={"file":("speech.wav",file,"audio/wav")},
                        data={"language":args.language,"consent":str(args.consent).lower(),"allow_live":str(live).lower()})
            return client.post("/api/v1/voice/synthesize", json={"text":args.text, "language":args.language,
                        "provider":args.provider,"consent":args.consent,"allow_live":live})
        r=call(args.live)
        print("HTTP:",r.status_code)
        if not r.is_success:
            print("Blocked or failed; stopped without retry.")
            return 1
        data=r.json()
        print({k:data.get(k) for k in ("provider_used","model_used","requests","cache_hit","use_browser_fallback")})
        if args.provider=="browser":
            return 0
        replay=call(False)
        assert replay.is_success and replay.json()["cache_hit"] and replay.json()["requests"]==0
        assert replay.json().get("text")==data.get("text")
        assert replay.json().get("audio_base64")==data.get("audio_base64")
        print("Zero-call cache replay: passed")
        return 0

if __name__=="__main__":
    raise SystemExit(main())
