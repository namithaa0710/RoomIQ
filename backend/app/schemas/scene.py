"""Canonical RoomScene and spatial perception schemas (PDF Section: Migration v3)."""

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ScaleStatus = Literal["estimated", "reference_calibrated", "AR_measured"]
SurfaceType = Literal["wall", "floor", "ceiling", "window", "door"]
FitStatus = Literal["likely_fits", "does_not_fit_visually", "physical_fit_unverified", "calibrated_fit"]


class Point2D(BaseModel):
    """Normalized (0..1) or pixel 2D coordinate."""

    model_config = ConfigDict(allow_inf_nan=False)
    x: float
    y: float


class BoundingBox(BaseModel):
    """Axis-aligned bounding box in pixel or normalized coordinates."""

    model_config = ConfigDict(allow_inf_nan=False)
    x_min: float
    y_min: float
    x_max: float
    y_max: float

    @model_validator(mode="after")
    def validate_order(self):
        if self.x_min < 0 or self.y_min < 0 or self.x_max <= self.x_min or self.y_max <= self.y_min:
            raise ValueError("Invalid bounding box")
        return self


class RelativeDepthStats(BaseModel):
    """Statistics over visible mask pixels on the native depth raster."""
    median: float = Field(ge=0, le=1)
    minimum: float = Field(ge=0, le=1)
    maximum: float = Field(ge=0, le=1)
    p10: float = Field(ge=0, le=1)
    p90: float = Field(ge=0, le=1)
    pixel_count: int = Field(gt=0)


class DepthMetadata(BaseModel):
    model: Literal["depth-anything-v3/small"] = "depth-anything-v3/small"
    image_sha256: str
    map_ref: str
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    encoding: Literal["png16"] = "png16"
    convention: Literal["relative_inverse_1_near_0_far"] = "relative_inverse_1_near_0_far"
    scale_note: str = "Per-image relative inverse depth, not metres or comparable across photos."
    generated_at: datetime


class Surface(BaseModel):
    """Detected room surface (wall, floor, ceiling, window, door)."""

    id: str
    type: SurfaceType
    polygon_px: list[Point2D]
    polygon_norm: list[Point2D] = Field(default_factory=list)
    # Canonical components; legacy polygon fields contain the largest component.
    polygons_px: list[list[Point2D]] = Field(default_factory=list)
    polygons_norm: list[list[Point2D]] = Field(default_factory=list)
    bbox: BoundingBox | None = None
    bbox_norm: BoundingBox | None = None
    depth_relative: float | None = Field(default=None, ge=0.0, le=1.0)
    depth_stats: RelativeDepthStats | None = None
    confidence: float = Field(ge=0.0, le=1.0)


class DetectedObject(BaseModel):
    """Detected existing furniture, decoration, or obstacle in the room."""

    id: str
    category: str
    mask_ref: str | None = None
    polygon_px: list[Point2D] = Field(default_factory=list)
    polygon_norm: list[Point2D] = Field(default_factory=list)
    # Canonical components; legacy polygon fields contain the largest component.
    polygons_px: list[list[Point2D]] = Field(default_factory=list)
    polygons_norm: list[list[Point2D]] = Field(default_factory=list)
    bbox: BoundingBox
    bbox_norm: BoundingBox | None = None
    depth_relative: float | None = Field(default=None, ge=0.0, le=1.0)
    depth_stats: RelativeDepthStats | None = None
    movable: bool | None = None
    obstacle: bool = False
    is_decoration: bool = False
    occupancy_status: Literal["occupied", "unknown"] = "unknown"
    confidence: float = Field(ge=0.0, le=1.0)


class CandidateRegion(BaseModel):
    """Viable empty placement region computed by the CPU spatial fusion layer."""

    id: str
    surface_id: str
    polygon_px: list[Point2D]
    clearance_px: float = Field(ge=0.0)
    scale_status: ScaleStatus = "estimated"
    confidence: float = Field(ge=0.0, le=1.0)


class Transform2D3D(BaseModel):
    """Estimated placement transform for Three.js / future AR rendering."""

    x_norm: float = Field(ge=0.0, le=1.0)
    y_norm: float = Field(ge=0.0, le=1.0)
    z_relative: float = Field(ge=0.0, le=1.0)
    rotation_deg: float = 0.0
    scale_x: float = 1.0
    scale_y: float = 1.0


