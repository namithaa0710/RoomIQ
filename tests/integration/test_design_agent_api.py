"""Regression for actual scene IDs and model-led conversation; all provider calls mocked."""
import base64
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock,Mock
import httpx
import pytest
from PIL import Image
from app.voice.design_agent import Decision,Edit,decide,evidence,check_edits
from app.api import design_agent_routes as route
from app.editor.removal import encode_png
from app.shopping.replacement import scene_from
from pathlib import Path
from app.core.cache import LocalArtifactCache
from app.core.quota import QuotaLedger

def call(client,st=None,text="",event="message",room="study_room",**extra):
    data={"example_id":room,"event":event,"text":text,"consent":"true","allow_live":"false",**extra}
    if st:data.update(session_id=st["session_id"],revision=st["revision"])
    return client.post("/api/v1/voice/designer/chat",data=data)

def get(client,*args,**kw):
    r=call(client,*args,**kw)
    assert r.status_code==200,r.text
    return r.json()

def proposal(two=False):
    edits=[Edit(target_id="obj-desk-1",action="replace",category="desk",preferences="black",required_terms=["black"],budget=5000)]
    if two:edits.append(Edit(target_id="obj-office chair-1",action="replace",category="office chair",preferences="ergonomic",budget=4000))
    return Decision(action="plan",reply="Let's use a black study desk"+(" and ergonomic chair." if two else "."),ready=True,edits=edits,total_budget=9000 if two else 5000)

def test_natural_conversation_id_not_alias(client,monkeypatch):
    async def model(s,c,l,scene,inv,context,lang,consent,live):
        text=context["history"][-1]["text"]
        assert any(x["id"]=="obj-desk-1" for x in inv)
        if text=="Suggest a theme":
            return Decision(action="discuss",reply="A warm minimalist look could suit the room.",suggestions=["Minimalist","Industrial"]),1
        if text=="the big table should be black":
            assert context["history"][0]["text"]=="Suggest a theme"
            p=proposal();p.ready=False;p.edits[0].budget=None;p.reply="The large desk by the window? What budget suits you?"
            return p,1
        assert context["plan"][0]["target_id"]=="obj-desk-1"
        return proposal(),1
    mock=AsyncMock(side_effect=model);monkeypatch.setattr(route,"decide",mock)
    cat=Mock(side_effect=AssertionError("No search until approval"));monkeypatch.setattr(route,"catalog",cat)
    d=get(client,text="Suggest a theme")
    assert d["stage"]=="discuss" and d["suggestions"]==["Minimalist","Industrial"]
    d=get(client,d,"the big table should be black")
    assert d["edits"][0]["target_id"]=="obj-desk-1" and d["stage"]=="discuss"
    d=get(client,d,"five thousand should be fine")
    assert d["stage"]=="review" and d["mask_png"] and mock.await_count==3 and cat.call_count==0
    assert call(client,d,text="hello",room="bed_room").status_code==409
    assert call(client,{**d,"revision":0},text="hello").status_code==409

def test_ambiguous_invalid_and_protected(client,monkeypatch):
    model=AsyncMock(side_effect=[
        (Decision(action="discuss",reply="Which desk?",candidates=["obj-desk-1","obj-desk-2","fake"]),1),
        (Decision(action="plan",reply="OK",edits=[Edit(target_id="fake",action="remove")],ready=True),1),
        (proposal(),1),
        (Decision(action="discuss",reply="Could you clarify?"),1)
    ])
    monkeypatch.setattr(route,"decide",model)
    d=get(client,text="Change a desk")
    assert len(d["options"])==2 and d["stage"]=="discuss"
    d=get(client,d,"the other one")
    assert d["stage"]=="discuss" and "not a reliable" in d["message"]
    d=get(client,d,"choose the big one")
    assert d["stage"]=="review"
    d=get(client,d,"actually wait")
    assert d["stage"]=="discuss"
    d=get(client,d,event="search")
    assert d["stage"]=="discuss" and "before searching" in d["message"]

