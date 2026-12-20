"""Bounded single-image relative depth inference; no Gemini/SAM 3 calls."""
import asyncio
import base64
import io
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
import numpy as np
from PIL import Image, ImageDraw

from app.config import Settings
from app.core.cache import LocalArtifactCache, compute_sha256
from app.core.quota import QuotaLedger, QuotaExhaustedError
from app.perception.image_utils import PreprocessedImage, PREPROCESS_VERSION
from app.schemas.scene import DepthMetadata, DepthResponse, RelativeDepthStats, RoomScene, ProvenanceRecord

MODEL = "depth-anything-v3/small"
CREDIT_COST = 0.0003125
ENDPOINT = "https://serverless.roboflow.com/infer/depth-estimation/" + MODEL
NAMESPACE = "depth_v1"
MAX_MAP_PIXELS = 4_000_000
MAX_RESPONSE_BYTES = 40 * 1024 * 1024
_LOCK = asyncio.Lock()


class DepthError(Exception):
    pass


class DepthConfigurationError(DepthError):
    pass


class DepthCacheMiss(DepthError):
    pass


class DepthBudgetError(DepthError):
    pass


def _check_shape(w, h):
    if w < 2 or h < 2 or w * h > MAX_MAP_PIXELS:
        raise DepthError("Invalid depth raster dimensions.")


def decode_depth(payload: dict) -> np.ndarray:
    """Decode only documented numeric depth formats, never a visualization."""
    if not isinstance(payload, dict):
        raise DepthError("Expected one numeric depth response.")
    val = payload.get("normalized_depth")
    fmt = payload.get("depth_map_format", "json")
    try:
        if isinstance(val, list) and fmt == "json":
            arr = np.asarray(val, dtype=np.float32)
        elif isinstance(val, str) and fmt == "png16":
            if len(val) > 24 * 1024 * 1024:
                raise DepthError("Depth PNG exceeds size limit.")
            raw = base64.b64decode(val, validate=True)
            # PNG IHDR: grayscale (color type 0), 16-bit samples only.
            if len(raw) < 33 or raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:16] != b"IHDR" or raw[24:26] != b"\x10\x00":
                raise DepthError("Expected numeric 16-bit grayscale PNG.")
            with Image.open(io.BytesIO(raw)) as im:
                _check_shape(*im.size)
                arr = np.asarray(im, dtype=np.float32) / 65535.0
        else:
            raise DepthError("Missing supported numeric normalized_depth (json or png16).")
    except (TypeError, ValueError, OSError, Image.DecompressionBombError) as exc:
        raise DepthError("Invalid numeric depth data.") from exc
    if arr.ndim != 2:
        raise DepthError("Depth must be a two-dimensional raster.")
    _check_shape(arr.shape[1], arr.shape[0])
    if not np.isfinite(arr).all() or np.min(arr) < 0 or np.max(arr) > 1:
        raise DepthError("Depth values must be finite and within [0,1].")
    if float(np.ptp(arr)) <= 1 / 65535:
        raise DepthError("Flat depth map: no usable relative depth variation.")
    return arr


def _png(arr):
    out = io.BytesIO()
    Image.fromarray(arr).save(out, format="PNG")
    return base64.b64encode(out.getvalue()).decode("ascii")


def encode_depth(arr):
    return _png(np.rint(arr * 65535).astype(np.uint16))


def heatmap(arr):
    # Fixed color scale, independent of each image's extrema, for visualization only.
    anchors = np.array([[35, 45, 150], [37, 170, 220], [245, 215, 66], [220, 48, 42]])
    rgb = np.stack([np.interp(arr, [0, 1/3, 2/3, 1], anchors[:, i]) for i in range(3)], axis=-1)
    return _png(np.rint(rgb).astype(np.uint8))


def check_alignment(image: PreprocessedImage, scene: RoomScene):
    if (scene.image_sha256, scene.image_width, scene.image_height) != (image.sha256, image.width, image.height):
        raise ValueError("Image SHA-256 or canonical dimensions do not match the Phase 1 scene. Use the same original photo.")


def _check_map_alignment(arr, image):
    h, w = arr.shape
    # Allow only small rounding differences in native model raster dimensions.
    if abs((w / h) / (image.width / image.height) - 1) > max(.01, 1 / min(w, h)):
        raise DepthError("Depth raster aspect ratio differs from the canonical image; alignment unverified.")


def _stats(entity, arr, width, height):
    h, w = arr.shape
    mask = Image.new("1", (w, h), 0)
    draw = ImageDraw.Draw(mask)
    # Union disconnected components, never fall back to a bounding box.
    for ring in entity.polygons_px or [entity.polygon_px]:
        if len(ring) < 3:
            continue
        pts = [(p.x * w / width, p.y * h / height) for p in ring]
        area = abs(sum(x * pts[(i+1) % len(pts)][1] - y * pts[(i+1) % len(pts)][0]
                       for i, (x, y) in enumerate(pts))) / 2
        if area < 1:
            continue
        draw.polygon(pts, fill=1)
    vals = arr[np.asarray(mask, dtype=bool)]
    if vals.size < 3:
        return None
    p10, median, p90 = np.percentile(vals, [10, 50, 90])
    return RelativeDepthStats(median=float(median), minimum=float(vals.min()),
                              maximum=float(vals.max()), p10=float(p10), p90=float(p90),
                              pixel_count=int(vals.size))


