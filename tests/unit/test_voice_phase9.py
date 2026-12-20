import base64
import io
import json
import wave
from unittest.mock import Mock

import httpx
import pytest

from app.core.cache import LocalArtifactCache
from app.core.quota import QuotaLedger
from app.schemas.design_intent import DesignRequest
from app.diy.models import DIYRequest
from app.schemas.voice import SpeechSynthesisRequest
from app.voice.service import VoiceService, VoiceError, wav_duration, pcm_wav
from app.voice.archive import archive
from app.reasoning.design_intent import language_system, SYSTEM


def audio(seconds=1):
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * int(16000*seconds))
    return out.getvalue()


def configured(s):
    return s.model_copy(update={
        "groq_api_key":"mock-key", "roomiq_stt_free_verified":True,
        "roomiq_groq_zdr_verified":True, "roomiq_stt_live_attempt_limit":1,
        "roomiq_stt_verified_audio_seconds":30,
        "gemini_api_key":"mock-key", "roomiq_tts_free_verified":True,
        "roomiq_tts_live_attempt_limit":1,
        "roomiq_polly_free_verified":True, "roomiq_polly_live_attempt_limit":1,
        "roomiq_polly_verified_characters":100,
    })


def service(s, http=None, polly=None):
    return VoiceService(s, LocalArtifactCache(s.roomiq_cache_dir),
                        QuotaLedger(s.roomiq_quota_ledger_path), http, polly)


@pytest.mark.parametrize("lang", ["en","hi","ta","te","kn","ml","bn","hinglish","tanglish"])
def test_shared_language_contract(lang):
    assert DesignRequest(instruction="test",budget_inr=500,language=lang).language==lang
    assert DIYRequest(budget_inr=500,language=lang).language==lang
    assert SpeechSynthesisRequest(text="test",language=lang).language==lang


def test_legacy_prompt_preserved():
    assert language_system("ta")==SYSTEM
    assert "Telugu" in language_system("te")


def test_duration_guard():
    assert wav_duration(audio())==1
    for raw in [b"invalid", audio(31), audio()[:-20]]:
        with pytest.raises(VoiceError):
            wav_duration(raw)


@pytest.mark.asyncio
async def test_stt_cache_consent_and_attempt_cap(test_settings):
    s=configured(test_settings)
    calls=[]
    def handler(req):
        calls.append(req)
        assert req.url.path.endswith("audio/transcriptions")
        assert b"verbose_json" in req.content and b'whisper-large-v3' in req.content
        return httpx.Response(200,json={"text":"விளக்கை மாற்று","language":"tamil","duration":1})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler),trust_env=False) as http:
        v=service(s,http)
        with pytest.raises(VoiceError): await v.transcribe(audio(),"ta",False,True)
        with pytest.raises(VoiceError): await v.transcribe(audio(),"ta",True,False)
        r=await v.transcribe(audio(),"ta",True,True)
        assert r.text=="விளக்கை மாற்று" and r.requests==1
        cached=await v.transcribe(audio(),"ta",True,False)
        assert cached.cache_hit and cached.requests==0
        with pytest.raises(VoiceError) as exc: await v.transcribe(audio(),"auto",True,True)
        assert exc.value.status==429
        assert len(calls)==1
        assert v.ledger.get_state().providers["groq_whisper"].audio_seconds_today==10


@pytest.mark.asyncio
async def test_stt_429_no_retry(test_settings):
    calls=[]
    def handler(req):
        calls.append(req)
        return httpx.Response(429)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler),trust_env=False) as http:
        v=service(configured(test_settings),http)
        with pytest.raises(VoiceError) as exc: await v.transcribe(audio(),"auto",True,True)
        assert exc.value.status==429 and len(calls)==1
        assert v.ledger.get_state().providers["groq_whisper"].requests_today==1


@pytest.mark.asyncio
async def test_gemini_pcm_cache(test_settings):
    calls=[]
    def handler(req):
        calls.append(req)
        assert json.loads(req.content)["generationConfig"]["responseModalities"]==["AUDIO"]
        return httpx.Response(200,json={"candidates":[{"content":{"parts":[{"inlineData":{
            "mimeType":"audio/L16;codec=pcm;rate=24000","data":base64.b64encode(b"\x00\x00"*240).decode()
        }}]}}]})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler),trust_env=False) as http:
        v=service(configured(test_settings),http)
        req=SpeechSynthesisRequest(text="తెలుగు",language="te",provider="gemini",consent=True,allow_live=True)
        result=await v.synthesize(req)
        with wave.open(io.BytesIO(base64.b64decode(result.audio_base64))) as w:
            assert w.getframerate()==24000 and w.getnframes()==240
        assert result.requests==1
        again=await v.synthesize(req.model_copy(update={"allow_live":False}))
        assert again.cache_hit and again.requests==0 and len(calls)==1


