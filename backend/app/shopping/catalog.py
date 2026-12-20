"""Amazon India catalog via SerpApi. Cache-first, opt-in, no automatic retries."""
import json, re, sqlite3, time, math, logging
from pathlib import Path
from contextlib import closing
from datetime import datetime, timezone
from urllib.parse import urlsplit
from decimal import Decimal, InvalidOperation
import httpx
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from app.reasoning.design_intent import compact_scene, verify_previous, digest
from app.schemas.design_intent import DesignPlan, DesignRequest

# SerpApi uses a query-string credential; do not emit HTTPX INFO request URLs.
logging.getLogger("httpx").setLevel(logging.WARNING)

class CatalogSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    serpapi_api_key: str=""
    roomiq_serpapi_free_verified: bool=False
    roomiq_unlimited_usage: bool=True
    roomiq_serpapi_monthly_limit: int=Field(default=0,ge=0,le=250)
    roomiq_serpapi_live_test_limit: int=Field(default=0,ge=0,le=250)
    roomiq_catalog_image_fetch: bool=False

class CatalogError(Exception): pass

class Product(BaseModel):
    asin: str=Field(pattern=r"^[A-Z0-9]{10}$")
    title: str=Field(min_length=1,max_length=500)
    price_inr: float=Field(gt=0,le=10000000,allow_inf_nan=False)
    url: str
    image_url: str|None=None
    rating: float|None=Field(default=None,ge=0,le=5)
    dimensions_text: str|None=None
    physical_fit: str="unverified"

def image_url_ok(url):
    if not isinstance(url,str):return False
    try:
        p=urlsplit(url)
        return p.scheme=="https" and p.hostname in {"m.media-amazon.com","images-na.ssl-images-amazon.com","images-eu.ssl-images-amazon.com"} and p.port in (None,443) and not p.username and not p.password
    except ValueError:return False

def parse_products(data, cap):
    result=[];seen=set()
    for x in data.get("organic_results",[])[:80]:
        if not isinstance(x,dict):continue
        asin=str(x.get("asin","")).upper()
        if not re.fullmatch(r"[A-Z0-9]{10}",asin) or asin in seen:continue
        # Require explicit INR currency evidence; numeric-only/foreign offers are discarded.
        display=str(x.get("price",""))
        if not re.fullmatch(r"(?:₹|INR|Rs\.?)[\s]*[0-9,]+(?:\.[0-9]{1,2})?",display.strip(),re.I):continue
        try:
            price=Decimal(re.sub(r"[^0-9.]","",display))
            if not price.is_finite() or not 0<price<=cap:continue
            title=x.get("title")
            if not isinstance(title,str) or not title.strip():continue
            rating=x.get("rating")
            if not isinstance(rating,(int,float)) or not math.isfinite(rating) or not 0<=rating<=5:rating=None
            result.append(Product(asin=asin,title=title[:500],price_inr=float(price),
                url=f"https://www.amazon.in/dp/{asin}",image_url=x.get("thumbnail") if image_url_ok(x.get("thumbnail")) else None,rating=rating))
            seen.add(asin)
        except (ValueError,InvalidOperation):continue
    return result

def validated_plan(spatial_raw, plan_raw):
    src,e,key=compact_scene(spatial_raw)
    data=json.loads(plan_raw)
    plan=DesignPlan.model_validate(data.get("plan",data))
    verify_previous(DesignRequest(instruction="Product sourcing",budget_inr=plan.budget_inr,previous_plan=plan),e,key)
    return src,plan

def slot_for(plan,item_id,index):
    item=next((i for i in plan.items if i.item_id==item_id),None)
    if item is None or not 0<=index<len(item.requirements):raise ValueError("Invalid plan item or requirement.")
    return item,item.requirements[index]

def search_key(query):
    return digest(["serpapi-amazon-in-v1"," ".join(query.casefold().split())])