def enrich_scene(scene, arr, meta):
    new = scene.model_copy(deep=True)
    for item in [*new.surfaces, *new.objects]:
        item.depth_stats = _stats(item, arr, new.image_width, new.image_height)
        item.depth_relative = item.depth_stats.median if item.depth_stats else None
    new.depth = meta
    new.provenance = [p for p in new.provenance if not (p.provider == "roboflow" and p.model == MODEL)]
    new.provenance.append(ProvenanceRecord(provider="roboflow", model=MODEL, timestamp=meta.generated_at))
    # No candidate regions, fit claims, or physical scale are inferred here.
    return new


class RoboflowDepthClient:
    def __init__(self, settings: Settings, cache: LocalArtifactCache, quota_ledger: QuotaLedger,
                 http_client: httpx.AsyncClient | None = None):
        self.settings = settings
        self.cache = cache
        self.ledger = quota_ledger
        self.http_client = http_client

    def _key(self, image):
        return compute_sha256(json.dumps([image.sha256, PREPROCESS_VERSION, MODEL,
            self.settings.roboflow_depth_endpoint, "png16", "depth-v1"], separators=(",", ":")).encode())

    def _reserve_attempt(self):
        if getattr(self.settings, "roomiq_unlimited_usage", False):
            return
        # Durable across restarts; slots are never restored after failures/timeouts.
        folder = Path(self.cache.base_dir) / "phase2_live_attempts"
        folder.mkdir(parents=True, exist_ok=True)
        for n in range(self.settings.roomiq_depth_live_attempt_limit):
            try:
                with (folder / f"attempt_{n+1}.lock").open("x") as f:
                    f.write(datetime.now(timezone.utc).isoformat())
                return
            except FileExistsError:
                continue
        raise DepthBudgetError("Phase 2 live attempt cap reached. Cached results remain available.")

    async def _request(self, http, image):
        # No automatic retries, redirects, model switching, or workflow fallbacks.
        try:
            async with http.stream("POST", self.settings.roboflow_depth_endpoint,
                    headers={"Authorization": "Bearer " + self.settings.roboflow_api_key},
                    json={"image": {"type": "base64", "value": image.base64_str},
                          "depth_map_format": "png16", "model_id": MODEL},
                    follow_redirects=False, timeout=60.0) as res:
                if res.status_code != 200:
                    raise DepthError(f"Roboflow depth returned HTTP {res.status_code}; stopped without retry.")
                parts = bytearray()
                async for chunk in res.aiter_bytes():
                    parts.extend(chunk)
                    if len(parts) > MAX_RESPONSE_BYTES:
                        raise DepthError("Depth response exceeded size limit.")
                return json.loads(parts)
        except (httpx.HTTPError, ValueError) as exc:
            raise DepthError("Roboflow depth request failed or timed out; no retry.") from exc

    async def estimate(self, image, scene, *, allow_live=False):
        start = time.perf_counter()
        check_alignment(image, scene)
        key = self._key(image)
        async with _LOCK:
            cached = self.cache.get(NAMESPACE, key)
            if cached is not None:
                try:
                    meta = DepthMetadata.model_validate(cached["metadata"])
                    arr = decode_depth({"normalized_depth": cached["png16"], "depth_map_format": "png16"})
                    if (meta.image_sha256, meta.map_ref, meta.width, meta.height) != (
                            image.sha256, key, arr.shape[1], arr.shape[0]):
                        raise ValueError("Cache identity mismatch")
                    png16 = cached["png16"]
                except (KeyError, TypeError, ValueError, DepthError) as exc:
                    raise DepthError("Invalid cached depth artifact; inspect cache before spending another call.") from exc
                _check_map_alignment(arr, image)
                hit = True
            else:
                if not allow_live:
                    raise DepthCacheMiss("Depth is not cached. Explicitly authorize one live Roboflow request.")
                if not self.settings.roboflow_api_key or not self.settings.roomiq_depth_free_tier_verified:
                    raise DepthConfigurationError("Configure the Roboflow key and verify the free tier before live depth inference.")
                if self.settings.roboflow_depth_endpoint != ENDPOINT:
                    raise DepthConfigurationError("Phase 2 only supports the documented direct serverless endpoint; no automatic fallback.")
                credit = CREDIT_COST
                check = self.ledger.check_quota("roboflow", estimated_credits=credit)
                if not getattr(self.settings, "roomiq_unlimited_usage", False):
                    usage = self.ledger.get_state().providers.get("roboflow")
                    if not check.allowed or (usage.credits_month if usage else 0) + credit > min(10, self.settings.roboflow_monthly_credit_limit):
                        raise QuotaExhaustedError("roboflow", "Insufficient estimated monthly credit capacity.")
                self._reserve_attempt()
                # Reserve an estimated credit even on timeout: provider billing may have occurred.
                self.ledger.record_usage("roboflow", requests=1, credits=credit)
                if self.http_client is not None:
                    payload = await self._request(self.http_client, image)
                else:
                    async with httpx.AsyncClient() as http:
                        payload = await self._request(http, image)
                arr = decode_depth(payload)
                _check_map_alignment(arr, image)
                png16 = encode_depth(arr)
                # Stats are computed from exactly the numeric artifact saved for Phase 3.
                arr = decode_depth({"normalized_depth": png16, "depth_map_format": "png16"})
                meta = DepthMetadata(image_sha256=image.sha256, map_ref=key,
                    width=arr.shape[1], height=arr.shape[0], generated_at=datetime.now(timezone.utc))
                self.cache.set(NAMESPACE, key, {"metadata": meta.model_dump(mode="json"), "png16": png16})
                hit = False
        enriched = enrich_scene(scene, arr, meta)
        return DepthResponse(scene=enriched, normalized_depth_png16=png16, heatmap_png=heatmap(arr),
            cache_hit=hit, depth_requests=int(not hit), estimated_credits=0 if hit else CREDIT_COST,
            latency_ms=round((time.perf_counter()-start)*1000, 2))