@pytest.mark.asyncio
async def test_polly_hindi_and_restrictions(test_settings):
    client=Mock()
    client.synthesize_speech.return_value={"AudioStream":io.BytesIO(b"mock-mp3")}
    v=service(configured(test_settings),polly=client)
    req=SpeechSynthesisRequest(text="नमस्ते",language="hi",provider="polly",consent=True,allow_live=True)
    with pytest.raises(VoiceError): await v.synthesize(req.model_copy(update={"language":"ta"}))
    with pytest.raises(VoiceError): await v.synthesize(req.model_copy(update={"consent":False}))
    r=await v.synthesize(req)
    assert r.provider_used=="polly" and r.requests==1
    assert client.synthesize_speech.call_args.kwargs["LanguageCode"]=="hi-IN"
    assert (await v.synthesize(req.model_copy(update={"allow_live":False}))).cache_hit
    assert client.synthesize_speech.call_count==1


@pytest.mark.asyncio
async def test_browser_fallback_without_network(test_settings):
    r=await service(test_settings).synthesize(SpeechSynthesisRequest(text="hello"))
    assert r.use_browser_fallback and r.requests==0 and r.provider_used=="browser"


@pytest.mark.asyncio
async def test_archive_private_and_bounded(test_settings):
    s=test_settings.model_copy(update={"roomiq_voice_aws_archive_verified":True,"roomiq_voice_archive_limit":1,
                                        "aws_voice_table":"voice-test","aws_voice_bucket":"test-bucket"})
    s3,dynamo=Mock(),Mock()
    with pytest.raises(VoiceError): await archive(s,"hello","en","instruction",audio(),False,s3,dynamo)
    assert not s3.called and not s3.put_object.called
    r=await archive(s,"hello","en","instruction",audio(),True,s3,dynamo)
    assert r["audio_archived"]
    assert s3.put_object.call_args.kwargs["ServerSideEncryption"]=="AES256"
    assert "ACL" not in s3.put_object.call_args.kwargs
    item=dynamo.put_item.call_args.kwargs["Item"]
    assert item["language"]["S"]=="en" and "expires_at" in item
    with pytest.raises(VoiceError): await archive(s,"hello","en","instruction",None,True,s3,dynamo)
    assert dynamo.put_item.call_count==1


@pytest.mark.asyncio
async def test_history_owner_partition_and_read_cap(test_settings):
    from app.voice.archive import history, owner_partition
    from datetime import datetime, timezone
    import time
    s=test_settings.model_copy(update={"roomiq_voice_aws_archive_verified":True,"roomiq_voice_archive_limit":1,
                                        "aws_voice_table":"voice-test","aws_voice_bucket":"test-bucket"})
    db=Mock()
    item={"record_id":{"S":"sample"},"language":{"S":"ml"},"kind":{"S":"response"},"text":{"S":"hi"},
          "created_at":{"S":datetime.now(timezone.utc).isoformat()},"expires_at":{"N":str(int(time.time())+100)}}
    db.query.return_value={"Items":[item]}
    with pytest.raises(VoiceError): await history(s,False,"person-a",db)
    out=await history(s,True,"person-a",db)
    assert out["entries"][0]["language"]=="ml"
    assert db.query.call_args.kwargs["ExpressionAttributeValues"][":owner"]["S"]==owner_partition("person-a")
    assert owner_partition("person-a")!=owner_partition("person-b")
    with pytest.raises(VoiceError): await history(s,True,"person-b",db)


@pytest.mark.asyncio
async def test_espeak_no_network_and_cache(test_settings,monkeypatch):
    from pathlib import Path
    s=test_settings.model_copy(update={"roomiq_voice_espeak_enabled":True})
    monkeypatch.setattr("app.voice.service.shutil.which",lambda _: "espeak-ng")
    calls=[]
    def fake_run(args,**kwargs):
        calls.append(args)
        Path(args[args.index("-w")+1]).write_bytes(audio())
        assert kwargs["input"]=="தமிழ்".encode()
    monkeypatch.setattr("app.voice.service.subprocess.run",fake_run)
    v=service(s)
    req=SpeechSynthesisRequest(text="தமிழ்",language="ta",provider="espeak")
    first=await v.synthesize(req)
    assert first.requests==0 and first.mime_type=="audio/wav"
    assert (await v.synthesize(req)).cache_hit and len(calls)==1
