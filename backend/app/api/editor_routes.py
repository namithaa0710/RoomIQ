"""Offline-only room editor preparation, no providers or quota writes."""
import json
from pathlib import Path
from fastapi import APIRouter, File, HTTPException, UploadFile, Request
from starlette.concurrency import run_in_threadpool
from app.schemas.scene import RoomScene
from app.perception.image_utils import validate_and_preprocess_image
from app.perception.depth import check_alignment
from app.perception.editor import editor_index
from app.reasoning.design_intent import digest

router = APIRouter(tags=["room-editor"])
ROOT = Path(__file__).resolve().parents[3]
SAMPLES = {"living_room":"Living room","bed_room":"Bedroom","study_room":"Study room"}
MAX_SCENE = 32*1024*1024

def scene_key(scene):
    return digest(scene.model_dump(mode="json"))


def remember_scene(request,scene):
    request.app.state.cache.set("studio_verified_scene",scene_key(scene),{"verified":True})


def require_scene(request,scene):
    settings=getattr(request.app.state,"settings",None) if request is not None else None
    if settings is not None and settings.roomiq_env in {"production","staging"}:
        if not request.app.state.cache.get("studio_verified_scene",scene_key(scene)):
            raise ValueError("Room analysis expired or changed. Analyze the photo again.")


def prepare(raw, photo, request=None):
    if len(raw)>MAX_SCENE: raise ValueError("Scene file too large.")
    data = json.loads(raw)
    scene = RoomScene.model_validate(data.get("scene",data))
    require_scene(request,scene)
    image = validate_and_preprocess_image(photo)
    check_alignment(image,scene)
    return {"scene_id":scene.scene_id,"image_sha256":scene.image_sha256,
            "width":image.width,"height":image.height,"image_base64":image.base64_str,
            **editor_index(scene)}

@router.post("/editor/prepare")
async def prepare_editor(request:Request,scene_file:UploadFile=File(...),file:UploadFile=File(...)):
    try:
        raw=await scene_file.read(MAX_SCENE+1)
        photo=await file.read(10*1024*1024+1)
        return await run_in_threadpool(prepare,raw,photo,request)
    except (ValueError,TypeError,AttributeError,OSError) as exc:
        raise HTTPException(400,"Invalid scene or original photo mismatch. Use the exact photo that was segmented.") from exc

@router.get("/editor/examples")
def examples():
    return [{"id":k,"label":v} for k,v in SAMPLES.items()
            if (ROOT/"room_test_images"/f"{k}.jpeg").is_file()
            and (ROOT/"test_results"/"phase_1b"/f"{k}_dynamic_result.json").is_file()]

@router.get("/editor/examples/{name}")
def example(name:str):
    if name not in SAMPLES: raise HTTPException(404,"Unknown example.")
    try:
        return prepare((ROOT/"test_results"/"phase_1b"/f"{name}_dynamic_result.json").read_bytes(),
                       (ROOT/"room_test_images"/f"{name}.jpeg").read_bytes())
    except FileNotFoundError as exc: raise HTTPException(404,"Example unavailable.") from exc
    except ValueError as exc: raise HTTPException(400,"Example photo does not match saved scene.") from exc

# Phase 8R.2: selected IDs are resolved against the source scene server-side.
from fastapi import Form, Request
from app.editor.powerpaint import status as powerpaint_status, ModelUnavailable
from app.editor.removal import RemovalSelection, build_mask, render, encode_png, reconstruction_prompt
from PIL import Image
import numpy as np

@router.get("/editor/removal/status")
def removal_status():
    return powerpaint_status()

def _remove(raw,photo,body,cache,mask_only):
    if len(raw)>MAX_SCENE:raise ValueError("Scene file too large.")
    data=json.loads(raw)
    scene=RoomScene.model_validate(data.get("scene",data))
    canonical=validate_and_preprocess_image(photo)
    check_alignment(canonical,scene)
    if mask_only:
        mask,meta=build_mask(scene,body)
        prompt,negative,targets=reconstruction_prompt(scene,body)
        return {"prompt":prompt,"negative_prompt":negative,"selected_categories":targets,"mask_png":encode_png(Image.fromarray(mask.astype(np.uint8)*255)),
                "image_sha256":scene.image_sha256,"external_requests":0,**meta}
    return render(scene,canonical,body,cache=cache)

@router.post("/editor/removal")
async def remove_objects(request:Request,selection_json:str=Form(...),example_id:str|None=Form(None),
                         scene_file:UploadFile|None=File(None),file:UploadFile|None=File(None),mask_only:bool=Form(False)):
    try:
        if len(selection_json)>64*1024:raise ValueError("Selection too large.")
        body=RemovalSelection.model_validate_json(selection_json)
        if example_id is not None:
            if example_id not in SAMPLES or scene_file or file:raise ValueError("Invalid example or mixed sources.")
            raw=(ROOT/"test_results"/"phase_1b"/f"{example_id}_dynamic_result.json").read_bytes()
            photo=(ROOT/"room_test_images"/f"{example_id}.jpeg").read_bytes()
        else:
            if not scene_file or not file:raise ValueError("Original photo and scene file are required.")
            raw=await scene_file.read(MAX_SCENE+1)
            photo=await file.read(10*1024*1024+1)
        return await run_in_threadpool(_remove,raw,photo,body,getattr(request.app.state,"cache",None),mask_only)
    except ModelUnavailable as exc:
        raise HTTPException(503,str(exc)) from exc
    except (ValueError,TypeError,AttributeError,OSError) as exc:
        raise HTTPException(400,str(exc)[:500]) from exc


@router.get("/editor/examples/{name}/spatial")
def example_spatial(name: str):
    """Return only the matching bundled Phase 3 example, no live inference."""
    from fastapi.responses import FileResponse
    if name not in SAMPLES:
        raise HTTPException(404, "Unknown example.")
    path = ROOT / "test_results" / "phase_3" / f"{name}_spatial_result.json"
    if not path.is_file():
        raise HTTPException(404, "Spatial example unavailable.")
    return FileResponse(path, media_type="application/json")
