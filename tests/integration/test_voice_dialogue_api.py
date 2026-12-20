"""No live providers: assert the actual multi-turn room and product gates."""
import base64
from types import SimpleNamespace
from unittest.mock import AsyncMock,Mock
import pytest
from PIL import Image
from app.editor.removal import encode_png
from app.api import voice_edit_routes as routes

def send(client,state=None,text="",event="message",room="bed_room",status=200,**extra):
    data={"example_id":room,"event":event,"text":text,**extra}
    if state:data.update(session_id=state["session_id"],revision=state["revision"])
    r=client.post("/api/v1/voice/edit/chat",data=data)
    assert r.status_code==status,r.text
    return r.json()

def first_plan(client):
    d=send(client,text="replace the vase with a lamp")
    assert d["stage"]=="target" and len(d["options"])>1
    d=send(client,d,"the one in the left corner")
    assert d["stage"]=="replacement" and d["anchor"]=="obj-vase-4"
    assert set(d["preview"]["option"]["selected_ids"])=={"obj-vase-4","obj-houseplant-2"}
    d=send(client,d,"floor lamp")
    assert d["stage"]=="style"
    d=send(client,d,"modern")
    assert d["stage"]=="features"
    d=send(client,d,"black")
    assert d["stage"]=="budget"
    d=send(client,d,"2000")
    assert d["stage"]=="review" and d["intent"]["budget"]==2000
    assert d["preview"]["requirement"]["category"]=="floor lamp"
    assert set(d["intent"]["attributes"])=={"modern","black"}
    return d

def test_conversation_asks_and_remembers(client,monkeypatch):
    catalog=Mock(side_effect=AssertionError("No search during dialogue"))
    monkeypatch.setattr(routes,"catalog",catalog)
    d=first_plan(client)
    assert len(d["messages"])==12
    assert catalog.call_count==0
    send(client,d,event="render",status=409)
    send(client,d,room="living_room",text="modern",status=409)
    stale={**d,"revision":d["revision"]-1}
    send(client,stale,text="modern",status=409)

def products_mock(monkeypatch):
    p={"asin":"B000000001","title":"Modern black floor lamp","price_inr":900,"url":"https://www.amazon.in/dp/B000000001","image_url":"https://m.media-amazon.com/images/I/example.jpg"}
    p2={**p,"asin":"B000000002","title":"Modern adjustable black floor lamp","price_inr":1200}
    wrong={**p,"asin":"B000000003","title":"White floor lamp"}
    costly={**p,"asin":"B000000004","price_inr":2500}
    async def search(req,allow_live):
        assert req.category=="floor lamp" and req.maximum_budget_inr==2000
        assert not allow_live
        return {"products":[p,p2,wrong,costly],"requests":0}
    cat=SimpleNamespace(search=AsyncMock(side_effect=search),select=lambda req,asin:SimpleNamespace(**p,model_dump=lambda:p),
        cache=None,s=SimpleNamespace(roomiq_catalog_image_fetch=False))
    monkeypatch.setattr(routes,"catalog",lambda _:cat)
    return cat,p

def test_confirm_search_select_render(client,monkeypatch):
    d=first_plan(client)
    cat,p=products_mock(monkeypatch)
    monkeypatch.setattr(routes,"product_image",AsyncMock(return_value=base64.b64decode(encode_png(Image.new("RGB",(100,200),"black")))))
    async def renderer(settings,cache,ledger,prepared,seed,allow_live,consent):
        base,mask,refs,prompt,key,estimate,meta=prepared
        assert len(refs)==3 and set(meta["selected_ids"])=={"obj-vase-4","obj-houseplant-2"}
        out=base.copy();out.paste((0,0,0),mask=mask)
        return {"output_base64":encode_png(out),"output_mime":"image/png"}
    mock=AsyncMock(side_effect=renderer)
    monkeypatch.setattr(routes,"render_flux",mock)
    d=send(client,d,event="search")
    assert d["stage"]=="products" and len(d["products"])==2 and cat.search.await_count==1
    send(client,d,event="render",status=409)
    send(client,d,text="B000000004",event="product",status=409)
    d=send(client,d,"cheapest")
    assert d["stage"]=="product_review" and d["selected_product"]==p["asin"]
    assert mock.await_count==0
    d=send(client,d,"confirm render")
    assert d["stage"]=="done" and mock.await_count==1 and d["result"]["product"]["asin"]==p["asin"]
    send(client,d,event="render",status=409)

