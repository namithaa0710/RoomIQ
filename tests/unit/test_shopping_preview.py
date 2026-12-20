import asyncio,base64,io,json,tempfile,unittest
from pathlib import Path
import httpx
from PIL import Image,ImageDraw
from app.config import Settings
from app.core.cache import LocalArtifactCache
from app.shopping.catalog import Catalog,CatalogSettings,CatalogError,Product,parse_products,validated_plan,image_url_ok
from app.shopping.preview import compose,cutout,fetch_image
from app.perception.image_utils import validate_and_preprocess_image
from app.reasoning.design_intent import compact_scene,apply_proposal
from app.schemas.design_intent import DesignRequest,ModelProposal,ProductRequirement
from tests.unit.test_design_intent import artifact,idea,proposal

def img(im,fmt="PNG"):
    b=io.BytesIO();im.save(b,format=fmt);return b.getvalue()
def fake_products():
    return {"organic_results":[{"asin":"B000123456","title":"Wall art","price":"₹199","thumbnail":"https://m.media-amazon.com/images/a.jpg","rating":4.5},
         {"asin":"B000123457","title":"Wrong currency","price":"$19"},
         {"asin":"B000123458","title":"Over budget","price":"₹1,999"}]}
def fixture():
    raw=json.loads(artifact())
    photo=img(Image.new("RGB",(100,100),(120,110,100)))
    canonical=validate_and_preprocess_image(photo)
    raw["scene"]["image_sha256"]=canonical.sha256
    classification=Image.new("RGB",(100,100),(100,116,139))
    ImageDraw.Draw(classification).rectangle((5,10,24,29),fill=(35,190,95))
    raw["classification_png"]=base64.b64encode(img(classification)).decode()
    raw=json.dumps(raw).encode()
    src,e,key=compact_scene(raw)
    req=DesignRequest(instruction="Decor",budget_inr=500,groq_consent=True)
    p=apply_proposal(ModelProposal.model_validate(proposal(idea(cost=500))),req,e,key)
    return raw,photo,src,p

class ShoppingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.cache=LocalArtifactCache(Path(self.tmp.name)/"cache")
        self.s=CatalogSettings(_env_file=None,roomiq_unlimited_usage=False,serpapi_api_key="fake",roomiq_serpapi_free_verified=True,roomiq_serpapi_monthly_limit=2,roomiq_serpapi_live_test_limit=2)
        self.req=ProductRequirement(category="wall art",search_query="wall art",maximum_budget_inr=500,placement_surface="wall")
        self.calls=0
    def tearDown(self):self.tmp.cleanup()
    def test_currency_budget(self):
        self.assertEqual([p.asin for p in parse_products(fake_products(),500)],["B000123456"])
    def test_url(self):
        for u in ["http://m.media-amazon.com/a","https://m.media-amazon.com.evil.test/a","https://m.media-amazon.com@127.0.0.1/a","https://127.0.0.1/x"]:
            self.assertFalse(image_url_ok(u))
        self.assertTrue(image_url_ok("https://m.media-amazon.com/a"))
    async def search(self):
        def handler(r):
            self.calls+=1
            self.assertEqual(r.url.host,"serpapi.com")
            self.assertEqual(r.url.params["amazon_domain"],"amazon.in")
            return httpx.Response(200,json=fake_products() if r.url.params["engine"]=="amazon" else {"product_details":{"product_dimensions":"20 x 30 cm"}})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            cat=Catalog(self.s,self.cache,http=c)
            with self.assertRaises(CatalogError):await cat.search(self.req)
            a=await cat.search(self.req,True);b=await cat.search(self.req);self.assertEqual(a["requests"],1);self.assertEqual(b["requests"],0)
            self.assertEqual(cat.select(self.req,"B000123456").price_inr,199)
            with self.assertRaises(ValueError):cat.select(self.req,"B000123458")
            detail=await cat.details(self.req,"B000123456",True);self.assertEqual(detail["dimensions_text"],"20 x 30 cm")
            self.assertEqual((await cat.details(self.req,"B000123456"))["requests"],0)
            with self.assertRaises(CatalogError):await cat.search(self.req.model_copy(update={"search_query":"new"}),True)
    def test_cache_details_cap(self):
        asyncio.run(self.search());self.assertEqual(self.calls,2)
    def test_disabled(self):
        self.s.roomiq_serpapi_free_verified=False
        with self.assertRaises(CatalogError):asyncio.run(Catalog(self.s,self.cache).search(self.req,True))
    def test_failed_attempt_counted(self):
        self.s.roomiq_serpapi_live_test_limit=1
        async def go():
            async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r:httpx.Response(503))) as c:
                cat=Catalog(self.s,self.cache,http=c)
                with self.assertRaises(CatalogError):await cat.search(self.req,True)
                with self.assertRaises(CatalogError):await cat.search(self.req,True)
        asyncio.run(go())
    def test_photo_preview(self):
        raw,photo,src,p=fixture()
        validated_plan(raw,p.model_dump_json())
        product=parse_products(fake_products(),500)[0]
        cut=Image.new("RGB",(30,30),"white");ImageDraw.Draw(cut).rectangle((5,5,24,24),fill="red")
        self.assertEqual(cutout(img(cut)).size,(20,20))
        res=compose(src,photo,[(p.items[0],product,img(cut))])
        self.assertEqual(len(res["placed"]),1);self.assertEqual(res["total_inr"],199)
        self.assertNotEqual(res["before_png"],res["after_png"])
        with self.assertRaises(ValueError):compose(src,img(Image.new("RGB",(100,100),"black")),[])
    def test_blocked_region_and_bad_cutout(self):
        raw,photo,src,p=fixture()
        src.classification_png=base64.b64encode(img(Image.new("RGB",(100,100),"red"))).decode()
        cut=Image.new("RGB",(30,30),"white");ImageDraw.Draw(cut).rectangle((5,5,24,24),fill="red")
        res=compose(src,photo,[(p.items[0],parse_products(fake_products(),500)[0],img(cut))])
        self.assertFalse(res["placed"]);self.assertTrue(res["skipped"])
        with self.assertRaises(ValueError):cutout(img(Image.new("RGB",(30,30),"black")))
    def test_rejects_lifestyle_border_and_tiny_real_region(self):
        from app.shopping.preview import region_usable_for_preview
        from app.schemas.scene import BoundingBox
        lifestyle=Image.new("RGB",(60,60),(180,140,110))
        ImageDraw.Draw(lifestyle).rectangle((20,20,40,40),fill="white")
        with self.assertRaises(ValueError):cutout(img(lifestyle))
        self.assertFalse(region_usable_for_preview(BoundingBox(x_min=0,y_min=0,x_max=23,y_max=32),576,432))
        self.assertTrue(region_usable_for_preview(BoundingBox(x_min=0,y_min=0,x_max=195,y_max=39),576,432))
    def test_image_download_opt_in(self):
        async def go():
            async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r:httpx.Response(200,content=b"image",headers={"content-type":"image/png"}))) as c:
                u="https://m.media-amazon.com/a"
                with self.assertRaises(CatalogError):await fetch_image(u,False,c)
                self.assertEqual(await fetch_image(u,True,c),b"image")
        asyncio.run(go())

    def test_real_size_aspect_fit(self):
        from app.shopping.preview import preview_score
        from app.schemas.scene import BoundingBox
        b=BoundingBox(x_min=0,y_min=0,x_max=195,y_max=39)
        landscape=Image.new("RGBA",(195,39),"red")
        square=Image.new("RGBA",(100,100),"red")
        self.assertGreater(preview_score(landscape,b,576,432), preview_score(square,b,576,432))
        with self.assertRaises(ValueError):preview_score(Image.new("RGBA",(30,300),"red"),b,576,432)

    def test_no_selection_unchanged(self):
        _,photo,src,_=fixture()
        result=compose(src,photo,[])
        self.assertEqual(result["preview_status"],"no_safe_placement")
        self.assertEqual(result["before_png"],result["after_png"])

    def test_cached_image_without_network(self):
        import hashlib
        from unittest.mock import patch,AsyncMock
        from app.shopping.preview import product_image
        u="https://m.media-amazon.com/images/a.jpg"
        raw=img(Image.new("RGBA",(20,20),"red"))
        async def go():
            with patch("app.shopping.preview.fetch_image",new_callable=AsyncMock) as download:
                with self.assertRaises(CatalogError):await product_image(self.cache,u,False)
                download.assert_not_awaited()
                download.return_value=raw
                self.assertEqual(await product_image(self.cache,u,True),raw)
                self.assertEqual(await product_image(self.cache,u,False),raw)
                download.assert_awaited_once_with(u,True)
        asyncio.run(go())

    def test_corrupt_product_skips_preserves_photo(self):
        _,photo,src,p=fixture()
        res=compose(src,photo,[(p.items[0],parse_products(fake_products(),500)[0],b"not-an-image")])
        self.assertFalse(res["placed"])
        self.assertEqual(res["before_png"],res["after_png"])
        self.assertEqual(res["preview_status"],"no_safe_placement")
