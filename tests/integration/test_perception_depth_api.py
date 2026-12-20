"""Test multipart upload and cache-only behavior using an isolated API router."""
import io
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timezone

import numpy as np
from PIL import Image
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api.depth_routes import router
from app.config import Settings
from app.core.cache import LocalArtifactCache
from app.core.quota import QuotaLedger
from app.perception.depth import RoboflowDepthClient, NAMESPACE, encode_depth
from app.perception.image_utils import validate_and_preprocess_image
from app.schemas.scene import RoomScene, DepthMetadata


class DepthApiTests(unittest.TestCase):
    def test_cache_miss_mismatch_and_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            app=FastAPI()
            app.include_router(router,prefix="/api/v1")
            app.state.settings=Settings(_env_file=None,roboflow_api_key="")
            app.state.cache=LocalArtifactCache(p/"cache")
            app.state.quota_ledger=QuotaLedger(p/"ledger.json")
            buf=io.BytesIO()
            Image.new("RGB",(40,30),"white").save(buf,"JPEG")
            raw=buf.getvalue()
            img=validate_and_preprocess_image(raw)
            scene=RoomScene(scene_id="s",image_sha256=img.sha256,image_width=40,image_height=30)
            def post(client, s):
                return client.post("/api/v1/perception/depth",files={
                    "file":("room.jpeg",raw,"image/jpeg"),
                    "scene_file":("scene.json",s.model_dump_json(),"application/json")})
            with TestClient(app) as client:
                self.assertEqual(post(client,scene).status_code,409)
                self.assertEqual(post(client,scene.model_copy(update={"image_sha256":"bad"})).status_code,400)
                depth=RoboflowDepthClient(app.state.settings,app.state.cache,app.state.quota_ledger)
                key=depth._key(img)
                meta=DepthMetadata(image_sha256=img.sha256,map_ref=key,width=40,height=30,generated_at=datetime.now(timezone.utc))
                app.state.cache.set(NAMESPACE,key,{"metadata":meta.model_dump(mode="json"),"png16":encode_depth(np.tile(np.linspace(0,1,40),(30,1)))})
                response=post(client,scene)
                self.assertEqual(response.status_code,200,response.text[:500])
                self.assertTrue(response.json()["cache_hit"])
                self.assertEqual(response.json()["estimated_credits"],0)
                self.assertEqual(response.json()["depth_requests"],0)


if __name__=="__main__": unittest.main()
