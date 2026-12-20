"""Phase 2 routes; include this router in the existing /api/v1 router."""
import json
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from pydantic import ValidationError
from app.core.quota import QuotaExhaustedError
from app.perception.depth import (RoboflowDepthClient, DepthError, DepthCacheMiss,
    DepthConfigurationError, DepthBudgetError)
from app.perception.image_utils import validate_and_preprocess_image, ImageValidationError
from app.schemas.scene import RoomScene, DepthResponse

router = APIRouter(tags=["perception"])
MAX_SCENE_BYTES = 16 * 1024 * 1024


def parse_scene(raw: bytes) -> RoomScene:
    if len(raw) > MAX_SCENE_BYTES:
        raise ValueError("Scene exceeds size limit.")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("Expected RoomScene JSON.")
    # Accept a saved Phase 1B SegmentationResponse or a bare RoomScene.
    return RoomScene.model_validate(data.get("scene", data))


@router.post("/perception/depth", response_model=DepthResponse)
async def depth_route(request: Request, file: UploadFile = File(...),
                      scene_file: UploadFile = File(...), allow_live: bool = Form(False)):
    try:
        image = validate_and_preprocess_image(await file.read(10 * 1024 * 1024 + 1))
        scene = parse_scene(await scene_file.read(MAX_SCENE_BYTES + 1))
        state = request.app.state
        return await RoboflowDepthClient(state.settings, state.cache, state.quota_ledger).estimate(
            image, scene, allow_live=allow_live)
    except (ImageValidationError, ValidationError, ValueError) as exc:
        # Avoid including the uploaded JSON contents in validation errors.
        detail = str(exc) if type(exc) is ValueError and str(exc).startswith("Image SHA-256") else "Invalid image or RoomScene JSON."
        raise HTTPException(400, detail) from exc
    except DepthCacheMiss as exc:
        raise HTTPException(409, str(exc)) from exc
    except (QuotaExhaustedError, DepthBudgetError) as exc:
        raise HTTPException(429, str(exc)) from exc
    except DepthConfigurationError as exc:
        raise HTTPException(503, str(exc)) from exc
    except DepthError as exc:
        raise HTTPException(502, str(exc)) from exc
