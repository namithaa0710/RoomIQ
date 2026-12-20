"""Offline Phase 2 tests. No real provider API calls."""
import asyncio
import base64
import io
import json
import tempfile
import unittest
from pathlib import Path

import httpx
import numpy as np
from PIL import Image
from app.config import Settings
from app.core.cache import LocalArtifactCache
from app.core.quota import QuotaLedger, QuotaExhaustedError
from app.perception.depth import (RoboflowDepthClient, decode_depth, encode_depth,
    DepthError, DepthCacheMiss, DepthBudgetError, DepthConfigurationError, CREDIT_COST)
from app.perception.image_utils import validate_and_preprocess_image
from app.schemas.scene import RoomScene


def sample():
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), (90, 110, 130)).save(buf, "JPEG")
    raw = buf.getvalue()
    image = validate_and_preprocess_image(raw)
    def ring(x,y,w,h):
        return [dict(x=a,y=b) for a,b in [(x,y),(x+w,y),(x+w,y+h),(x,y+h)]]
    scene = RoomScene.model_validate(dict(scene_id="test",image_sha256=image.sha256,
        image_width=image.width,image_height=image.height,objects=[
        dict(id="a", category="chair", bbox=dict(x_min=2,y_min=2,x_max=38,y_max=28),
             polygons_px=[ring(2,2,8,8),ring(30,20,8,8)],confidence=.9),
        dict(id="b", category="unmasked",bbox=dict(x_min=12,y_min=12,x_max=20,y_max=20),confidence=.8),
        dict(id="c", category="near",bbox=dict(x_min=30,y_min=20,x_max=38,y_max=28),
             polygon_px=ring(30,20,8,8),confidence=.9)],
        surfaces=[dict(id="floor",type="floor",polygon_px=ring(0,15,39,14),confidence=.9)]))
    return raw,image,scene


def payload():
    a = np.tile(np.linspace(0,1,40,dtype=np.float32),(30,1))
    return {"normalized_depth":encode_depth(a),"depth_map_format":"png16"}


class DepthTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        p = Path(self.temp.name)
        self.settings = Settings(_env_file=None,roomiq_unlimited_usage=False,roboflow_api_key="fake",
                                 roomiq_depth_free_tier_verified=True)
        self.cache = LocalArtifactCache(p/"cache")
        self.ledger = QuotaLedger(p/"ledger.json")
        self.raw,self.image,self.scene=sample()
        self.calls=0

    def tearDown(self): self.temp.cleanup()

    def handler(self, req):
        self.calls += 1
        self.assertEqual(req.headers["Authorization"],"Bearer fake")
        self.assertNotIn("fake",str(req.url))
        self.assertEqual(json.loads(req.content)["depth_map_format"],"png16")
        return httpx.Response(200,json=payload())

    def test_json_and_png16(self):
        a=np.array([[0,.2],[.8,1]],dtype=np.float32)
        np.testing.assert_allclose(decode_depth({"normalized_depth":a.tolist()}),a)
        np.testing.assert_allclose(decode_depth({"normalized_depth":encode_depth(a),"depth_map_format":"png16"}),a,atol=1/65535)
        for bad in ({"normalized_depth":[[0,2],[.2,.5]]},{"normalized_depth":[[0,float("nan")],[.2,.5]]},
                    {"normalized_depth":[[.2,.2],[.2,.2]]},{"image":"fake"},
                    {"normalized_depth":[[0,1],[0]]}):
            with self.assertRaises(DepthError): decode_depth(bad)

    def test_live_then_cache_and_component_stats(self):
        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(self.handler)) as http:
                c=RoboflowDepthClient(self.settings,self.cache,self.ledger,http)
                r=await c.estimate(self.image,self.scene,allow_live=True)
                b=await c.estimate(self.image,self.scene,allow_live=False)
                self.assertEqual(self.calls,1)
                self.assertEqual(r.depth_requests,1)
                self.assertTrue(b.cache_hit)
                self.assertEqual(b.scene,r.scene)
                self.assertEqual(r.scene.objects[0].depth_stats.pixel_count,162)
                self.assertAlmostEqual(r.scene.objects[0].depth_relative,.5128,places=2)
                self.assertGreater(r.scene.objects[2].depth_relative,.8)
                self.assertIsNone(r.scene.objects[1].depth_relative)
                self.assertIsNone(self.scene.objects[0].depth_relative)
                self.assertEqual(len(r.scene.objects),len(self.scene.objects))
                self.assertEqual(r.scene.candidate_regions,[])
                self.assertAlmostEqual(self.ledger.get_state().providers["roboflow"].credits_month,CREDIT_COST)
        asyncio.run(run())

    def test_cache_only_and_mismatch(self):
        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(self.handler)) as http:
                c=RoboflowDepthClient(self.settings,self.cache,self.ledger,http)
                with self.assertRaises(DepthCacheMiss): await c.estimate(self.image,self.scene)
                with self.assertRaises(ValueError): await c.estimate(self.image,self.scene.model_copy(update={"image_sha256":"wrong"}),allow_live=True)
                self.assertEqual(self.calls,0)
        asyncio.run(run())

    def test_free_tier_and_quota_gates(self):
        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(self.handler)) as http:
                self.settings.roomiq_depth_free_tier_verified=False
                c=RoboflowDepthClient(self.settings,self.cache,self.ledger,http)
                with self.assertRaises(DepthConfigurationError): await c.estimate(self.image,self.scene,allow_live=True)
                self.settings.roomiq_depth_free_tier_verified=True
                self.ledger.record_usage("roboflow",credits=10)
                with self.assertRaises(QuotaExhaustedError): await c.estimate(self.image,self.scene,allow_live=True)
                self.assertEqual(self.calls,0)
        asyncio.run(run())

    def test_failed_attempts_count_and_no_retry(self):
        def fail(req):
            self.calls+=1
            return httpx.Response(503)
        async def run():
            self.settings.roomiq_depth_live_attempt_limit=1
            async with httpx.AsyncClient(transport=httpx.MockTransport(fail)) as http:
                c=RoboflowDepthClient(self.settings,self.cache,self.ledger,http)
                with self.assertRaises(DepthError): await c.estimate(self.image,self.scene,allow_live=True)
                # New client/ledger has same durable attempt slot.
                c=RoboflowDepthClient(self.settings,self.cache,self.ledger,http)
                with self.assertRaises(DepthBudgetError): await c.estimate(self.image,self.scene,allow_live=True)
                self.assertEqual(self.calls,1)
                self.assertAlmostEqual(self.ledger.get_state().providers["roboflow"].credits_month,CREDIT_COST)
        asyncio.run(run())

    def test_wrong_aspect_ratio_no_cached_artifact(self):
        def wrong(req): return httpx.Response(200,json={"normalized_depth":np.tile(np.linspace(0,1,40),(40,1)).tolist()})
        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(wrong)) as http:
                c=RoboflowDepthClient(self.settings,self.cache,self.ledger,http)
                with self.assertRaises(DepthError): await c.estimate(self.image,self.scene,allow_live=True)
                with self.assertRaises(DepthCacheMiss): await c.estimate(self.image,self.scene)
        asyncio.run(run())


if __name__=="__main__": unittest.main()
