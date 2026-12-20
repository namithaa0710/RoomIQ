"""Production contracts, using the bundled bedroom reference and mocked providers."""
import base64
import json
import uuid
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.api import design_agent_routes as route, routes, studio_routes as studio
from app.core.cache import LocalArtifactCache, cache_owner
from app.core.quota import QuotaLedger
from app.editor.flux import FluxFailure, png
from app.main import create_app
from app.schemas.scene import SegmentationResponse
from app.shopping.replacement import scene_from
from app.voice.design_agent import Decision, Edit, decide, evidence
from tests.integration.test_studio import register

ROOT=Path(__file__).resolve().parents[2]
PHOTO=(ROOT/"room_test_images/bed_room.jpeg").read_bytes()
SCENE=scene_from((ROOT/"test_results/phase_1b/bed_room_dynamic_result.json").read_bytes())
API="/api/v1"


def production_settings(settings):
    return settings.model_copy(update={"roomiq_env":"production","roomiq_studio_auth":"cognito",
        "roomiq_studio_aws_verified":True,"aws_cognito_app_client_id":"client","aws_cognito_user_pool_id":"pool",
        "aws_s3_bucket":"bucket","aws_dynamodb_table":"table"})


def test_only_verified_scenes_and_public_studio_routes(test_settings,monkeypatch):
    monkeypatch.setattr("app.main.authenticate",lambda s,token:token if token in {"alice","bob"} else None)
    monkeypatch.setattr(routes,"dynamic_segment",AsyncMock(return_value=SegmentationResponse(scene=SCENE)))
    with TestClient(create_app(production_settings(test_settings))) as client:
        headers={"Authorization":"Bearer alice"}
        assert client.get(API+"/editor/examples").status_code==401
        assert client.get(API+"/editor/removal/status",headers=headers).status_code==404
        assert client.get(API+"/studio/weather",headers=headers).status_code==404
        assert client.get("/docs").status_code==404
        assert client.get("/",headers=headers).status_code==200
        upload={"file":("bedroom.jpg",PHOTO,"image/jpeg")}
        analysis={"auto_discover":"true","gemini_consent":"true"}
        assert client.post(API+"/perception/segment",headers=headers,files=upload).status_code==400
        assert client.post(API+"/perception/segment",headers={**headers,"Origin":"https://untrusted.example"},data=analysis,files=upload).status_code==403
        result=client.post(API+"/perception/segment",headers=headers,data=analysis,files=upload)
        assert result.status_code==200,result.text
        files={**upload,"scene_file":("scene.json",result.content,"application/json")}
        assert client.post(API+"/editor/prepare",headers=headers,files=files).status_code==200
        assert client.post(API+"/editor/prepare",headers={"Authorization":"Bearer bob"},files=files).status_code==400
        forged=result.json()
        forged["scene"]["objects"][0]["category"]="forged object"
        files["scene_file"]=("scene.json",json.dumps(forged),"application/json")
        assert client.post(API+"/editor/prepare",headers=headers,files=files).status_code==400
        assert client.post(API+"/voice/designer/chat",headers=headers,files=files,data={"consent":"true","text":"Change it"}).status_code==409


def test_duplicate_turn_and_failed_render_are_recoverable(client,monkeypatch):
    proposal=Decision(action="plan",reply="Remove the left vase.",edits=[Edit(target_id="obj-vase-4",action="remove")],ready=True)
    model=AsyncMock(return_value=(proposal,1))
    monkeypatch.setattr(route,"decide",model)
    first={"example_id":"bed_room","event":"message","text":"Remove the vase on the left",
           "consent":"true","request_id":uuid.uuid4().hex}
    r=client.post(API+"/voice/designer/chat",data=first)
    assert r.status_code==200,r.text
    ready=r.json()
    assert ready["stage"]=="review"
    duplicate=client.post(API+"/voice/designer/chat",data=first).json()
    assert duplicate["session_id"]==ready["session_id"] and duplicate["revision"]==ready["revision"]
    assert model.await_count==1
    calls=[]
    async def mock_render(s,c,l,prepared,seed,live,consent):
        calls.append(seed)
        if len(calls)==1:raise FluxFailure("Temporary image outage.")
        base,mask,*_=prepared
        generated=Image.new("RGB",base.size,"magenta")
        return {"output_mime":"image/png","output_base64":base64.b64encode(png(generated)).decode()}
    monkeypatch.setattr(route,"render_flux",mock_render)
    action={"example_id":"bed_room","event":"render","consent":"true","session_id":ready["session_id"],
            "revision":ready["revision"],"request_id":uuid.uuid4().hex}
    failed=client.post(API+"/voice/designer/chat",data=action).json()
    assert failed["stage"]=="review" and failed["result"] is None
    assert client.post(API+"/voice/designer/chat",data=action).json()["revision"]==failed["revision"]
    assert len(calls)==1
    action.update(revision=failed["revision"],request_id=uuid.uuid4().hex)
    completed=client.post(API+"/voice/designer/chat",data=action).json()
    assert completed["stage"]=="done" and len(calls)==2 and calls[0]!=calls[1]
    assert completed["result"]["strict_preservation_pass"]
    assert completed["result"]["outside_mask_changed_fraction"]==0.0


