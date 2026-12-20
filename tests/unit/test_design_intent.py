"""Offline tests use mock HTTP transports only."""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
import httpx
from app.config import Settings
from app.core.cache import LocalArtifactCache
from app.core.quota import QuotaLedger
from app.schemas.design_intent import DesignRequest, ModelProposal
from app.reasoning.design_intent import GeminiDesignClient, DesignError, DesignUnavailable, DesignProviderError, compact_scene, apply_proposal

def artifact():
    def point(x,y):return {"x":x,"y":y}
    def box(x,y,x1,y1):return {"x_min":x,"y_min":y,"x_max":x1,"y_max":y1}
    def region(id,x):
        return {"region_id":id,"surface_id":"wall","surface_type":"wall","bbox_px_exclusive":box(x,10,x+20,30),"area_px":400,
            "width_px":20,"height_px":20,"depth_median":.4,"depth_p10":.3,"depth_p90":.5,"score":.8}
    rs=[region("r1",5),region("r2",40)]
    scene={"scene_id":"s","image_sha256":"a"*64,"image_width":100,"image_height":100,
        "surfaces":[{"id":"wall","type":"wall","confidence":.9,"polygon_px":[point(0,0),point(100,0),point(100,100),point(0,100)]}],
        "objects":[{"id":"chair","category":"chair","movable":True,"confidence":.9,"bbox":box(65,50,80,80)},
                   {"id":"tv","category":"television","movable":False,"confidence":.9,"bbox":box(5,50,25,70)}],
        "candidate_regions":[{"id":r["region_id"],"surface_id":"wall","polygon_px":[point(r["bbox_px_exclusive"]["x_min"],10),point(r["bbox_px_exclusive"]["x_max"]-1,10),point(r["bbox_px_exclusive"]["x_max"]-1,29),point(r["bbox_px_exclusive"]["x_min"],29)],"clearance_px":2,"confidence":.9} for r in rs]}
    return json.dumps({"scene":scene,"region_details":rs,"coverage":{"total_pixels":10000,"blocked_pixels":0,"unknown_pixels":0,"noneligible_surface_pixels":0,"eligible_pixels":10000,"selected_candidate_pixels":800},"classification_png":"unused","overlay_png":"unused","overlay_source":"depth_grayscale","numeric_depth_sha256":"b"*64,"settings":{},"notes":[],"latency_ms":1}).encode()

def idea(region="r1",cost=500,surface="wall"):
    return {"action":"add","title":"Wall art","rationale":"Use visible wall area; fit unverified.","region_id":region,
            "requirements":[{"category":"wall art","search_query":"minimalist wall art","maximum_budget_inr":cost,"placement_surface":surface}]}

def proposal(*ideas):
    return {"message":"Ideas only","patches":[{"operation":"add","idea":i} for i in ideas]}

def req(**kwargs):
    return DesignRequest(instruction="Minimalist redesign",budget_inr=1000,consent=True,**kwargs)

class DesignTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();p=Path(self.temp.name)
        self.settings=Settings(_env_file=None,roomiq_unlimited_usage=False,gemini_api_key="fake",gemini_design_model="gemini-test",
            roomiq_gemini_free_tier_verified=True,roomiq_design_free_tier_verified=True)
        self.cache=LocalArtifactCache(p/"cache");self.ledger=QuotaLedger(p/"ledger.json")
        self.raw=artifact();_,self.e,self.k=compact_scene(self.raw)
        self.calls=0
    def tearDown(self): self.temp.cleanup()
    def apply(self,p,r=None):return apply_proposal(ModelProposal.model_validate(p),r or req(),self.e,self.k)
    def test_valid_plan(self):
        p=self.apply(proposal(idea(),idea("r2")))
        self.assertEqual(p.allocated_budget_inr,1000)
        self.assertEqual(p.marketplace,"amazon.in")
        self.assertEqual(len(p.items),2)
    def test_bad_region_surface_budget_duplicate(self):
        for p in [proposal(idea("fake")),proposal(idea(cost=1001)),proposal(idea(),idea()),proposal(idea(surface="floor"))]:
            with self.assertRaises(ValueError):self.apply(p)
    def test_fixed_object_and_unknown_id(self):
        for target in ["tv","unknown"]:
            with self.assertRaises(ValueError):
                self.apply(proposal({"action":"remove","target_object_id":target,"title":"Remove","rationale":"Remove object"}))
    def test_locked_edit_and_unchanged(self):
        p=self.apply(proposal(idea(),idea("r2")))
        a,b=p.items
        request=req(previous_plan=p,locked_item_ids=[a.item_id])
        patch={"message":"Changed","patches":[{"operation":"update","item_id":b.item_id,"idea":idea("r2",300)}]}
        new=self.apply(patch,request)
        self.assertEqual(new.items[0],a)
        self.assertEqual(new.items[1].item_id,b.item_id)
        self.assertEqual(new.allocated_budget_inr,800)
        patch["patches"][0]["item_id"]=a.item_id
        with self.assertRaises(ValueError):self.apply(patch,request)
    def test_delete_unlocked_and_tamper(self):
        p=self.apply(proposal(idea(),idea("r2")))
        new=self.apply({"message":"Removed","patches":[{"operation":"delete","item_id":p.items[1].item_id}]},req(previous_plan=p))
        self.assertEqual(new.items,[p.items[0]])
        with self.assertRaises(ValueError):self.apply(proposal(),req(previous_plan=p.model_copy(update={"budget_inr":2000})))
    def test_no_fake_listing(self):
        x=idea();x["requirements"][0]["asin"]="B012345678"
        with self.assertRaises(ValueError):self.apply(proposal(x))
        x=idea();x["requirements"][0]["search_query"]="https://www.amazon.in/abc"
        with self.assertRaises(ValueError):self.apply(proposal(x))
    def test_scope_and_cache(self):
        def handle(request):
            self.calls+=1
            body=json.loads(request.content)
            text=body["contents"][0]["parts"][0]["text"]
            self.assertNotIn("classification_png",text);self.assertNotIn("polygon_px",text)
            self.assertEqual(request.headers["x-goog-api-key"],"fake")
            return httpx.Response(200,json={"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":json.dumps(proposal(idea()))}]}}],"usageMetadata":{"totalTokenCount":130}})
        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
                c=GeminiDesignClient(self.settings,self.cache,self.ledger,http)
                a=await c.plan(self.raw,req(allow_live=True))
                b=await c.plan(self.raw,req())
                self.assertEqual(a.plan,b.plan);self.assertTrue(b.cache_hit);self.assertEqual(b.requests,0)
                self.assertEqual(a.tokens,130);self.assertEqual(a.amazon_requests,0)
                self.assertEqual(self.calls,1);self.assertEqual(a.sourcing_requirements[0].marketplace,"amazon.in")
        asyncio.run(run())
    def test_consent_cache_only_and_verify_gates(self):
        async def run():
            def fail(request):self.fail("Network forbidden")
            async with httpx.AsyncClient(transport=httpx.MockTransport(fail)) as http:
                c=GeminiDesignClient(self.settings,self.cache,self.ledger,http)
                for r in [req(),req(allow_live=True).model_copy(update={"consent":False})]:
                    with self.assertRaises(DesignUnavailable):await c.plan(self.raw,r)
                self.settings.roomiq_design_free_tier_verified=False
                with self.assertRaises(DesignUnavailable):await c.plan(self.raw,req(allow_live=True))
        asyncio.run(run())
    def test_attempt_cap_and_failure(self):
        self.settings.roomiq_design_live_attempt_limit=1
        def fail(request):
            self.calls+=1;return httpx.Response(503)
        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(fail)) as http:
                c=GeminiDesignClient(self.settings,self.cache,self.ledger,http)
                with self.assertRaises(DesignProviderError):await c.plan(self.raw,req(allow_live=True))
                c=GeminiDesignClient(self.settings,self.cache,self.ledger,http)
                with self.assertRaises(DesignUnavailable):await c.plan(self.raw,req(allow_live=True))
                self.assertEqual(self.calls,1)
        asyncio.run(run())
    def test_locked_budget_no_call(self):
        p=self.apply(proposal(idea()))
        r=DesignRequest(instruction="lower budget",budget_inr=100,previous_plan=p,locked_item_ids=[p.items[0].item_id])
        result=asyncio.run(GeminiDesignClient(self.settings,self.cache,self.ledger).plan(self.raw,r))
        self.assertEqual(result.source,"local_guard");self.assertEqual(result.plan,p)
    def test_clarification_no_patches(self):
        p=self.apply(proposal(idea()))
        self.assertEqual(self.apply({"message":"Clarify","clarification_needed":True},req(previous_plan=p)),p)
    def test_invalid_output_no_cache(self):
        def handle(request):
            return httpx.Response(200,json={"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":json.dumps(proposal(idea("invented")))}]}}]})
        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
                c=GeminiDesignClient(self.settings,self.cache,self.ledger,http)
                with self.assertRaises(DesignProviderError):await c.plan(self.raw,req(allow_live=True))
                with self.assertRaises(DesignUnavailable):await c.plan(self.raw,req())
        asyncio.run(run())
if __name__=="__main__":unittest.main()
