import unittest,tempfile
from pathlib import Path
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api.routes import router
from app.config import Settings
from app.core.cache import LocalArtifactCache
from app.shopping.catalog import CatalogSettings
from tests.unit.test_shopping_preview import fixture
class ShoppingAPI(unittest.TestCase):
    def test_cache_only_and_invalid_artifact(self):
        with tempfile.TemporaryDirectory() as t:
            app=FastAPI();app.include_router(router)
            app.state.settings=Settings(_env_file=None)
            app.state.cache=LocalArtifactCache(Path(t)/"cache")
            raw,_,_,p=fixture()
            with patch("app.api.shopping_routes.CatalogSettings",return_value=CatalogSettings(_env_file=None)):
                c=TestClient(app)
                files={"spatial_file":("scene.json",raw),"plan_file":("plan.json",p.model_dump_json())}
                res=c.post("/api/v1/shopping/search",files=files,data={"item_id":p.items[0].item_id})
                self.assertEqual(res.status_code,409)
                res=c.post("/api/v1/shopping/search",files=files,data={"item_id":"fake"})
                self.assertEqual(res.status_code,400)
                self.assertIn("/api/v1/visualization/render",c.get("/openapi.json").json()["paths"])
                result=c.post("/api/v1/shopping/bundle",files=files)
                self.assertEqual(result.status_code,200)
                self.assertEqual(result.json()["requests"],0)
                self.assertEqual(result.json()["picks"],[])

    def test_preview_no_image_permission_and_empty_fallback(self):
        import json,time
        from unittest.mock import AsyncMock
        from app.shopping.catalog import Product,search_key
        with tempfile.TemporaryDirectory() as t:
            app=FastAPI();app.include_router(router)
            app.state.settings=Settings(_env_file=None)
            app.state.cache=LocalArtifactCache(Path(t)/"cache")
            raw,photo,_,plan=fixture()
            item=plan.items[0]
            prod=Product(asin="B000123456",title="Mock wall art",price_inr=199,url="https://www.amazon.in/dp/B000123456",image_url="https://m.media-amazon.com/images/a.jpg")
            app.state.cache.set("serpapi_amazon_in",search_key(item.requirements[0].search_query),{"at":time.time(),"products":[prod.model_dump()]})
            with patch("app.api.shopping_routes.CatalogSettings",return_value=CatalogSettings(_env_file=None,roomiq_catalog_image_fetch=True)), patch("app.shopping.preview.fetch_image",new_callable=AsyncMock) as fetch:
                c=TestClient(app)
                files={"spatial_file":("scene.json",raw),"plan_file":("plan.json",plan.model_dump_json())}
                bundle=c.post("/api/v1/shopping/bundle",files=files).json()
                self.assertEqual(bundle["picks"],[])
                self.assertEqual(len(bundle["products_by_item"][item.item_id]),1)
                files["file"]=("room.png",photo)
                for picks in [[],[{"item_id":item.item_id,"asin":prod.asin}]]:
                    r=c.post("/api/v1/visualization/render",files=files,data={"request_json":json.dumps({"picks":picks})})
                    self.assertEqual(r.status_code,200)
                    result=r.json()
                    self.assertEqual(result["before_png"],result["after_png"])
                    self.assertEqual(result["preview_status"],"no_safe_placement")
                fetch.assert_not_awaited()

    def test_bundle_ranks_cached_cutouts_by_region_fit(self):
        import base64,hashlib,time
        from unittest.mock import AsyncMock
        from PIL import Image,ImageDraw
        from app.shopping.catalog import Product,search_key
        from tests.unit.test_shopping_preview import img
        with tempfile.TemporaryDirectory() as t:
            app=FastAPI();app.include_router(router)
            app.state.settings=Settings(_env_file=None)
            cache=app.state.cache=LocalArtifactCache(Path(t)/"cache")
            raw,_,_,plan=fixture()
            prods=[]
            for asin,width,height in [("B000123456",12,24),("B000123457",24,24)]:
                url=f"https://m.media-amazon.com/images/{asin}.png"
                im=Image.new("RGBA",(32,32),(0,0,0,0))
                ImageDraw.Draw(im).rectangle((4,4,3+width,3+height),fill="red")
                cache.set("amazon_preview_images_v1",hashlib.sha256(url.encode()).hexdigest(),{"image":base64.b64encode(img(im)).decode()})
                prods.append(Product(asin=asin,title="Mock wall art",price_inr=199,url=f"https://www.amazon.in/dp/{asin}",image_url=url).model_dump())
            cache.set("serpapi_amazon_in",search_key(plan.items[0].requirements[0].search_query),{"at":time.time(),"products":prods})
            with patch("app.api.shopping_routes.CatalogSettings",return_value=CatalogSettings(_env_file=None)),patch("app.shopping.preview.fetch_image",new_callable=AsyncMock) as fetch:
                result=TestClient(app).post("/api/v1/shopping/bundle",files={"spatial_file":("scene.json",raw),"plan_file":("plan.json",plan.model_dump_json())})
                self.assertEqual(result.status_code,200)
                self.assertEqual(result.json()["picks"][0]["asin"],"B000123457")
                fetch.assert_not_awaited()
