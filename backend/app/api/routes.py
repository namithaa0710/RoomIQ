"""Phase 0 & Phase 1 API endpoints: system health, quota, cache, and SAM 3 segmentation."""

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from app.api.depth_routes import router as depth_router
from app.api.diy_routes import router as diy_router
from app.api.shopping_routes import router as shopping_router
from app.api.spatial_routes import router as spatial_router
from app.api.design_routes import router as design_router
from app import __version__
from app.perception.image_utils import ImageValidationError, validate_and_preprocess_image
from app.perception.sam3 import (
    RoboflowSAM3Client,
    SAM3ConfigurationError,
    SAM3InferenceError,
    SAM3_MAX_PROMPTS_PER_REQUEST,
)
from app.schemas.scene import SegmentationResponse
from app.api.editor_routes import remember_scene
from starlette.concurrency import run_in_threadpool
from app.perception.concept_discovery import GeminiConceptDiscovery
from app.perception.pipeline import dynamic_segment

router = APIRouter(prefix="/api/v1", tags=["system"])


@router.get("/health")
async def health_check(request: Request) -> dict:
    """Return service health, environment mode, and configured provider flags."""
    settings = request.app.state.settings
    if settings.roomiq_env in {"production", "staging"}:
        return {"status": "ok"}
    return {
        "status": "ok",
        "service": "RoomIQ",
        "version": __version__,
        "environment": settings.roomiq_env,
        "strict_free_tier_only": settings.roomiq_strict_free_tier_only,
        "require_gemini_consent": settings.roomiq_require_gemini_consent,
        "providers_configured": settings.configured_providers(),
    }


@router.get("/quota")
async def get_quota_status(request: Request) -> dict:
    """Return current server-side quota ledger state."""
    ledger = request.app.state.quota_ledger
    return ledger.get_state().model_dump(mode="json")


@router.get("/cache/stats")
async def get_cache_stats(request: Request) -> dict:
    """Return local SHA-256 artifact cache statistics."""
    cache = request.app.state.cache
    return cache.stats()


@router.post("/perception/segment", response_model=SegmentationResponse, tags=["perception"])
async def segment_room_image(
    request: Request,
    file: UploadFile = File(...),
    concepts: str | None = Form(default=None),
    min_confidence: float = Form(default=0.25),
    auto_discover: bool = Form(default=False),
    gemini_consent: bool = Form(default=False),
) -> SegmentationResponse:
    """Upload a room photo, preprocess/hash it, and run Roboflow SAM 3 segmentation."""
    if request.app.state.settings.roomiq_env in {"production","staging"} and not gemini_consent:
        raise HTTPException(400,"Accept photo processing before analyzing your room.")
    if auto_discover and concepts and concepts.strip():
        raise HTTPException(status_code=400, detail="Choose custom concepts or auto-discovery, not both.")
    raw_bytes = await file.read(10 * 1024 * 1024 + 1)
    try:
        preprocessed = await run_in_threadpool(validate_and_preprocess_image,raw_bytes)
        if request.app.state.settings.roomiq_env in {"production","staging"} and min(preprocessed.width,preprocessed.height)<256:
            raise ImageValidationError("Choose a larger room photo with a normal aspect ratio.")
    except ImageValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    concept_list: list[str] | None = None
    if concepts:
        parsed = [c.strip().lower() for c in concepts.split(",") if c.strip()]
        if parsed:
            if len(dict.fromkeys(parsed)) > SAM3_MAX_PROMPTS_PER_REQUEST:
                raise HTTPException(status_code=400, detail="Maximum 16 custom concepts.")
            concept_list = parsed

    client = RoboflowSAM3Client(
        settings=request.app.state.settings,
        cache=request.app.state.cache,
        quota_ledger=request.app.state.quota_ledger,
    )
    try:
        if auto_discover:
            discovery = GeminiConceptDiscovery(
                request.app.state.settings, request.app.state.cache, request.app.state.quota_ledger
            )
            result = await dynamic_segment(preprocessed, discovery, client,
                                         consent=gemini_consent, min_confidence=min_confidence)
        else:
            result = await client.segment_image(
            image=preprocessed,
            concepts=concept_list,
            min_confidence=min_confidence,
            )
        if request.app.state.settings.roomiq_env in {"production","staging"}:
            await run_in_threadpool(remember_scene,request,result.scene)
        return result
    except SAM3ConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except SAM3InferenceError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid perception parameters or geometry.") from exc


router.include_router(depth_router)


router.include_router(spatial_router)


router.include_router(design_router)
router.include_router(diy_router)
router.include_router(shopping_router)
from app.api.replacement_routes import router as replacement_router
router.include_router(replacement_router)

from app.api.editor_routes import router as editor_router
router.include_router(editor_router)

from app.api.flux_routes import router as flux_router
router.include_router(flux_router)

from app.api.voice_routes import router as voice_router
router.include_router(voice_router)

from app.api.voice_edit_routes import router as voice_edit_router
router.include_router(voice_edit_router)

from app.api.design_agent_routes import router as design_agent_router
router.include_router(design_agent_router)
