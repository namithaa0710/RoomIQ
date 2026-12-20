import json
from unittest.mock import AsyncMock
from pathlib import Path
import numpy as np
from PIL import Image
from app.shopping.replacement import scene_from
from app.voice.grounding import local_parse,candidates,validated_selection,requirement,Intent
from app.perception.editor import editor_index
from app.api.voice_edit_routes import quality_gate
from app.editor.removal import encode_png
import pytest

ROOT=Path(__file__).resolve().parents[2]
def bedroom():
    return scene_from((ROOT/"test_results/phase_1b/bed_room_dynamic_result.json").read_bytes())
def resolve(client,text):
    r=client.post("/api/v1/voice/edit/resolve",data={"example_id":"bed_room","instruction":text,"language":"en"})
    assert r.status_code==200,r.text
    return r.json()
def form(r,anchor,confirmed=False):
    return {"example_id":"bed_room","plan_json":json.dumps({"intent":r["intent"],"anchor":anchor,"image_sha256":r["image_sha256"],"confirmed":confirmed})}
def test_exact_voice_example(client):
    r=resolve(client,"can u change the vase in the left corner to a beautiful light lamp")
    assert r["requests"]==0
    assert [o["id"] for o in r["options"]]==["obj-vase-4"]
    assert set(r["options"][0]["selected_ids"])=={"obj-vase-4","obj-houseplant-2"}
    p=client.post("/api/v1/voice/edit/preview",data=form(r,"obj-vase-4"))
    assert p.status_code==200,p.text
    assert p.json()["requirement"]["category"]=="floor lamp"
    assert p.json()["meta"]["selected_pixels"]>24000
    assert p.json()["meta"]["preserved_overlap_pixels"]==0

def test_wrong_id_and_unconfirmed_no_calls(client,monkeypatch):
    mock=AsyncMock(side_effect=AssertionError("must not search/render"))
    monkeypatch.setattr("app.api.voice_edit_routes.render_flux",mock)
    monkeypatch.setattr("app.api.voice_edit_routes.catalog",lambda *_: pytest.fail("must not get catalog"))
    r=resolve(client,"replace the vase in the left corner with a floor lamp")
    assert client.post("/api/v1/voice/edit/search",data=form(r,"obj-vase-3",True)).status_code==409
    assert client.post("/api/v1/voice/edit/render",data=form(r,"obj-vase-4",False)).status_code==409
    assert client.post("/api/v1/voice/edit/render",data=form(r,"obj-vase-4",True)).status_code==409
    assert mock.await_count==0

def test_ambiguous_and_new_instruction(client):
    a=resolve(client,"remove the vase")
    assert len(a["options"])>1
    b=resolve(client,"remove the vase on the right")
    assert b["options"] and all(x["id"]!="obj-vase-4" for x in b["options"])
    assert client.post("/api/v1/voice/edit/preview",data=form(b,"obj-vase-4")).status_code==400
    c=resolve(client,"remove the imaginary vase at the farthest unicorn")
    assert c["options"]==[] and c["intent"]["action"]=="clarify"

def test_product_query_and_filter(client,monkeypatch):
    r=resolve(client,"replace the vase in the left corner with a black floor lamp under 1500 rupees")
    async def search(req,live):
        assert req.search_query=="black floor lamp" and req.maximum_budget_inr==1500
        assert not live
        return {"products":[{"title":"Black floor lamp","image_url":"https://example.com/1","asin":"1"},{"title":"Black vase","image_url":"https://example.com/2"},{"title":"White floor lamp","image_url":"https://example.com/3"}]}
    monkeypatch.setattr("app.api.voice_edit_routes.catalog",lambda _:type("Catalog",(),{"search":staticmethod(search)})())
    p=client.post("/api/v1/voice/edit/search",data=form(r,"obj-vase-4",True))
    assert p.status_code==200,p.text
    assert [x["title"] for x in p.json()["products"]]==["Black floor lamp"]

def test_raw_output_gate():
    base=Image.new("RGB",(100,100),(100,100,100));mask=Image.new("L",base.size)
    mask.paste(255,(0,0,20,20))
    edited=base.copy();edited.paste((200,200,200),(0,0,20,20))
    result={"output_base64":encode_png(edited)}
    assert quality_gate((base,mask),result)["voice_quality"]["outside_significant_drift"]==0
    with pytest.raises(ValueError):quality_gate((base,mask),{"output_base64":encode_png(Image.new("RGB",base.size,"white"))})
    with pytest.raises(ValueError):quality_gate((base,mask),{"output_base64":encode_png(base)})