def test_grouped_left_plant(client,monkeypatch):
    monkeypatch.setattr(route,"decide",AsyncMock(return_value=(Decision(action="plan",reply="Left plant and pot",edits=[Edit(target_id="obj-vase-4",action="remove")],ready=True),1)))
    d=get(client,text="remove that tall leafy thing in the left corner",room="bed_room")
    assert d["stage"]=="review" and set(d["edits"][0]["selected_ids"])=={"obj-vase-4","obj-houseplant-2"}

def test_two_product_confirm_and_render(client,monkeypatch):
    monkeypatch.setattr(route,"decide",AsyncMock(side_effect=[
        (proposal(True),1),
        (Decision(action="approve_search",reply="I'll look for those."),1),
        (Decision(action="approve_render",reply="I'll render those exact products."),1),
    ]))
    desk={"asin":"B000000001","title":"Black study desk","price_inr":3000,"url":"https://www.amazon.in/dp/B000000001","image_url":"https://m.media-amazon.com/images/I/example.jpg"}
    chair={**desk,"asin":"B000000002","title":"Ergonomic office chair","price_inr":3500}
    async def search(req,live):
        assert not live
        return {"products":[desk,chair],"requests":0}
    def select(req,asin):
        p=desk if asin==desk["asin"] else chair
        return SimpleNamespace(**p,model_dump=lambda:p)
    cat=SimpleNamespace(search=AsyncMock(side_effect=search),select=select,s=SimpleNamespace(roomiq_catalog_image_fetch=False),cache=None)
    monkeypatch.setattr(route,"catalog",lambda _:cat)
    monkeypatch.setattr(route,"product_image",AsyncMock(return_value=base64.b64decode(encode_png(Image.new("RGB",(100,100),"black")))))
    async def render_mock(s,c,l,prepared,seed,live,consent):
        base,mask,refs,prompt,key,estimate,meta=prepared
        assert len(refs)==4 and "reference image 2" in prompt and "reference image 3" in prompt
        assert set(meta["selected_ids"])=={"obj-desk-1","obj-office chair-1"}
        after=base.copy();after.paste((255,0,255),mask=mask)
        return {"output_base64":encode_png(after),"output_mime":"image/png"}
    render=AsyncMock(side_effect=render_mock);monkeypatch.setattr(route,"render_flux",render)
    d=get(client,text="Change both table and chair")
    assert d["stage"]=="review"
    d=get(client,d,"sounds good, find those for me")
    assert d["stage"]=="products" and cat.search.await_count==2
    assert len(d["products"]["obj-desk-1"])==1 and len(d["products"]["obj-office chair-1"])==1
    d=get(client,d,"obj-desk-1|"+chair["asin"],event="product")
    assert not d["chosen"]
    d=get(client,d,"obj-desk-1|"+desk["asin"],event="product")
    assert d["stage"]=="products"
    d=get(client,d,"obj-office chair-1|"+chair["asin"],event="product")
    assert d["stage"]=="product_review" and render.await_count==0
    d=get(client,d,"yes please show how those look in my room")
    assert d["stage"]=="done" and len(d["result"]["products"])==2 and render.await_count==1
    d=get(client,d,event="render")
    assert render.await_count==1

def test_no_render_before_final_product_approval(client,monkeypatch):
    monkeypatch.setattr(route,"decide",AsyncMock(return_value=(proposal(),1)))
    render=AsyncMock(side_effect=AssertionError("Unapproved render"));monkeypatch.setattr(route,"render_flux",render)
    d=get(client,text="new black table")
    d=get(client,d,event="render")
    assert d["stage"]=="discuss" and render.await_count==0

