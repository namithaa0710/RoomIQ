import base64
import httpx
import respx
from fastapi.testclient import TestClient
from app.main import create_app
from app.editor.flux import MODEL
from tests.unit.test_flux_editor import sample,image

def test_flux_api_upload_and_replay(test_settings):
    s=test_settings.model_copy(update={"cloudflare_account_id":"a"*32,"cloudflare_api_token":"mock-token",
        "roomiq_flux_free_tier_verified":True,"roomiq_flux_live_attempt_limit":1,
        "roomiq_cloudflare_verified_remaining_neurons":10000})
    photo,scene,sel=sample()
    files={"file":("room.png",photo),"scene_file":("scene.json",scene.model_dump_json()),"product_file":("product.png",image((300,300),"green"))}
    data={"selection_json":sel.model_dump_json(),"allow_live":"true","cloudflare_consent":"true"}
    raw=image((800,600),"blue")
    with TestClient(create_app(s)) as c, respx.mock as mock:
        route=mock.post(f"https://api.cloudflare.com/client/v4/accounts/{'a'*32}/ai/run/{MODEL}").mock(
            return_value=httpx.Response(200,content=raw,headers={"content-type":"image/png"}))
        assert c.get("/api/v1/editor/flux/status").json()["live_configured"]
        r=c.post("/api/v1/editor/flux/render",files=files,data={**data,"cloudflare_consent":"false"})
        assert r.status_code==409 and not route.called
        r=c.post("/api/v1/editor/flux/render",files=files,data=data)
        assert r.status_code==200,r.text[:300]
        d=r.json();assert base64.b64decode(d["output_base64"])==raw
        assert d["mode"]=="replace" and d["outside_mask_changed_fraction"]==1
        r=c.post("/api/v1/editor/flux/render",files=files,data={**data,"allow_live":"false","cloudflare_consent":"false"})
        assert r.status_code==200 and r.json()["cache_hit"] and route.call_count==1

def test_flux_catalog_category(client,monkeypatch):
    photo,scene,sel=sample()
    class CatalogStub:
        async def search(self,req,allow_live):
            assert req.category=="blanket" and req.search_query=="blue blanket" and not allow_live
            return {"products":[{"title":"Blue knit blanket"},{"title":"Sofa cover"}],"requests":0}
    monkeypatch.setattr("app.api.flux_routes.catalog",lambda _:CatalogStub())
    r=client.post("/api/v1/editor/flux/search",data={"selection_json":sel.model_dump_json(),"style":"blue"},
                  files={"file":("room.png",photo),"scene_file":("scene.json",scene.model_dump_json())})
    assert r.status_code==200,r.text[:300]
    assert len(r.json()["products"])==1

def test_flux_catalog_selected_product_to_model(test_settings,monkeypatch):
    from app.shopping.catalog import Product
    from types import SimpleNamespace
    s=test_settings.model_copy(update={"cloudflare_account_id":"a"*32,"cloudflare_api_token":"mock-token",
        "roomiq_flux_free_tier_verified":True,"roomiq_flux_live_attempt_limit":1,
        "roomiq_cloudflare_verified_remaining_neurons":10000})
    photo,scene,sel=sample()
    product=Product(asin="B000TEST01",title="Mock blue blanket",price_inr=1500,
        url="https://www.amazon.in/dp/B000TEST01",image_url="https://m.media-amazon.com/images/mock.png")
    class Stub:
        cache=None
        s=SimpleNamespace(roomiq_catalog_image_fetch=False)
        def select(self,req,asin):
            assert req.category=="blanket" and req.maximum_budget_inr==2000 and asin==product.asin
            return product
    async def cached_product(cache,url,allow_download):
        assert url==product.image_url and not allow_download
        return image((350,350),"blue")
    monkeypatch.setattr("app.api.flux_routes.catalog",lambda _:Stub())
    monkeypatch.setattr("app.api.flux_routes.product_image",cached_product)
    with TestClient(create_app(s)) as c,respx.mock as mock:
        route=mock.post(f"https://api.cloudflare.com/client/v4/accounts/{'a'*32}/ai/run/{MODEL}").mock(
            return_value=httpx.Response(200,json={"success":True,"result":{"image":base64.b64encode(image()).decode()}}))
        r=c.post("/api/v1/editor/flux/render",
            files={"file":("room.png",photo),"scene_file":("scene.json",scene.model_dump_json())},
            data={"selection_json":sel.model_dump_json(),"asin":product.asin,"budget_inr":"2000",
                  "allow_live":"true","cloudflare_consent":"true"})
        assert r.status_code==200,r.text[:300]
        assert r.json()["product"]["asin"]==product.asin and route.call_count==1
        assert b'name="input_image_2"' in route.calls[0].request.content
