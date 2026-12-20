"""Unit tests for canonical RoomScene and design schemas."""

from app.schemas.design import DesignPreferences, ProductRequirement
from app.schemas.scene import (
    BoundingBox,
    CandidateRegion,
    DetectedObject,
    Point2D,
    RoomScene,
    Surface,
)


def test_room_scene_roundtrip_serialization() -> None:
    scene = RoomScene(
        scene_id="scene-001",
        image_sha256="a" * 64,
        image_width=1920,
        image_height=1080,
        scale_status="estimated",
        surfaces=[
            Surface(
                id="surf-floor-1",
                type="floor",
                polygon_px=[Point2D(x=0, y=500), Point2D(x=1920, y=500), Point2D(x=1920, y=1080)],
                depth_relative=0.65,
                confidence=0.94,
            )
        ],
        objects=[
            DetectedObject(
                id="obj-sofa-1",
                category="sofa",
                bbox=BoundingBox(x_min=200, y_min=400, x_max=900, y_max=850),
                depth_relative=0.45,
                movable=True,
                obstacle=True,
                confidence=0.91,
            )
        ],
        candidate_regions=[
            CandidateRegion(
                id="reg-1",
                surface_id="surf-floor-1",
                polygon_px=[Point2D(x=1000, y=600), Point2D(x=1400, y=600), Point2D(x=1400, y=900)],
                clearance_px=45.0,
                scale_status="estimated",
                confidence=0.88,
            )
        ],
    )
    dumped = scene.model_dump_json()
    restored = RoomScene.model_validate_json(dumped)
    assert restored.scene_id == "scene-001"
    assert restored.scale_status == "estimated"
    assert len(restored.candidate_regions) == 1


def test_design_preferences_and_requirement() -> None:
    prefs = DesignPreferences(style="japandi", budget_inr=12000, language="tanglish")
    req = ProductRequirement(
        category="floor lamp",
        max_width_cm=45.0,
        min_price_inr=1500.0,
        max_price_inr=3000.0,
        style_tags=["warm neutral"],
    )
    assert prefs.language == "tanglish"
    assert req.max_width_cm == 45.0
