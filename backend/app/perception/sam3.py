"""Roboflow Serverless SAM 3 concept segmentation client and RoomScene parser."""

import hashlib
import json
import math
import time
from typing import Any

import httpx

from app.config import Settings
from app.perception.object_policy import mobility, FIXED
from app.core.cache import LocalArtifactCache
from app.core.quota import QuotaExhaustedError, QuotaLedger
from app.perception.image_utils import PREPROCESS_VERSION, PreprocessedImage
from app.schemas.scene import (
    BoundingBox,
    DetectedObject,
    Point2D,
    ProvenanceRecord,
    RoomScene,
    SegmentationResponse,
    Surface,
    SurfaceType,
)

SAM3_CREDIT_COST_PER_IMAGE = 0.0005  # 0.5 credits per 1,000 images
SAM3_MAX_PROMPTS_PER_REQUEST = 16

DEFAULT_SAM3_CONCEPTS: list[str] = [
    "wall",
    "floor",
    "ceiling",
    "window",
    "door",
    "sofa",
    "table",
    "chair",
    "bed",
    "cabinet",
    "desk",
    "television",
    "lamp",
    "plant",
    "rug",
    "outlet",
]

SURFACE_CONCEPTS: set[str] = {"wall", "floor", "ceiling", "window", "door"}
DECORATION_CONCEPTS: set[str] = {"lamp", "plant", "rug", "painting", "curtain", "mirror"}
IMMOVABLE_OBSTACLES: set[str] = set(FIXED)


class SAM3ConfigurationError(RuntimeError):
    """Raised when Roboflow API credentials are missing."""


class SAM3InferenceError(RuntimeError):
    """Raised when Roboflow SAM 3 returns an unexpected HTTP or payload error."""


RAW_CACHE_NAMESPACE = "sam3_raw_v2"


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _pair(value: Any) -> bool:
    if isinstance(value, dict):
        return _number(value.get("x")) and _number(value.get("y"))
    return isinstance(value, (list, tuple)) and len(value) == 2 and all(_number(v) for v in value)


def _area(points: list[Point2D]) -> float:
    return abs(sum(a.x * b.y - b.x * a.y for a, b in zip(points, points[1:] + points[:1]))) / 2


def _extract_all_polygons(raw_mask: Any, width: int, height: int) -> list[list[Point2D]]:
    """Keep all polygon components without joining them by artificial edges."""
    if not isinstance(raw_mask, (list, tuple)) or not raw_mask:
        return []
    if all(_number(v) for v in raw_mask):
        if len(raw_mask) % 2:
            return []
        pairs = list(zip(raw_mask[::2], raw_mask[1::2]))
    elif all(_pair(v) for v in raw_mask):
        pairs = [(v["x"], v["y"]) if isinstance(v, dict) else v for v in raw_mask]
    else:
        return [ring for item in raw_mask for ring in _extract_all_polygons(item, width, height)]
    points = [
        Point2D(x=max(0.0, min(float(width), float(x))),
                y=max(0.0, min(float(height), float(y))))
        for x, y in pairs
    ]
    if len(points) > 1 and points[0] == points[-1]:
        points.pop()
    return [points] if len(points) >= 3 and _area(points) > 0 else []


def _normalize_points(points, width, height):
    return [Point2D(x=p.x / width, y=p.y / height) for p in points]


def _bbox_from_points(points, width, height):
    bbox = BoundingBox(
        x_min=min(p.x for p in points), y_min=min(p.y for p in points),
        x_max=max(p.x for p in points), y_max=max(p.y for p in points),
    )
    return bbox, BoundingBox(x_min=bbox.x_min / width, y_min=bbox.y_min / height,
                             x_max=bbox.x_max / width, y_max=bbox.y_max / height)


