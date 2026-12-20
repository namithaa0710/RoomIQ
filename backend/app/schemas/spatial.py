"""Phase 3 outputs; leave the existing RoomScene schema unchanged."""
from typing import Literal
from pydantic import BaseModel, Field
from app.schemas.scene import RoomScene, BoundingBox

class SpatialRegionDetails(BaseModel):
    region_id: str
    surface_id: str
    surface_type: Literal["floor", "wall"]
    bbox_px_exclusive: BoundingBox
    area_px: int = Field(gt=0)
    width_px: int = Field(gt=0)
    height_px: int = Field(gt=0)
    depth_median: float = Field(ge=0, le=1)
    depth_p10: float = Field(ge=0, le=1)
    depth_p90: float = Field(ge=0, le=1)
    score: float = Field(ge=0, le=1)
    fit_status: Literal["physical_fit_unverified"] = "physical_fit_unverified"

class SpatialCoverage(BaseModel):
    total_pixels: int
    blocked_pixels: int
    unknown_pixels: int
    noneligible_surface_pixels: int
    eligible_pixels: int
    selected_candidate_pixels: int

class SpatialResponse(BaseModel):
    scene: RoomScene
    region_details: list[SpatialRegionDetails]
    coverage: SpatialCoverage
    classification_png: str
    overlay_png: str
    overlay_source: Literal["verified_canonical_photo", "depth_grayscale"]
    numeric_depth_sha256: str
    algorithm: str = "spatial_rectangles_v1"
    settings: dict
    notes: list[str]
    latency_ms: float = Field(ge=0)
    external_requests: Literal[0] = 0
    estimated_credits: Literal[0] = 0
