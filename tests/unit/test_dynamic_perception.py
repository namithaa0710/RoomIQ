"""Offline tests with real project schema/cache/ledger and injected HTTP mock transports."""
import asyncio
import io
import json
import tempfile
import unittest
from pathlib import Path

import httpx
from PIL import Image
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import Settings
from app.core.cache import LocalArtifactCache
from app.core.quota import QuotaLedger
from app.perception.image_utils import validate_and_preprocess_image
from app.perception.concept_discovery import GeminiConceptDiscovery
from app.perception.concept_planner import plan_batches
from app.perception.pipeline import dynamic_segment, merge_scenes
from app.perception.sam3 import RoboflowSAM3Client, parse_sam3_response, DEFAULT_SAM3_CONCEPTS
from app.api.routes import router


def sample():
    f = io.BytesIO()
    Image.new("RGB", (800, 600), "white").save(f, format="JPEG")
    return f.getvalue()


def sam_payload(concept, ring=None):
    ring = ring or [[10, 10], [110, 10], [110, 110], [10, 110]]
    return {"prompt_results": [{"echo": {"text": concept},
                                "predictions": [{"confidence": .91, "masks": [ring]}]}]}


class TestDynamic(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        p = Path(self.temp.name)
        self.settings = Settings(_env_file=None,roomiq_unlimited_usage=False, gemini_api_key="fake", roboflow_api_key="fake",
                                 roomiq_gemini_free_tier_verified=True)
        self.ledger = QuotaLedger(p / "ledger.json")
        self.cache = LocalArtifactCache(p / "cache")
        self.image = validate_and_preprocess_image(sample())

    def tearDown(self):
        self.temp.cleanup()

    def test_planner_preserves_cache_and_limits(self):
        batches, candidates, omitted = plan_batches(["walls", "couch", "bookshelves", "bookshelf"] +
                                                    [f"item {n}" for n in range(20)])
        self.assertEqual(batches[0], DEFAULT_SAM3_CONCEPTS)
        self.assertEqual(len(batches[1]), 16)
        self.assertEqual(candidates.count("bookshelf"), 1)
        self.assertTrue(omitted)

    def test_no_consent_no_request(self):
        async def run():
            def fail(req):
                self.fail("Network call despite missing consent")
            async with httpx.AsyncClient(transport=httpx.MockTransport(fail)) as http:
                result = await GeminiConceptDiscovery(self.settings,self.cache,self.ledger,http).discover(
                    self.image, consent=False)
                self.assertEqual(result.source,"fixed_fallback")
        asyncio.run(run())

    def test_free_tier_gate(self):
        async def run():
            self.settings.roomiq_gemini_free_tier_verified = False
            def fail(req):
                self.fail("Network call despite no free-tier confirmation")
            async with httpx.AsyncClient(transport=httpx.MockTransport(fail)) as http:
                result = await GeminiConceptDiscovery(self.settings,self.cache,self.ledger,http).discover(
                    self.image, consent=True)
                self.assertEqual(result.requests,0)
        asyncio.run(run())

    def test_gemini_quota_and_503_fallback(self):
        async def run():
            calls = []
            def handle(req):
                calls.append(req)
                return httpx.Response(503)
            async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
                adapter = GeminiConceptDiscovery(self.settings,self.cache,self.ledger,http)
                a = await adapter.discover(self.image,consent=True)
                self.assertEqual(a.source,"fixed_fallback")
                self.assertEqual(a.requests,1)
                self.ledger.record_usage("gemini_reasoning",requests=19)
                b = await adapter.discover(self.image,consent=True)
                self.assertEqual(b.requests,0)
                self.assertEqual(len(calls),1)
        asyncio.run(run())

    def test_merge_duplicate_and_distinct(self):
        a = parse_sam3_response(sam_payload("table"),self.image,["table"])
        b = parse_sam3_response(sam_payload("coffee table"),self.image,["coffee table"])
        scene, merges = merge_scenes([a,b])
        self.assertEqual(len(scene.objects),1)
        self.assertEqual(scene.objects[0].category,"coffee table")
        self.assertEqual(len(merges),1)
        other = parse_sam3_response(sam_payload("coffee table",[[300,300],[400,300],[400,400],[300,400]]),
                                    self.image,["coffee table"])
        scene, _ = merge_scenes([a,other])
        self.assertEqual(len(scene.objects),2)

    def test_end_to_end_and_cached_baseline(self):
        async def run():
            calls=[]
            def handle(req):
                calls.append(str(req.url))
                if "googleapis.com" in str(req.url):
                    return httpx.Response(200,json={"candidates":[{"finishReason":"STOP","content":{"parts":[
                        {"text":json.dumps({"room_type":"study","concepts":["bookshelf","curtain","wall","wall"]})}]}}],
                        "usageMetadata":{"totalTokenCount":233}})
                concepts = [x["text"] for x in json.loads(req.content)["prompts"]]
                label = "bookshelf" if "bookshelf" in concepts else "wall"
                return httpx.Response(200,json=sam_payload(label))
            async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
                sam=RoboflowSAM3Client(self.settings,self.cache,self.ledger,http)
                gem=GeminiConceptDiscovery(self.settings,self.cache,self.ledger,http)
                await sam.segment_image(self.image) # prior Phase 1 cache
                a=await dynamic_segment(self.image,gem,sam,consent=True)
                self.assertEqual(len(calls),3) # baseline, discovery, extension
                self.assertEqual(a.sam3_requests,1)
                self.assertEqual(a.discovery_requests,1)
                self.assertEqual(a.discovery_tokens,233)
                self.assertEqual(a.scene.discovery["unsegmented_candidates"],["curtain"])
                self.assertEqual(a.scene.objects[0].category,"bookshelf")
                b=await dynamic_segment(self.image,gem,sam,consent=True)
                self.assertTrue(b.cache_hit)
                self.assertEqual(b.sam3_requests,0)
                self.assertEqual(b.discovery_requests,0)
                self.assertEqual(len(calls),3)
                self.assertEqual(self.ledger.get_state().providers["gemini_reasoning"].tokens_today,233)
        asyncio.run(run())

    def test_route_dynamic_cached_response(self):
        app = FastAPI()
        app.state.settings, app.state.cache, app.state.quota_ledger = self.settings,self.cache,self.ledger
        app.include_router(router)
        async def seed():
            def handle(req):
                return httpx.Response(200,json=sam_payload("wall"))
            async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
                await RoboflowSAM3Client(self.settings,self.cache,self.ledger,http).segment_image(self.image)
        asyncio.run(seed())
        with TestClient(app) as client:
            response=client.post("/api/v1/perception/segment",
                files={"file":("room.jpg",sample(),"image/jpeg")},
                data={"auto_discover":"true","gemini_consent":"false"})
        self.assertEqual(response.status_code,200)
        body=response.json()
        self.assertTrue(body["cache_hit"])
        self.assertEqual(body["scene"]["discovery"]["source"],"fixed_fallback")
        self.assertEqual(body["sam3_requests"],0)

    def test_route_rejects_custom_and_dynamic(self):
        app = FastAPI()
        app.state.settings, app.state.cache, app.state.quota_ledger = self.settings,self.cache,self.ledger
        app.include_router(router)
        with TestClient(app) as client:
            response=client.post("/api/v1/perception/segment",
                 files={"file":("room.jpg",sample(),"image/jpeg")},
                 data={"auto_discover":"true","concepts":"wall"})
        self.assertEqual(response.status_code,400)


if __name__ == "__main__":
    unittest.main()