def _sanitized_payload(raw: Any) -> dict:
    """Keep the provider prediction envelope, excluding unrelated metadata/secrets."""
    if not isinstance(raw, dict) or not isinstance(raw.get("prompt_results"), list):
        raise SAM3InferenceError("Invalid SAM 3 response envelope.")
    results = []
    for entry in raw["prompt_results"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("predictions"), list):
            raise SAM3InferenceError("Invalid SAM 3 prompt result.")
        echo = entry.get("echo")
        text = echo.get("text") if isinstance(echo, dict) else echo
        preds = []
        for pred in entry["predictions"]:
            if not isinstance(pred, dict):
                raise SAM3InferenceError("Invalid SAM 3 prediction.")
            # Geometry-only prediction data; do not archive headers or echoed images.
            preds.append({"confidence": pred.get("confidence"), "masks": pred.get("masks")})
        results.append({"echo": {"text": text} if isinstance(text, str) else None,
                        "predictions": preds})
    return {"prompt_results": results}


def parse_sam3_response(raw_json: dict[str, Any], image: PreprocessedImage,
                        concepts: list[str], min_confidence: float = 0.25) -> RoomScene:
    if not _number(min_confidence) or not 0 <= min_confidence <= 1:
        raise ValueError("min_confidence must be in [0,1].")
    surfaces, objects = [], []
    counts: dict[str, int] = {}
    payload = _sanitized_payload(raw_json)
    for idx, result in enumerate(payload["prompt_results"]):
        echo = result.get("echo")
        concept = (echo or {}).get("text", "") or (concepts[idx] if idx < len(concepts) else "")
        concept = concept.strip().lower()
        if concept not in concepts:
            raise SAM3InferenceError("Unexpected or unidentified SAM 3 concept.")
        for pred in result["predictions"]:
            confidence = pred["confidence"]
            if not _number(confidence) or not 0 <= confidence <= 1:
                raise SAM3InferenceError("Invalid or missing SAM 3 confidence.")
            if confidence < min_confidence:
                continue
            polygons = _extract_all_polygons(pred["masks"], image.width, image.height)
            if not polygons:
                raise SAM3InferenceError("Accepted prediction contains no valid polygon.")
            # One prediction = one instance; all its polygons belong to that entity.
            normalized = [_normalize_points(r, image.width, image.height) for r in polygons]
            bbox, norm_bbox = _bbox_from_points([p for r in polygons for p in r], image.width, image.height)
            primary_idx = max(range(len(polygons)), key=lambda i: _area(polygons[i]))
            counts[concept] = counts.get(concept, 0) + 1
            common = dict(polygon_px=polygons[primary_idx], polygon_norm=normalized[primary_idx],
                          polygons_px=polygons, polygons_norm=normalized,
                          bbox=bbox, bbox_norm=norm_bbox, confidence=float(confidence))
            if concept in SURFACE_CONCEPTS:
                surfaces.append(Surface(id=f"surf-{concept}-{counts[concept]}", type=concept, **common))
            else:
                movable = mobility(concept)
                objects.append(DetectedObject(
                    id=f"obj-{concept}-{counts[concept]}", category=concept,
                    mask_ref=None, movable=movable, obstacle=True,
                    occupancy_status="occupied", is_decoration=concept in DECORATION_CONCEPTS,
                    **common,
                ))
    return RoomScene(
        scene_id=f"scene-{image.sha256[:12]}", image_sha256=image.sha256,
        image_width=image.width, image_height=image.height,
        original_width=image.original_width or image.width,
        original_height=image.original_height or image.height,
        raw_image_width=image.raw_image_width, raw_image_height=image.raw_image_height,
        original_exif_orientation=image.original_exif_orientation,
        source_to_processed_scale_x=image.source_to_processed_scale_x,
        source_to_processed_scale_y=image.source_to_processed_scale_y,
        surfaces=surfaces, objects=objects, scale_status="estimated",
        provenance=[ProvenanceRecord(provider="roboflow", model="sam3/concept_segment")],
    )