def test_refinement_invalidates_products_and_approval(client,monkeypatch):
    d=first_plan(client);cat,p=products_mock(monkeypatch)
    d=send(client,d,event="search");d=send(client,d,p["asin"],event="product")
    d=send(client,d,"under 1000")
    assert d["stage"]=="review" and d["intent"]["budget"]==1000
    assert d["products"]==[] and not d["selected_product"]
    send(client,d,event="render",status=409)
    d=send(client,d,"I do not want that but something different")
    assert d["stage"]=="clarification"
    send(client,d,event="search",status=409)
    send(client,d,event="render",status=409)

def test_missing_replacement_and_skip_details(client):
    d=send(client,text="replace the vase in the left corner")
    assert d["stage"]=="replacement"
    d=send(client,d,"floor lamp")
    d=send(client,d,"no preference")
    d=send(client,d,"no preference")
    assert d["stage"]=="budget"
    d=send(client,d,"5000")
    assert d["stage"]=="review" and d["intent"]["attributes"]==[]

def test_combined_reply_and_local_budget(client):
    d=send(client,text="replace the vase in the left corner with a lamp")
    d=send(client,d,"modern black floor lamp under 2000")
    assert d["stage"]=="review" and d["intent"]["budget"]==2000

def test_multilingual_semantic_context(client,monkeypatch):
    from app.voice.intent_service import DialogueIntent
    d=send(client,text="replace the vase with a floor lamp")
    async def semantic(*args,dialogue=None,**kwargs):
        assert dialogue["intent"]["target"]=="vase"
        assert dialogue["stage"]=="target"
        return DialogueIntent(action="replace",target="vase",horizontal="left",corner=True,replacement="floor lamp"),"groq",1
    mock=AsyncMock(side_effect=semantic);monkeypatch.setattr(routes,"resolve_intent",mock)
    d=send(client,d,"இடதுபுறத்தில் உள்ள மூலையில் இருக்கும் ஒன்று",language="ta")
    assert d["stage"]=="style" and d["anchor"]=="obj-vase-4" and mock.await_count==1

@pytest.mark.asyncio
async def test_checkpoint_owner_and_gate(test_settings):
    from app.voice.dialogue_archive import save,load,partition
    from app.voice.dialogue import Conversation
    from app.voice.grounding import Intent
    from app.voice.service import VoiceError
    s=test_settings;s.roomiq_voice_aws_archive_verified=True;s.roomiq_voice_archive_limit=2;s.aws_voice_table="mock-private-table"
    st=Conversation("user-a","room-hash");st.intent=Intent(action="remove",target="vase");st.anchor="abc"
    stub=Mock()
    with pytest.raises(VoiceError):await save(s,st,False,stub)
    assert not stub.put_item.called
    key=await save(s,st,True,stub)
    item=stub.put_item.call_args.kwargs["Item"]
    assert item["pk"]["S"]==partition("user-a") and "approved" not in item["snapshot"]["S"]
    stub.get_item.return_value={"Item":item}
    result=await load(s,"user-a",key,"room-hash",True,stub)
    assert result["intent"].target=="vase"
    assert stub.get_item.call_args.kwargs["Key"]["pk"]["S"]==partition("user-a")
    with pytest.raises(VoiceError):await load(s,"user-a",key,"other-room",True,stub)

@pytest.mark.asyncio
async def test_contextual_groq_request_mock_cache(test_settings):
    import json,httpx
    from app.voice.intent_service import resolve_intent
    from app.core.cache import LocalArtifactCache
    from app.core.quota import QuotaLedger
    s=test_settings;s.groq_api_key="mock-only";s.roomiq_groq_free_tier_verified=True;s.roomiq_groq_zdr_verified=True
    s.roomiq_voice_intent_live_attempt_limit=1
    state={"intent":{"action":"replace","target":"vase","replacement":"lamp"},"stage":"target"}
    calls=[]
    def handler(r):
        body=json.loads(r.content);prompt=json.loads(body["messages"][0]["content"])
        assert prompt["prior_dialogue"]["stage"]=="target"
        assert prompt["detected_categories"]==["vase"]
        assert "obj-vase-4" not in str(body)
        calls.append(r)
        return httpx.Response(200,json={"choices":[{"finish_reason":"stop","message":{"content":json.dumps({"action":"replace","target":"vase","horizontal":"left","replacement":"lamp"})}}],"usage":{"total_tokens":100}})
    cache=LocalArtifactCache(s.roomiq_cache_dir);ledger=QuotaLedger(s.roomiq_quota_ledger_path)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as h:
        args=(s,cache,ledger,"இடது பக்கம்","ta",[{"category":"vase","id":"obj-vase-4"}],True)
        a,src,n=await resolve_intent(*args,True,h,dialogue=state)
        b,src2,n2=await resolve_intent(*args,False,h,dialogue=state)
    assert a==b and (src,n,src2,n2)==("groq",1,"cache",0) and len(calls)==1