class Catalog:
    def __init__(self,settings,cache,strict=True,http=None):
        self.s,self.cache,self.strict,self.http=settings,cache,strict,http
        self.db=Path(cache.base_dir)/"serpapi_attempts.sqlite3"

    def reserve(self):
        if not(self.strict and self.s.roomiq_serpapi_free_verified and self.s.serpapi_api_key):raise CatalogError("Verify free SerpApi account and configure key first.")
        unlimited = self.s.roomiq_unlimited_usage
        if not unlimited and (not self.s.roomiq_serpapi_monthly_limit or not self.s.roomiq_serpapi_live_test_limit):
            raise CatalogError("Live search disabled.")
        with closing(sqlite3.connect(self.db,timeout=5)) as db,db:
            db.execute("CREATE TABLE IF NOT EXISTS calls (id INTEGER PRIMARY KEY, month TEXT NOT NULL)")
            db.execute("BEGIN IMMEDIATE")
            month=datetime.now(timezone.utc).strftime("%Y-%m")
            if not unlimited:
                n=db.execute("SELECT COUNT(*) FROM calls WHERE month=?",(month,)).fetchone()[0]
                total=db.execute("SELECT COUNT(*) FROM calls").fetchone()[0]
                if n>=self.s.roomiq_serpapi_monthly_limit or total>=self.s.roomiq_serpapi_live_test_limit:
                    raise CatalogError("Local SerpApi cap reached.")
            db.execute("INSERT INTO calls(month) VALUES(?)",(month,))

    def cached(self,query):
        data=self.cache.get("serpapi_amazon_in",search_key(query))
        if data and 0<=time.time()-data["at"]<3600:return data
        return None

    async def search(self,requirement,allow_live=False):
        query=requirement.search_query
        data=self.cached(query)
        requests=0
        if data is None:
            if not allow_live:raise CatalogError("No fresh cache entry; live permission required.")
            self.reserve();requests=1
            params={"engine":"amazon","amazon_domain":"amazon.in","k":query,"api_key":self.s.serpapi_api_key}
            try:
                if self.http:res=await self.http.get("https://serpapi.com/search.json",params=params,timeout=30,follow_redirects=False)
                else:
                    async with httpx.AsyncClient(timeout=30,follow_redirects=False) as client:res=await client.get("https://serpapi.com/search.json",params=params)
                if res.status_code!=200:raise CatalogError(f"SerpApi HTTP {res.status_code}; attempt counted, no retry.")
                raw=res.json()
                if raw.get("error") or not isinstance(raw.get("organic_results"),list):raise CatalogError("SerpApi returned no valid organic-result payload.")
                # Persist normalized records, not raw metadata that may contain key/query URLs.
                data={"at":time.time(),"products":[p.model_dump() for p in parse_products(raw,10000000)]}
                self.cache.set("serpapi_amazon_in",search_key(query),data)
            except (httpx.HTTPError,ValueError,TypeError,AttributeError) as exc:raise CatalogError("SerpApi request failed; attempt counted, no retry.") from exc
        products=[Product.model_validate(p) for p in data["products"]]
        products=[p for p in products if p.price_inr<=requirement.maximum_budget_inr]
        # Keep provider organic relevance order, not popularity-only ranking.
        return {"products":[p.model_dump() for p in products[:8]],"provider":"serpapi","marketplace":"amazon.in","requests":requests,"cache_hit":not requests,"fetched_at":datetime.fromtimestamp(data["at"],timezone.utc).isoformat(),"notes":["Price snapshot, shipping excluded; verify on Amazon.","Search relevance and physical fit are unverified; dimensions are not available in this search response."]}

    def select(self,requirement,asin):
        data=self.cached(requirement.search_query)
        if not data:raise CatalogError("Search snapshot expired or missing; refresh explicitly first.")
        p=next((Product.model_validate(x) for x in data["products"] if x["asin"]==asin),None)
        if p is None or p.price_inr>requirement.maximum_budget_inr:raise ValueError("Product not found in eligible cached search results.")
        return p

    async def details(self,requirement,asin,allow_live=False):
        self.select(requirement,asin)
        key=digest(["serpapi-product-in-v1",asin])
        data=self.cache.get("serpapi_amazon_details",key);requests=0
        if not data or not 0<=time.time()-data["at"]<3600:
            if not allow_live:raise CatalogError("No cached product details; explicit permission required.")
            self.reserve();requests=1
            params={"engine":"amazon_product","amazon_domain":"amazon.in","asin":asin,"api_key":self.s.serpapi_api_key}
            try:
                if self.http:r=await self.http.get("https://serpapi.com/search.json",params=params,timeout=30,follow_redirects=False)
                else:
                    async with httpx.AsyncClient(timeout=30,follow_redirects=False) as c:r=await c.get("https://serpapi.com/search.json",params=params)
                if r.status_code!=200:raise CatalogError(f"SerpApi HTTP {r.status_code}; no retry.")
                payload=r.json()
                if payload.get("error"):raise CatalogError("Product details unavailable.")
                d=payload.get("product_details",{})
                if not isinstance(d,dict):d={}
                dim=d.get("product_dimensions") or d.get("dimensions")
                data={"at":time.time(),"dimensions_text":str(dim)[:500] if isinstance(dim,str) else None}
                self.cache.set("serpapi_amazon_details",key,data)
            except (httpx.HTTPError,ValueError,AttributeError,TypeError) as exc:raise CatalogError("Product detail request failed; no retry.") from exc
        return {"asin":asin,"dimensions_text":data["dimensions_text"],"requests":requests,"cache_hit":not requests,"fit_status":"unverified","note":"Raw listing dimensions, may describe packaging. No metric fit claim."}