def _digest(data: dict) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class RoboflowSAM3Client:
    def __init__(self, settings: Settings, cache: LocalArtifactCache, quota_ledger: QuotaLedger,
                 http_client: httpx.AsyncClient | None = None) -> None:
        self.settings = settings
        self.cache = cache
        self.quota_ledger = quota_ledger
        self._http_client = http_client

    async def segment_image(self, image: PreprocessedImage, concepts: list[str] | None = None,
                            min_confidence: float = 0.25) -> SegmentationResponse:
        requested = DEFAULT_SAM3_CONCEPTS if concepts is None else concepts
        selected = list(dict.fromkeys(c.strip().lower() for c in requested if c.strip()))
        if not selected or len(selected) > SAM3_MAX_PROMPTS_PER_REQUEST:
            raise ValueError("Supply 1 to 16 distinct, nonempty concepts.")
        if not _number(min_confidence) or not 0 <= min_confidence <= 1:
            raise ValueError("Invalid confidence threshold.")
        raw_key = _digest(dict(image=image.sha256, endpoint=self.settings.roboflow_sam3_endpoint,
                               concepts=selected, format="polygon", preprocessing=PREPROCESS_VERSION))
        # Provider result is independent of local confidence threshold and parser.
        raw = self.cache.get(RAW_CACHE_NAMESPACE, raw_key)
        if raw is not None:
            scene = parse_sam3_response(raw, image, selected, min_confidence)
            self.quota_ledger.record_usage("roboflow", requests=1, credits=0.0, cache_hit=True)
            return SegmentationResponse(scene=scene, cache_hit=True, raw_cache_hit=True,
                                        concepts_requested=selected)
        if not self.settings.roboflow_api_key:
            raise SAM3ConfigurationError("ROBOFLOW_API_KEY is not configured.")
        quota = self.quota_ledger.check_quota("roboflow", estimated_credits=SAM3_CREDIT_COST_PER_IMAGE)
        if not quota.allowed and not self.settings.roomiq_unlimited_usage:
            raise QuotaExhaustedError("roboflow", quota.reason)
        payload = {"image": {"type": "base64", "value": image.base64_str},
                   "prompts": [{"type": "text", "text": c} for c in selected], "format": "polygon"}
        headers = {"Authorization": f"Bearer {self.settings.roboflow_api_key}",
                   "Content-Type": "application/json"}
        start = time.perf_counter()
        # Conservative estimate for every dispatched request, including ambiguous failures.
        # The existing ledger has no confirmed-versus-estimated field; reconcile with the provider.
        self.quota_ledger.record_usage("roboflow", requests=1, credits=SAM3_CREDIT_COST_PER_IMAGE,
                                       cache_hit=False)
        try:
            if self._http_client is not None:
                resp = await self._http_client.post(self.settings.roboflow_sam3_endpoint,
                                                    headers=headers, json=payload, timeout=60.0)
            else:
                async with httpx.AsyncClient(timeout=60.0) as client:
                    resp = await client.post(self.settings.roboflow_sam3_endpoint, headers=headers, json=payload)
        except httpx.RequestError:
            raise SAM3InferenceError("Roboflow request failed; usage may have been incurred.") from None
        if resp.status_code == 429:
            raise QuotaExhaustedError("roboflow", "Roboflow rate or credit limit reached (429)")
        if not 200 <= resp.status_code < 300:
            raise SAM3InferenceError(f"Roboflow request failed (HTTP {resp.status_code}).")
        try:
            raw = _sanitized_payload(resp.json())
        except (ValueError, TypeError):
            raise SAM3InferenceError("Invalid Roboflow JSON.") from None
        # Archive before local parsing, allowing future parser fixes without another call.
        self.cache.set(RAW_CACHE_NAMESPACE, raw_key, raw)
        scene = parse_sam3_response(raw, image, selected, min_confidence)
        return SegmentationResponse(scene=scene, cache_hit=False, concepts_requested=selected,
                                    latency_ms=(time.perf_counter() - start) * 1000,
                                    estimated_credits=SAM3_CREDIT_COST_PER_IMAGE)
