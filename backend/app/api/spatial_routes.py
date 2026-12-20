"""Offline spatial endpoint: receives a saved Phase 2 artifact, not a new inference request."""
from fastapi import APIRouter, File, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool
from app.perception.spatial import analyze_spatial, MAX_JSON_BYTES
from app.schemas.spatial import SpatialResponse

router=APIRouter(tags=["perception"])

@router.post("/perception/spatial",response_model=SpatialResponse)
async def spatial_route(depth_file:UploadFile=File(...),file:UploadFile|None=File(None)):
    raw=await depth_file.read(MAX_JSON_BYTES+1)
    photo=await file.read(10*1024*1024+1) if file is not None else None
    try:
        return await run_in_threadpool(analyze_spatial,raw,photo)
    except ValueError as exc:
        # Never echo uploaded JSON/Pydantic input or provider secrets in errors.
        raise HTTPException(400,"Invalid, mismatched or unsupported Phase 2 artifact. Use the saved depth result and matching original photo (optional).") from exc
