import base64,hashlib,json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch,AsyncMock
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api.routes import router
from app.config import Settings
from app.core.cache import LocalArtifactCache
from app.shopping.catalog import CatalogSettings,search_key
from tests.unit.test_replacement import sample

class ReplacementAPI(unittest.TestCase):
    def test_cache_only_flow(self):
        scene,photo,p,raw=sample()
        with tempfile.TemporaryDirectory() as t:
            app=FastAPI();app.include_router(router)
            app.state.settings=Settings(_env_file=None)
            cache=app.state.cache=LocalArtifactCache(Path(t)/"cache")
            cache.set("serpapi_amazon_in",search_key("wall art"),{"at":time.time(),"products":[p.model_dump()]})
            cache.set("amazon_preview_images_v1",hashlib.sha256(p.image_url.encode()).hexdigest(),{"image":base64.b64encode(raw).decode()})
            with patch("app.api.shopping_routes.CatalogSettings",return_value=CatalogSettings(_env_file=None)),patch("app.shopping.preview.fetch_image",new_callable=AsyncMock) as fetch:
                c=TestClient(app)
                files={"scene_file":("scene.json",scene.model_dump_json())}
                d={"request_json":json.dumps({"target_object_id":"paint","budget_inr":500,"confirm_movable":True})}
                self.assertEqual(c.post("/api/v1/replacement/targets",files=files).status_code,200)
                r=c.post("/api/v1/replacement/search",files=files,data=d)
                self.assertEqual(r.status_code,200,r.text)
                self.assertEqual(r.json()["requests"],0)
                self.assertEqual(len(r.json()["products"]),1)
                files["file"]=("room.png",photo)
                r=c.post("/api/v1/replacement/render",files=files,data=d)
                self.assertEqual(r.status_code,200,r.text[:300])
                self.assertEqual(r.json()["placed"]["asin"],p.asin)
                self.assertNotEqual(r.json()["before_png"],r.json()["after_png"])
                # Unmatched manual ASIN never fetches from arbitrary URL.
                r=c.post("/api/v1/replacement/render",files=files,data={**d,"asin":"B000TEST02"})
                self.assertIsNone(r.json()["placed"])
                self.assertEqual(r.json()["before_png"],r.json()["after_png"])
                fetch.assert_not_awaited()
