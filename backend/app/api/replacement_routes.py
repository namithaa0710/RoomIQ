"""Replacement-only routes: one target and at most one search per explicit action."""
import json
from fastapi import APIRouter, HTTPException, Request, UploadFile, File, Form
from starlette.concurrency import run_in_threadpool
from app.api.shopping_routes import catalog
from app.shopping.catalog import CatalogError
from app.shopping.preview import product_image
from app.shopping.replacement import (
    scene_from, targets, requirement, matches, canonical_room, render_candidate,
    response, ReplacementRequest,
)
router=APIRouter(tags=["replacement"])
MAX_JSON=32*1024*1024

async def read_scene(file):
    raw=await file.read(MAX_JSON+1)
    if len(raw)>MAX_JSON: raise ValueError("Oversized scene.")
    return await run_in_threadpool(scene_from,raw)

@router.post("/replacement/targets")
async def list_targets(scene_file:UploadFile=File(...)):
    try:
        scene=await read_scene(scene_file)
        return {"targets":await run_in_threadpool(targets,scene),"requests":0}
    except (ValueError,TypeError,AttributeError) as exc:
        raise HTTPException(400,"Invalid RoomScene artifact.") from exc

@router.post("/replacement/search")
async def replacement_search(request:Request,scene_file:UploadFile=File(...),
                             request_json:str=Form(...),allow_live:bool=Form(False)):
    try:
        if len(request_json)>4096: raise ValueError("Oversized request.")
        scene=await read_scene(scene_file)
        body=ReplacementRequest.model_validate_json(request_json)
        _,req=await run_in_threadpool(requirement,scene,body)
        result=await catalog(request).search(req,allow_live)
        result["products"]=[p for p in result["products"] if matches(req.category,p["title"])]
        result["query"]=req.search_query
        result["notes"].append("Category title filter only; actual product identity and fit require user review.")
        return result
    except CatalogError as exc: raise HTTPException(409,str(exc)) from exc
    except (ValueError,TypeError,AttributeError) as exc: raise HTTPException(400,str(exc)) from exc

@router.post("/replacement/render")
async def replacement_render(request:Request,scene_file:UploadFile=File(...),file:UploadFile=File(...),
                             request_json:str=Form(...),asin:str|None=Form(None),allow_image_fetch:bool=Form(False)):
    try:
        if len(request_json)>4096: raise ValueError("Oversized request.")
        scene=await read_scene(scene_file)
        body=ReplacementRequest.model_validate_json(request_json)
        obj,req=await run_in_threadpool(requirement,scene,body)
        photo=await file.read(10*1024*1024+1)
        base=await run_in_threadpool(canonical_room,scene,photo)
        cat=catalog(request)
        try: listing=await cat.search(req,False)
        except CatalogError as exc: return response(base,skipped=[{"reason":str(exc)}])
        eligible=[p for p in listing["products"] if matches(req.category,p["title"])]
        if asin is not None: eligible=[p for p in eligible if p["asin"]==asin]
        # Bound image downloads to three per explicit render. No catalog API calls here.
        best=None; failures=[]
        for row in eligible[:3]:
            try:
                p=cat.select(req,row["asin"])
                raw=await product_image(cat.cache,p.image_url,cat.s.roomiq_catalog_image_fetch and allow_image_fetch)
                after,meta,score=await run_in_threadpool(render_candidate,scene,base,obj,p,raw)
                if best is None or score>best[2]: best=(after,meta,score)
            except (CatalogError,ValueError,OSError) as exc:
                failures.append({"asin":row["asin"],"reason":str(exc)})
        if best is None and not failures: failures.append({"reason":"No matching cached products for this object and budget."})
        return response(base,best[0] if best else None,best[1] if best else None,failures)
    except (ValueError,TypeError,AttributeError,OSError) as exc:
        raise HTTPException(400,str(exc)) from exc
