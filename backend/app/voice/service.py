"""Bounded speech inference with cache, explicit consent and no live retries."""
import asyncio
import base64
import hashlib
import io
import json
import math
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

import httpx

from app.core.quota import QuotaExhaustedError
from app.reasoning.design_intent import LOCK
from app.schemas.languages import LANGUAGE_NAMES
from app.schemas.voice import TranscriptionResult, SpeechSynthesisResponse

GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
MAX_AUDIO = 2_000_000
MAX_SECONDS = 30
MAX_OUTPUT = 12_000_000


class VoiceError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def fingerprint(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def wav_duration(raw):
    """Accept only bounded, uncompressed mono 16-bit PCM WAV, verified from actual frames."""
    if len(raw) > MAX_AUDIO:
        raise VoiceError("Audio exceeds 2 MB. Record at most 30 seconds.")
    try:
        with wave.open(io.BytesIO(raw), "rb") as w:
            rate, frames = w.getframerate(), w.getnframes()
            if w.getnchannels() != 1 or w.getsampwidth() != 2 or rate != 16000:
                raise VoiceError("Use mono 16-bit 16 kHz PCM WAV.")
            seconds = frames / rate
            if not 0.1 <= seconds <= MAX_SECONDS or len(w.readframes(frames)) != frames * 2:
                raise VoiceError("Audio must contain 0.1–30 seconds of complete PCM data.")
            return seconds
    except (wave.Error, EOFError, OSError, ZeroDivisionError) as exc:
        raise VoiceError("Invalid WAV audio.") from exc


def reserve(settings, feature, limit, amount=0, headroom=None):
    """Persistent per-installation attempt cap, includes failed requests."""
    if getattr(settings, "roomiq_unlimited_usage", False):
        return
    folder = Path(settings.roomiq_cache_dir) / ("phase9_" + feature + "_attempts")
    folder.mkdir(parents=True, exist_ok=True)
    if headroom is not None:
        try:
            used = sum(int(json.loads(p.read_text())["amount"]) for p in folder.glob("attempt_*.lock"))
        except (OSError, ValueError, KeyError) as exc:
            raise VoiceError("Voice attempt ledger unreadable; do not delete markers.", 503) from exc
        if used + amount > headroom:
            raise VoiceError("Verified allowance exhausted.", 429)
    for index in range(1, limit + 1):
        try:
            with (folder / f"attempt_{index}.lock").open("x", encoding="utf-8") as f:
                json.dump({"amount": amount}, f)
            return
        except FileExistsError:
            continue
    raise VoiceError("Voice live attempt cap reached; use cached results.", 429)


def pcm_wav(raw, rate=24000):
    if not raw or len(raw) % 2 or len(raw) > MAX_OUTPUT or not 8000 <= rate <= 96000:
        raise VoiceError("Invalid model audio.", 502)
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(raw)
    return out.getvalue()


def aws_client(service, settings):
    import boto3
    from botocore.config import Config
    return boto3.client(service, region_name=settings.aws_region,
                        config=Config(retries={"total_max_attempts": 1}, connect_timeout=5, read_timeout=45))


def espeak_path(settings):
    return shutil.which("espeak-ng") if settings.roomiq_voice_espeak_enabled else None


def status(s):
    unlim = getattr(s, "roomiq_unlimited_usage", False)
    return {
        "groq": bool(s.groq_api_key and s.roomiq_stt_free_verified and s.roomiq_groq_zdr_verified and s.groq_enable_zdr and (unlim or (s.roomiq_stt_live_attempt_limit and s.roomiq_stt_verified_audio_seconds))),
        "gemini": bool(s.gemini_api_key and s.roomiq_tts_free_verified and (unlim or s.roomiq_tts_live_attempt_limit)),
        "polly": bool(s.roomiq_polly_free_verified and (unlim or (s.roomiq_polly_live_attempt_limit and s.roomiq_polly_verified_characters))),
        "espeak": bool(espeak_path(s)),
        "archive": bool(s.roomiq_voice_aws_archive_verified and (unlim or s.roomiq_voice_archive_limit) and s.aws_voice_table and s.aws_voice_bucket),
        "languages": LANGUAGE_NAMES,
    }


class VoiceService:
    def __init__(self, settings, cache, ledger, http=None, polly=None):
        self.s, self.cache, self.ledger, self.http, self.polly = settings, cache, ledger, http, polly

    async def post(self, url, **kwargs):
        if self.http is not None:
            return await self.http.post(url, **kwargs)
        async with httpx.AsyncClient(timeout=50, follow_redirects=False) as client:
            return await client.post(url, **kwargs)

    def check(self, provider, **kwargs):
        result = self.ledger.check_quota(provider, **kwargs)
        if not getattr(self.s, "roomiq_unlimited_usage", False) and not result.allowed:
            raise QuotaExhaustedError(provider, result.reason)

    async def transcribe(self, raw, language, consent, live):
        seconds = wav_duration(raw)
        if language != "auto" and language not in LANGUAGE_NAMES:
            raise VoiceError("Unsupported language.")
        if not consent:
            raise VoiceError("Consent to Groq audio processing is required.", 403)
        model = self.s.groq_stt_model
        key = fingerprint("stt-v1", model, language, hashlib.sha256(raw).hexdigest())
        async with LOCK:
            hit = self.cache.get("voice_stt_v1", key)
            if hit:
                self.ledger.record_usage("groq_whisper", cache_hit=True)
                return TranscriptionResult(**{**hit, "cache_hit": True, "requests": 0})
            if not live or not status(self.s)["groq"] or not self.s.roomiq_strict_free_tier_only:
                raise VoiceError("No cached transcript. Groq live speech requires verified free access, ZDR and explicit permission.", 503)
            charge = max(10, math.ceil(seconds))
            self.check("groq_whisper", estimated_audio_seconds=charge)
            reserve(self.s, "stt", self.s.roomiq_stt_live_attempt_limit, charge,
                    self.s.roomiq_stt_verified_audio_seconds)
            self.ledger.record_usage("groq_whisper", requests=1, audio_seconds=charge)
            fields = {"model": model, "response_format": "verbose_json", "temperature": "0"}
            if language not in {"auto", "tanglish", "hinglish"}:
                fields["language"] = language
            try:
                response = await self.post(GROQ_URL, headers={"Authorization": "Bearer " + self.s.groq_api_key},
                                           data=fields, files={"file": ("speech.wav", raw, "audio/wav")})
                if response.status_code == 429:
                    raise VoiceError("Groq speech rate limit; no retries.", 429)
                response.raise_for_status()
                data = response.json()
                transcript = data["text"].strip()
                detected = str(data.get("language") or language)[:40]
                if not transcript or len(transcript) > 2000:
                    raise VoiceError("No usable speech or transcript too long.", 502)
            except VoiceError:
                raise
            except Exception as exc:
                raise VoiceError("Groq speech request failed; no retries.", 502) from exc
            result = TranscriptionResult(text=transcript, detected_language=detected,
                                         duration_seconds=seconds, model_used=model, requests=1)
            self.cache.set("voice_stt_v1", key, result.model_dump())
            return result

    async def synthesize(self, req):
        s = self.s
        provider = req.provider
        available = status(s)
        if provider == "auto":
            provider = "polly" if req.language in {"en", "hi"} and available["polly"] else (
                "gemini" if available["gemini"] else ("espeak" if available["espeak"] else "browser"))
        if provider == "browser":
            return SpeechSynthesisResponse(provider_used="browser", use_browser_fallback=True,
                fallback_reason="Browser playback requires an installed matching local voice.")
        if provider == "polly" and req.language not in {"en", "hi"}:
            raise VoiceError("Polly route supports English and Hindi only.", 400)
        if provider in {"gemini", "polly"} and not req.consent:
            raise VoiceError("Consent to the selected speech provider is required.", 403)
        voice = "Aditi" if req.language == "hi" else "Raveena"
        model = {"polly": voice + "-standard", "gemini": s.gemini_tts_model, "espeak": "espeak-ng"}[provider]
        key = fingerprint("tts-v2" if provider=="gemini" else "tts-v1", provider, model, req.language, req.text)
        ledger_provider = {"polly": "aws_polly", "gemini": "gemini_tts"}.get(provider)
        async with LOCK:
            hit = self.cache.get("voice_tts_v1", key)
            if hit:
                if ledger_provider:
                    self.ledger.record_usage(ledger_provider, cache_hit=True)
                return SpeechSynthesisResponse(**{**hit, "cache_hit": True, "requests": 0})
            if not available[provider]:
                raise VoiceError("Selected speech provider not configured. Choose another explicitly.", 503)
            if ledger_provider:
                if not req.allow_live or not s.roomiq_strict_free_tier_only:
                    raise VoiceError("No cached speech. Explicit live permission required.", 503)
                if provider == "polly":
                    self.check(ledger_provider, estimated_tokens=len(req.text))
                    reserve(s, "polly", s.roomiq_polly_live_attempt_limit,
                            len(req.text), s.roomiq_polly_verified_characters)
                    self.ledger.record_usage(ledger_provider, requests=1, tokens=len(req.text))
                else:
                    self.check(ledger_provider)
                    reserve(s, "tts", s.roomiq_tts_live_attempt_limit)
                    self.ledger.record_usage(ledger_provider)
            try:
                if provider == "polly":
                    def polly_bytes():
                        client = self.polly or aws_client("polly", s)
                        response = client.synthesize_speech(Text=req.text, TextType="text", OutputFormat="mp3",
                                        Engine="standard", VoiceId=voice, LanguageCode="hi-IN" if req.language == "hi" else "en-IN")
                        stream = response["AudioStream"]
                        try:
                            return stream.read(MAX_OUTPUT+1)
                        finally:
                            stream.close()
                    raw = await asyncio.to_thread(polly_bytes)
                    mime = "audio/mpeg"
                elif provider == "gemini":
                    response = await self.post(
                        "https://generativelanguage.googleapis.com/v1beta/models/" + model + ":generateContent",
                        headers={"x-goog-api-key": s.gemini_api_key}, json={
                            "contents": [{"parts": [{"text": req.text}]}],
                            "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {
                                "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": "Kore"}}}}})
                    if response.status_code == 429:
                        raise VoiceError("Gemini speech rate limit; no retries.", 429)
                    response.raise_for_status()
                    parts = response.json()["candidates"][0]["content"]["parts"]
                    blob = next(p["inlineData"] for p in parts if "inlineData" in p)
                    mime_in = blob.get("mimeType","").lower()
                    decoded=base64.b64decode(blob["data"],validate=True)
                    if mime_in.startswith(("audio/wav","audio/x-wav","audio/wave")):
                        if len(decoded)>MAX_OUTPUT:raise VoiceError("Speech output is too large.",502)
                        with wave.open(io.BytesIO(decoded),"rb") as audio:
                            if not 8000<=audio.getframerate()<=96000 or audio.getnchannels() not in {1,2} or audio.getsampwidth()!=2 or audio.getnframes()<1:
                                raise VoiceError("Invalid model audio.",502)
                            expected=audio.getnframes()*audio.getnchannels()*audio.getsampwidth()
                            if len(audio.readframes(audio.getnframes()))!=expected:
                                raise VoiceError("Incomplete model audio.",502)
                        raw=decoded
                    elif mime_in.startswith(("audio/l16","audio/pcm")):
                        import re
                        match=re.search(r"rate=(\d+)",mime_in)
                        raw=pcm_wav(decoded,int(match.group(1)) if match else 24000)
                    else:
                        raise VoiceError("Unexpected Gemini audio format.",502)
                    mime = "audio/wav"
                else:
                    lang = {"hinglish": "hi", "tanglish": "ta"}.get(req.language, req.language)
                    def local_wav():
                        with tempfile.TemporaryDirectory(prefix="roomiq-voice-") as folder:
                            output = Path(folder) / "speech.wav"
                            subprocess.run([espeak_path(s), "-v", lang, "-w", str(output), "--stdin"],
                                           input=req.text.encode("utf-8"), capture_output=True,
                                           timeout=15, check=True)
                            if output.stat().st_size > MAX_OUTPUT:
                                raise VoiceError("Local speech output too large.", 502)
                            return output.read_bytes()
                    raw, mime = await asyncio.to_thread(local_wav), "audio/wav"
                if not raw or len(raw) > MAX_OUTPUT:
                    raise VoiceError("Missing or oversized synthesized audio.", 502)
            except VoiceError:
                raise
            except Exception as exc:
                raise VoiceError("Speech generation failed; no automatic retries or provider switches.", 502) from exc
            result = SpeechSynthesisResponse(audio_base64=base64.b64encode(raw).decode(),
                    mime_type=mime, model_used=model, provider_used=provider, requests=int(bool(ledger_provider)))
            self.cache.set("voice_tts_v1", key, result.model_dump())
            return result
