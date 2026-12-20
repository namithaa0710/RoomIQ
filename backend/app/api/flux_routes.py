"""One explicit FLUX edit, with optional user-uploaded or catalog-selected product."""
import re
from PIL import Image
from fastapi import APIRouter, Request, Form, UploadFile, File, HTTPException
from starlette.concurrency import run_in_threadpool
from app.api.editor_routes import ROOT,SAMPLES,MAX_SCENE
from app.api.shopping_routes import catalog
from app.editor.removal import RemovalSelection, build_mask
from app.editor.flux import MODEL, prepare, render_flux, live_guard, FluxUnavailable, FluxFailure
from app.perception.image_utils import validate_and_preprocess_image
from app.perception.depth import check_alignment
from app.perception.editor import editor_index
from app.shopping.replacement import category_for,matches,scene_from
from app.shopping.catalog import CatalogError
from app.shopping.preview import product_image
from app.schemas.design_intent import ProductRequirement

router=APIRouter(tags=["flux-editor"])

@router.get("/editor/flux/status")
def status(request:Request):
    return {"model":MODEL,"live_configured":live_guard(request.app.state.settings)}

async def inputs(selection_json,example_id,scene_file,file):
    if len(selection_json)>65536: raise ValueError("Selection too large.")
    selection=RemovalSelection.model_validate_json(selection_json)
    if example_id:
        if example_id not in SAMPLES or scene_file or file: raise ValueError("Invalid example or mixed inputs.")
        raw=(ROOT/"test_results"/"phase_1b"/f"{example_id}_dynamic_result.json").read_bytes()
        photo=(ROOT/"room_test_images"/f"{example_id}.jpeg").read_bytes()
    else:
        if not scene_file or not file: raise ValueError("Matching scene and original photo required.")
        raw=await scene_file.read(MAX_SCENE+1)
        photo=await file.read(10*1024*1024+1)
    if len(raw)>MAX_SCENE: raise ValueError("Scene too large.")
    scene=scene_from(raw)
    check_alignment(validate_and_preprocess_image(photo),scene)
    return scene,photo,selection

def product_requirement(scene,selection,budget,style):
    if len(selection.selected_ids)!=1: raise ValueError("Select exactly one object to replace.")
    build_mask(scene,selection)
    entry=next(e for e in editor_index(scene)["objects"] if e["id"]==selection.selected_ids[0])
    category=category_for(entry["category"])
    if not category: raise ValueError("No audited Amazon category for this object. Use a product photo instead.")
    if not 1<=budget<=10000000 or (style and not re.fullmatch(r"[\w -]{1,60}",style)):
        raise ValueError("Invalid budget or style.")
    return ProductRequirement(category=category,search_query=" ".join(x for x in (style.strip(),category) if x),
                              style=style,maximum_budget_inr=budget,placement_surface="existing_location")

@router.post("/editor/flux/search")
async def search(request:Request,selection_json:str=Form(...),example_id:str|None=Form(None),
                 scene_file:UploadFile|None=File(None),file:UploadFile|None=File(None),
                 budget_inr:int=Form(5000),style:str=Form(""),allow_live:bool=Form(False)):
    try:
        scene,_,selection=await inputs(selection_json,example_id,scene_file,file)
        req=await run_in_threadpool(product_requirement,scene,selection,budget_inr,style)
        result=await catalog(request).search(req,allow_live)
        result["products"]=[p for p in result["products"] if matches(req.category,p["title"])]
        return result
    except CatalogError as exc: raise HTTPException(409,str(exc)) from exc
    except (ValueError,OSError,TypeError) as exc: raise HTTPException(400,str(exc)[:300]) from exc

@router.post("/editor/flux/render")
async def render(request:Request,selection_json:str=Form(...),example_id:str|None=Form(None),
                 scene_file:UploadFile|None=File(None),file:UploadFile|None=File(None),
                 product_file:UploadFile|None=File(None),asin:str|None=Form(None),
                 budget_inr:int=Form(5000),style:str=Form(""),allow_image_fetch:bool=Form(False),
                 allow_live:bool=Form(False),cloudflare_consent:bool=Form(False)):
    try:
        scene,photo,selection=await inputs(selection_json,example_id,scene_file,file)
        if product_file and asin: raise ValueError("Choose either an uploaded product or an Amazon listing.")
        product=None; listing=None
        if product_file or asin:
            if len(selection.selected_ids)!=1: raise ValueError("Select one object for replacement.")
            await run_in_threadpool(build_mask,scene,selection)
        if product_file:
            product=await product_file.read(8*1024*1024+1)
            if not product: raise ValueError("Empty product photo.")
        elif asin:
            req=await run_in_threadpool(product_requirement,scene,selection,budget_inr,style)
            cat=catalog(request)
            p=cat.select(req,asin)
            if not matches(req.category,p.title): raise ValueError("Product category does not match.")
            enabled=cat.s.roomiq_catalog_image_fetch and allow_image_fetch and allow_live and cloudflare_consent and live_guard(request.app.state.settings)
            product=await product_image(cat.cache,p.image_url,enabled)
            listing={"asin":p.asin,"title":p.title,"price_inr":p.price_inr,"url":p.url}
        prepared=await run_in_threadpool(prepare,scene,photo,selection,product)
        s=request.app.state
        result=await render_flux(s.settings,s.cache,s.quota_ledger,prepared,selection.seed,allow_live,cloudflare_consent)
        result["product"]=listing
        return result
    except (FluxUnavailable,CatalogError) as exc: raise HTTPException(409,str(exc)) from exc
    except FluxFailure as exc: raise HTTPException(502,str(exc)) from exc
    except (ValueError,OSError,TypeError,AttributeError,Image.DecompressionBombWarning,Image.DecompressionBombError) as exc: raise HTTPException(400,str(exc)[:300]) from exc