def test_new_photo_matching_scene(client):
    p=ROOT/"room_test_images/bed_room.jpeg";j=ROOT/"test_results/phase_1b/bed_room_dynamic_result.json"
    response=client.post("/api/v1/voice/edit/resolve",data={"instruction":"remove the vase in the left corner","language":"en"},
      files={"file":(p.name,p.read_bytes(),"image/jpeg"),"scene_file":(j.name,j.read_bytes(),"application/json")})
    assert response.status_code==200,response.text
    assert response.json()["options"][0]["id"]=="obj-vase-4"

@pytest.mark.asyncio
async def test_multilingual_intent_single_call_and_cache(test_settings):
    import httpx
    from app.core.cache import LocalArtifactCache
    from app.core.quota import QuotaLedger
    from app.voice.intent_service import resolve_intent
    from app.voice.grounding import candidates
    s=test_settings
    s.groq_api_key="mock-only";s.roomiq_groq_free_tier_verified=True;s.roomiq_groq_zdr_verified=True
    s.roomiq_voice_intent_live_attempt_limit=1
    cache=LocalArtifactCache(s.roomiq_cache_dir)
    ledger=QuotaLedger(s.roomiq_quota_ledger_path)
    entries=editor_index(bedroom())["objects"]
    calls=[]
    def mocked(r):
        calls.append(r)
        body=json.loads(r.content)
        assert "obj-vase-4" not in str(body)
        assert body["response_format"]["type"]=="json_object"
        return httpx.Response(200,json={"choices":[{"finish_reason":"stop","message":{"content":json.dumps({"action":"replace","target":"vase","horizontal":"left","corner":True,"replacement":"lamp"})}}],"usage":{"total_tokens":100}})
    async with httpx.AsyncClient(transport=httpx.MockTransport(mocked)) as http:
        text="இடது மூலையில் உள்ள பூச்சாடியை விளக்காக மாற்று"
        a,src,n=await resolve_intent(s,cache,ledger,text,"ta",entries,True,True,http)
        b,src2,n2=await resolve_intent(s,cache,ledger,text,"ta",entries,True,False,http)
        assert a==b and (src,n,src2,n2)==("groq",1,"cache",0)
        assert len(calls)==1 and candidates(bedroom(),a)[0][0]["id"]=="obj-vase-4"

def test_confirmed_replacement_uses_group_and_real_reference(client,monkeypatch):
    from types import SimpleNamespace
    import base64
    from app.api import voice_edit_routes as routes
    r=resolve(client,"replace the vase in the left corner with a black floor lamp")
    picked={"asin":"B000000001","title":"Black floor lamp","price_inr":900,"url":"https://www.amazon.in/dp/B000000001","image_url":"https://example.com/product.png"}
    p=SimpleNamespace(**picked,model_dump=lambda:picked)
    def select(req,asin):
        assert req.category=="floor lamp" and asin==p.asin
        return p
    cat=SimpleNamespace(select=select,cache=None,s=SimpleNamespace(roomiq_catalog_image_fetch=False))
    monkeypatch.setattr(routes,"catalog",lambda _:cat)
    monkeypatch.setattr(routes,"product_image",AsyncMock(return_value=base64.b64decode(encode_png(Image.new("RGB",(100,200),"black")))))
    async def render(settings,cache,ledger,prepared,seed,allow_live,consent):
        base,mask,refs,prompt,key,estimate,meta=prepared
        assert len(refs)==3
        assert set(meta["selected_ids"])=={"obj-vase-4","obj-houseplant-2"}
        assert "left, lower" in prompt and "image 2" in prompt
        out=base.copy();out.paste((0,0,0),mask=mask)
        return {"output_base64":encode_png(out),"output_mime":"image/png"}
    mocked=AsyncMock(side_effect=render)
    monkeypatch.setattr(routes,"render_flux",mocked)
    f=form(r,"obj-vase-4",True);f["asin"]=p.asin
    res=client.post("/api/v1/voice/edit/render",data=f)
    assert res.status_code==200,res.text
    assert res.json()["product"]["asin"]==p.asin and res.json()["voice_quality"]["outside_significant_drift"]==0
    assert mocked.await_count==1