class ProductDimensionsCm(BaseModel):
    """Physical product dimensions in centimetres."""

    width_cm: float = Field(gt=0.0)
    depth_cm: float = Field(gt=0.0)
    height_cm: float = Field(gt=0.0)


class Placement(BaseModel):
    """Validated placement of a recommended or existing item in the scene."""

    id: str
    product_asin: str | None = None
    category: str
    product_dimensions_cm: ProductDimensionsCm | None = None
    anchor_region_id: str
    estimated_transform: Transform2D3D
    fit_status: FitStatus = "physical_fit_unverified"
    uncertainty: str = "Single uncalibrated RGB image; scale is approximate."


class ProvenanceRecord(BaseModel):
    """Tracks which AI provider/model produced an artifact and when."""

    provider: str
    model: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class RoomScene(BaseModel):
    """Canonical internal representation shared across all RoomIQ modules.

    Any pixel or region not covered by a segmented surface/object mask MUST be
    treated as unknown (`unsegmented_policy='unknown_not_empty'`), never as
    empty or placeable space.
    """

    scene_id: str
    image_sha256: str
    image_width: int = Field(gt=0)
    image_height: int = Field(gt=0)
    # Width/height of the orientation-corrected source, before resizing.
    original_width: int | None = Field(default=None, gt=0)
    original_height: int | None = Field(default=None, gt=0)
    original_exif_orientation: int = Field(default=1, ge=1, le=8)
    raw_image_width: int | None = Field(default=None, gt=0)
    raw_image_height: int | None = Field(default=None, gt=0)
    source_to_processed_scale_x: float | None = Field(default=None, gt=0)
    source_to_processed_scale_y: float | None = Field(default=None, gt=0)
    perception_schema_version: str = "2"
    scale_status: ScaleStatus = "estimated"
    unsegmented_policy: Literal["unknown_not_empty"] = "unknown_not_empty"
    surfaces: list[Surface] = Field(default_factory=list)
    objects: list[DetectedObject] = Field(default_factory=list)
    candidate_regions: list[CandidateRegion] = Field(default_factory=list)
    placements: list[Placement] = Field(default_factory=list)
    provenance: list[ProvenanceRecord] = Field(default_factory=list)
    # Discovery is semantic evidence, NOT confirmed geometry.
    discovery: dict | None = None
    depth: DepthMetadata | None = None

    @model_validator(mode="after")
    def validate_perception_geometry(self):
        ids = [e.id for e in [*self.surfaces, *self.objects]]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate perception entity IDs")
        for entity in [*self.surfaces, *self.objects]:
            for ring in [entity.polygon_px, *entity.polygons_px]:
                if any(not (0 <= p.x <= self.image_width and 0 <= p.y <= self.image_height) for p in ring):
                    raise ValueError("Pixel polygon outside canonical image")
            for ring in [entity.polygon_norm, *entity.polygons_norm]:
                if any(not (0 <= p.x <= 1 and 0 <= p.y <= 1) for p in ring):
                    raise ValueError("Normalized polygon outside [0,1]")
            if entity.bbox is not None and (entity.bbox.x_max > self.image_width or entity.bbox.y_max > self.image_height):
                raise ValueError("Bounding box outside canonical image")
            if entity.bbox_norm is not None and (entity.bbox_norm.x_max > 1 or entity.bbox_norm.y_max > 1):
                raise ValueError("Normalized bounding box outside [0,1]")
        return self


class SegmentationResponse(BaseModel):
    """API response returned by Phase 1 SAM 3 segmentation endpoint."""

    scene: RoomScene
    cache_hit: bool = False
    latency_ms: float = 0.0
    estimated_credits: float = 0.0
    concepts_requested: list[str] = Field(default_factory=list)
    raw_cache_hit: bool = False
    discovery_requests: int = 0
    discovery_tokens: int = 0
    sam3_requests: int = 0
    discovery_cache_hit: bool = False


class DepthResponse(BaseModel):
    scene: RoomScene
    normalized_depth_png16: str
    heatmap_png: str
    cache_hit: bool
    depth_requests: int = Field(ge=0, le=1)
    estimated_credits: float = Field(ge=0)
    latency_ms: float = Field(ge=0)
