"""Optional Phase 7/8 routes. Existing modules and environment untouched."""
from fastapi import APIRouter,Request,UploadFile,File,Form,HTTPException
from pydantic import BaseModel,Field
from starlette.concurrency import run_in_threadpool
from app.shopping.catalog import Catalog,CatalogSettings,CatalogError,validated_plan,slot_for
from app.shopping.preview import compose,cutout,product_image,preview_score,region_usable_for_preview
from app.schemas.design_intent import ProductRequirement
router=APIRouter(tags=["shopping"])
MAX_JSON=32*1024*1024

def catalog(request):
    s=request.app.state
    return Catalog(CatalogSettings(roomiq_unlimited_usage=s.settings.roomiq_unlimited_usage),s.cache,s.settings.roomiq_strict_free_tier_only)
async def inputs(spatial_file,plan_file):
    a=await spatial_file.read(MAX_JSON+1);b=await plan_file.read(512000+1)
    if len(a)>MAX_JSON or len(b)>512000:raise ValueError("Oversized artifact.")
    return validated_plan(a,b)

@router.post("/shopping/search")
async def search(request:Request,spatial_file:UploadFile=File(...),plan_file:UploadFile=File(...),
                 item_id:str=Form(...),requirement_index:int=Form(0),allow_live:bool=Form(False)):
    try:
        _,plan=await inputs(spatial_file,plan_file)
        _,req=slot_for(plan,item_id,requirement_index)
        return await catalog(request).search(req,allow_live)
    except CatalogError as exc:raise HTTPException(409,str(exc)) from exc
    except (ValueError,KeyError,TypeError,AttributeError) as exc:raise HTTPException(400,"Invalid spatial/design artifact or product requirement.") from exc

class CraftRequest(BaseModel):
    query:str=Field(min_length=2,max_length=120)
    maximum_budget_inr:int=Field(gt=0,le=100000,strict=True)
    allow_live:bool=False

@router.post("/shopping/craft")
async def craft(request:Request,body:CraftRequest):
    try:
        req=ProductRequirement(category="craft supplies",search_query=body.query,maximum_budget_inr=body.maximum_budget_inr,placement_surface="craft_supply")
        return await catalog(request).search(req,body.allow_live)
    except CatalogError as exc:raise HTTPException(409,str(exc)) from exc
    except ValueError as exc:raise HTTPException(400,"Invalid supply request.") from exc

class Pick(BaseModel):
    item_id:str
    asin:str=Field(pattern=r"^[A-Z0-9]{10}$")

class RenderRequest(BaseModel):
    picks:list[Pick]=Field(default_factory=list)
    allow_replacement:bool=False
    allow_image_fetch:bool=False

@router.post("/visualization/render")
async def render(request:Request,spatial_file:UploadFile=File(...),plan_file:UploadFile=File(...),
                 file:UploadFile=File(...),request_json:str=Form(...)):
    try:
        if len(request_json)>10000:raise ValueError("Oversized request.")
        src,plan=await inputs(spatial_file,plan_file)
        body=RenderRequest.model_validate_json(request_json)
        photo=await file.read(10*1024*1024+1)
        from app.perception.image_utils import validate_and_preprocess_image
        from app.perception.depth import check_alignment
        check_alignment(validate_and_preprocess_image(photo),src.scene)
        cat=catalog(request);selected=[];used=set();unavailable=[]
        for pick in body.picks:
            if pick.item_id in used:raise ValueError("Duplicate selection.")
            used.add(pick.item_id)
            item,req=slot_for(plan,pick.item_id,0)
            if item.action not in ("add","replace") or len(item.requirements)!=1:raise ValueError("Unsupported visualization action.")
            try:
                p=cat.select(req,pick.asin)
                raw=await product_image(cat.cache,p.image_url,cat.s.roomiq_catalog_image_fetch and body.allow_image_fetch)
            except CatalogError as exc:
                unavailable.append({"item_id":item.item_id,"reason":str(exc)})
                continue
            selected.append((item,p,raw))
        result=await run_in_threadpool(compose,src,photo,selected,body.allow_replacement)
        result["skipped"].extend(unavailable)
        return result
    except CatalogError as exc:raise HTTPException(409,str(exc)) from exc
    except (ValueError,KeyError,TypeError,AttributeError,OSError) as exc:raise HTTPException(400,"Invalid render request, photo or cached selection.") from exc