def test_cache_isolation_and_atomic_writes(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    cache=LocalArtifactCache(tmp_path)
    token=cache_owner.set("alice")
    try:cache.set("voice","hash",{"text":"private"})
    finally:cache_owner.reset(token)
    token=cache_owner.set("bob")
    try:assert cache.get("voice","hash") is None
    finally:cache_owner.reset(token)
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda i:cache.set("data","key",{"value":i,"body":"a"*5000}),range(30)))
    assert cache.get("data","key")["body"]=="a"*5000


@pytest.mark.asyncio
async def test_reasoning_falls_back_to_verified_gemini(test_settings):
    s=test_settings.model_copy(update={"roomiq_unlimited_usage":True,"groq_api_key":"mock",
        "roomiq_groq_free_tier_verified":True,"roomiq_groq_zdr_verified":True,
        "gemini_api_key":"mock","roomiq_gemini_free_tier_verified":True,"gemini_reasoning_model":"mock-gemini"})
    cache=LocalArtifactCache(s.roomiq_cache_dir);ledger=QuotaLedger(s.roomiq_quota_ledger_path,unlimited_usage=True)
    _,inventory=evidence(SCENE);calls=[]
    def groq(request):
        calls.append("groq");return httpx.Response(429,json={})
    def gemini(request):
        calls.append("gemini")
        return httpx.Response(200,json={"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":Decision(action="discuss",reply="Try a warm neutral palette.").model_dump_json()}]}}],"usageMetadata":{"totalTokenCount":50}})
    async with httpx.AsyncClient(transport=httpx.MockTransport(groq)) as first,httpx.AsyncClient(transport=httpx.MockTransport(gemini)) as second:
        result,n=await decide(s,cache,ledger,SCENE,inventory,{"history":[{"role":"user","text":"Suggest a theme"}],"plan":[]},"en",True,True,first,second)
    assert calls==["groq","gemini"] and result.action=="discuss" and n==1
    assert ledger.get_state().providers["groq_qwen"].requests_today==1
    assert ledger.get_state().providers["gemini_reasoning"].requests_today==1


def test_save_conflict_cannot_overwrite_another_tab(client,monkeypatch):
    headers=register(client,"owner@example.test",monkeypatch)
    monkeypatch.setattr(route,"decide",AsyncMock(return_value=(Decision(action="discuss",reply="Try a warm theme."),0)))
    st=client.post(API+"/voice/designer/chat",headers=headers,data={"example_id":"bed_room","event":"message","text":"Any ideas?","consent":"true"}).json()
    did=uuid.uuid4().hex
    form={"example_id":"bed_room","session_id":st["session_id"],"revision":st["revision"]}
    assert client.post(API+"/studio/designs/"+did,headers=headers,data=form).status_code==200
    saved=client.get(API+"/studio/designs/"+did,headers=headers).json()
    files={"file":("bedroom.jpg",PHOTO,"image/jpeg"),"scene_file":("scene.json",json.dumps(saved["current"]["scene"]),"application/json")}
    a=client.post(API+"/studio/designs/"+did+"/resume",headers=headers,files=files).json()
    b=client.post(API+"/studio/designs/"+did+"/resume",headers=headers,files=files).json()
    def write(state,design,copy=False):
        return client.post(API+"/studio/designs/"+design,headers=headers,files=files,
                           data={"session_id":state["session_id"],"revision":state["revision"],"save_as_copy":str(copy).lower()})
    assert write(a,did).status_code==200
    assert write(b,did).status_code==409
    copy=uuid.uuid4().hex
    assert write(b,copy,True).status_code==200
    assert len(client.get(API+"/studio/designs",headers=headers).json())==2

@pytest.mark.asyncio
async def test_gemini_wave_audio_is_accepted(test_settings):
    from app.voice.service import VoiceService,pcm_wav
    from app.schemas.voice import SpeechSynthesisRequest
    s=test_settings.model_copy(update={"roomiq_unlimited_usage":True,"gemini_api_key":"mock","roomiq_tts_free_verified":True})
    wav=pcm_wav(b"\x00\x00"*240,24000)
    def handler(request):
        assert json.loads(request.content)["contents"][0]["parts"][0]["text"]=="Sample room"
        return httpx.Response(200,json={"candidates":[{"content":{"parts":[{"inlineData":{"mimeType":"audio/wav","data":base64.b64encode(wav).decode()}}]}}]})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        result=await VoiceService(s,LocalArtifactCache(s.roomiq_cache_dir),QuotaLedger(s.roomiq_quota_ledger_path),http=http).synthesize(SpeechSynthesisRequest(text="Sample room",provider="gemini",consent=True,allow_live=True))
    assert result.mime_type=="audio/wav" and base64.b64decode(result.audio_base64)==wav

def test_unconfigured_email_has_no_developer_inbox_fallback(test_settings):
    settings=test_settings.model_copy(update={"roomiq_env":"development","smtp_username":"","smtp_password":""})
    with TestClient(create_app(settings)) as c:
        assert not c.get(API+"/studio/config").json()["email_ready"]
        r=c.post(API+"/studio/auth/register",json={"email":"local@example.test","name":"Local User","password":"RoomIQ-test-123","confirm_password":"RoomIQ-test-123"})
        assert r.status_code==503
        assert not (settings.roomiq_cache_dir/"studio_private"/"developer_inbox.txt").exists()
        assert studio.find_account(settings,"local@example.test") is None


def test_auth_validation_does_not_echo_secrets(client):
    r=client.post(API+"/studio/auth/verify_otp",json={"email":"x@example.test","code":"123456789","password":"private-password"})
    assert r.status_code==400
    assert "123456789" not in r.text and "private-password" not in r.text