@pytest.mark.parametrize("approval,language", [
    ("yes proceed", "en"), ("continue", "en"), ("சரி", "ta"), ("हाँ", "hi"),
    ("yes continue and show amazon findings", "en"),
])
def test_multilingual_approval_searches_reviewed_rug(client, monkeypatch, approval, language):
    client.app.state.settings.roomiq_env = "development"
    plan = Decision(action="plan", reply="Cream medium size rug", ready=True, total_budget=1200,
                    edits=[Edit(target_id="obj-rug-1", action="replace", category="rug",
                                preferences="cream medium size", budget=1200)])
    model = AsyncMock(return_value=(plan, 1))
    monkeypatch.setattr(route, "decide", model)
    search = AsyncMock(return_value={"products": [], "requests": 0})
    monkeypatch.setattr(route, "catalog", lambda _: SimpleNamespace(search=search))
    reviewed = get(client, text="எனக்கு medium sizeல, cream colorல, ஒரு rug suggest பண்ணு.",
                   room="bed_room", language="ta")
    assert reviewed["stage"] == "review" and search.await_count == 0
    result = get(client, reviewed, approval, room="bed_room", language=language)
    assert result["stage"] == "products" and model.await_count == 1 and search.await_count == 1
    requirement = search.await_args.args[0]
    assert requirement.search_query == "cream medium size rug"
    assert requirement.maximum_budget_inr == 1200


def test_approval_echo_and_actual_changes(client, monkeypatch):
    client.app.state.settings.roomiq_env = "development"
    plan = proposal()
    echo = Decision(action="approve_search", reply="I'll search for your desk.",
                    edits=plan.edits, total_budget=plan.total_budget)
    changed = echo.model_copy(update={"total_budget": 8000})
    model = AsyncMock(side_effect=[(plan, 1), (echo, 1), (plan, 1), (changed, 1)])
    monkeypatch.setattr(route, "decide", model)
    search = AsyncMock(return_value={"products": [], "requests": 0})
    monkeypatch.setattr(route, "catalog", lambda _: SimpleNamespace(search=search))
    reviewed = get(client, text="Replace my desk")
    result = get(client, reviewed, "Find that exact desk for me")
    assert result["stage"] == "products" and search.await_count == 1
    reviewed = get(client, text="Replace my desk")
    result = get(client, reviewed, "Yes, but raise the budget to 8000")
    assert result["stage"] == "discuss" and "clarify" in result["message"]
    assert result["total_budget"] == 5000 and search.await_count == 1


@pytest.mark.asyncio
async def test_actual_model_request_cache(test_settings):
    s=test_settings;s.groq_api_key="mock-only";s.roomiq_groq_free_tier_verified=True;s.roomiq_groq_zdr_verified=True;s.roomiq_voice_intent_live_attempt_limit=2
    scene=scene_from(Path("test_results/phase_1b/study_room_dynamic_result.json").read_bytes())
    _,inv=evidence(scene)
    calls=[]
    def handler(r):
        body=json.loads(r.content);p=json.loads(body["messages"][1]["content"])
        assert "obj-desk-1" in json.dumps(p["data"]["objects"])
        assert "obj-desk-2" in json.dumps(p["data"]["objects"])
        assert p["data"]["conversation"]["history"][-1]["text"]=="change my table"
        assert "Select actual ID" in body["messages"][0]["content"]
        calls.append(r)
        return httpx.Response(200,json={"choices":[{"finish_reason":"stop","message":{"content":proposal().model_dump_json()}}],"usage":{"total_tokens":100}})
    cache=LocalArtifactCache(s.roomiq_cache_dir);ledger=QuotaLedger(s.roomiq_quota_ledger_path)
    context={"history":[{"role":"user","text":"change my table"}],"plan":[]}
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as h:
        a,n=await decide(s,cache,ledger,scene,inv,context,"en",True,True,h)
        b,n2=await decide(s,cache,ledger,scene,inv,context,"en",True,False,h)
    assert a==b and (n,n2,len(calls))==(1,0,1)

def test_keep_object_and_memory_survive_turns(client,monkeypatch):
    async def semantic(s,c,l,scene,inv,context,lang,consent,live):
        if len(context["history"])==1:
            return Decision(action="discuss",reply="I will keep the desk.",keep_ids=["obj-desk-1"],memory="User wants cozy style and desk unchanged."),1
        assert "desk unchanged" in context["memory"]
        assert "obj-desk-1" in context["keep_ids"]
        return proposal(),1
    monkeypatch.setattr(route,"decide",AsyncMock(side_effect=semantic))
    d=get(client,text="Make it cozy but keep the desk")
    assert d["keep_ids"]==["obj-desk-1"]
    d=get(client,d,"what about that table?")
    assert d["stage"]=="discuss" and "asked me to keep" in d["message"]