@router.post("/shopping/details")
async def details(request:Request,spatial_file:UploadFile=File(...),plan_file:UploadFile=File(...),
                  item_id:str=Form(...),asin:str=Form(...),requirement_index:int=Form(0),allow_live:bool=Form(False)):
    try:
        _,plan=await inputs(spatial_file,plan_file)
        _,req=slot_for(plan,item_id,requirement_index)
        return await catalog(request).details(req,asin,allow_live)
    except CatalogError as exc:raise HTTPException(409,str(exc)) from exc
    except (ValueError,KeyError,TypeError,AttributeError) as exc:raise HTTPException(400,"Invalid detail request.") from exc

@router.post("/shopping/bundle")
async def bundle(request:Request,spatial_file:UploadFile=File(...),plan_file:UploadFile=File(...),
                 check_image_suitability:bool=Form(True),allow_image_fetch:bool=Form(False)):
    """Cache-only automatic bundle; filters tiny regions and optional cutout suitability."""
    try:
        src,plan=await inputs(spatial_file,plan_file)
        regions={r.region_id:r for r in src.region_details}
        objects={o.id:o for o in src.scene.objects}
        cat=catalog(request);picks=[];used=set();missing=[];cards={}
        w,h=src.scene.image_width,src.scene.image_height
        for item in plan.items:
            if item.action not in ("add","replace") or len(item.requirements)!=1:continue
            req=item.requirements[0]
            if not cat.cached(req.search_query):
                missing.append({"item_id":item.item_id,"reason":"Search cache missing or expired; no live search made"});continue
            result=await cat.search(req)
            cards[item.item_id]=result["products"]
            if item.action=="add":
                reg=regions.get(item.region_id)
                if not reg or not region_usable_for_preview(reg.bbox_px_exclusive,w,h):
                    missing.append({"item_id":item.item_id,"reason":"Candidate region too small for useful placement"});continue
                bbox=reg.bbox_px_exclusive
            else:
                obj=objects.get(item.target_object_id)
                if not obj or obj.movable is not True:
                    missing.append({"item_id":item.item_id,"reason":"No confirmed movable replacement target"});continue
                bbox=obj.bbox
            chosen=None; best=None
            for prod in result["products"]:
                if not prod["image_url"] or prod["asin"] in used:continue
                if check_image_suitability:
                    try:
                        raw=await product_image(cat.cache,prod["image_url"],cat.s.roomiq_catalog_image_fetch and allow_image_fetch)
                        score=preview_score(cutout(raw),bbox,w,h)
                    except (CatalogError,ValueError,OSError):continue
                    if best is None or score>best:
                        best,chosen=score,prod
                else:
                    chosen=prod;break
            if chosen is None:
                missing.append({"item_id":item.item_id,"reason":"No eligible cached clean cutout fitting this region; image downloads require permission."});continue
            used.add(chosen["asin"]);picks.append({"item_id":item.item_id,"asin":chosen["asin"],"price_inr":chosen["price_inr"]})
        return {"picks":picks,"missing":missing,"products_by_item":cards,"total_inr":float(sum(p["price_inr"] for p in picks)),"requests":0,
                "image_suitability_checked":check_image_suitability,
                "notes":["Cache-only catalog search; optional Amazon CDN downloads require both settings and request permission.","2D aspect-ratio fit only; physical fit and relevance unverified."]}
    except ValueError as exc:raise HTTPException(400,"Invalid spatial/design artifact.") from exc
