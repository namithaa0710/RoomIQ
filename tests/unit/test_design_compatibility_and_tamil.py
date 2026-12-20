"""Offline regression tests for category-surface compatibility and mocked Tamil editing."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from app.config import Settings
from app.core.cache import LocalArtifactCache
from app.core.quota import QuotaLedger
from app.reasoning.design_intent import (
    DesignError,
    GeminiDesignClient,
    apply_proposal,
    compact_scene,
    validate_surface_compatibility,
)
from app.schemas.design_intent import DesignRequest, ModelProposal
from tests.unit.test_design_intent import artifact, proposal


def test_rejects_table_lamp_and_wall_art_on_floor() -> None:
    with pytest.raises(DesignError, match="floor"):
        validate_surface_compatibility("table lamp", "minimalist bedside desk lamp", "floor")
    with pytest.raises(DesignError, match="floor"):
        validate_surface_compatibility("wall art", "abstract canvas", "floor")


def test_rejects_floor_lamp_and_rug_on_wall() -> None:
    with pytest.raises(DesignError, match="wall"):
        validate_surface_compatibility("floor lamp", "minimalist floor lamp", "wall")
    with pytest.raises(DesignError, match="wall"):
        validate_surface_compatibility("rug", "woven jute rug", "wall")


def test_allows_compatible_and_non_region_surfaces() -> None:
    validate_surface_compatibility("floor lamp", "warm neutral floor lamp", "floor")
    validate_surface_compatibility("wall art", "minimalist abstract wall art", "wall")
    validate_surface_compatibility("table lamp", "compact bedside lamp", "existing_location")
    validate_surface_compatibility("fabric", "linen cushion cover", "craft_supply")


def test_apply_proposal_rejects_table_lamp_on_floor() -> None:
    raw = json.loads(artifact().decode())
    raw["scene"]["surfaces"].append(
        {
            "id": "floor",
            "type": "floor",
            "confidence": 0.9,
            "polygon_px": [{"x": 0, "y": 50}, {"x": 100, "y": 50}, {"x": 100, "y": 100}, {"x": 0, "y": 100}],
        }
    )
    raw["scene"]["candidate_regions"].append(
        {
            "id": "r-floor",
            "surface_id": "floor",
            "polygon_px": [{"x": 10, "y": 60}, {"x": 29, "y": 60}, {"x": 29, "y": 79}, {"x": 10, "y": 79}],
            "clearance_px": 2,
            "confidence": 0.9,
        }
    )
    raw["region_details"].append(
        {
            "region_id": "r-floor",
            "surface_id": "floor",
            "surface_type": "floor",
            "bbox_px_exclusive": {"x_min": 10, "y_min": 60, "x_max": 30, "y_max": 80},
            "area_px": 400,
            "width_px": 20,
            "height_px": 20,
            "depth_median": 0.7,
            "depth_p10": 0.6,
            "depth_p90": 0.8,
            "score": 0.8,
        }
    )
    _, evidence, key = compact_scene(json.dumps(raw).encode())
    bad = ModelProposal.model_validate(
        proposal(
            {
                "action": "add",
                "title": "Table Lamp",
                "rationale": "Accent lighting.",
                "target_object_id": None,
                "region_id": "r-floor",
                "requirements": [
                    {
                        "category": "table lamp",
                        "search_query": "minimalist table lamp",
                        "style": "minimalist",
                        "color": "black",
                        "material": "metal",
                        "size_hint": "compact",
                        "maximum_budget_inr": 1500,
                        "placement_surface": "floor",
                    }
                ],
            }
        )
    )
    req = DesignRequest(instruction="Add lamp", budget_inr=3000, consent=True)
    with pytest.raises(DesignError, match="floor"):
        apply_proposal(bad, req, evidence, key)


def test_mocked_tamil_edit_preserves_locked_item_and_replays_cache(tmp_path: Path) -> None:
    async def _run() -> None:
        raw = artifact()
        _, evidence, key = compact_scene(raw)
        initial_prop = ModelProposal.model_validate(
            proposal(
                {
                    "action": "add",
                    "title": "Wall Art",
                    "rationale": "Minimalist wall accent.",
                    "target_object_id": None,
                    "region_id": "r1",
                    "requirements": [
                        {
                            "category": "wall art",
                            "search_query": "minimalist wall art",
                            "style": "minimalist",
                            "color": "neutral",
                            "material": "canvas",
                            "size_hint": "small",
                            "maximum_budget_inr": 2000,
                            "placement_surface": "wall",
                        }
                    ],
                },
                {
                    "action": "add",
                    "title": "Floating Shelf",
                    "rationale": "Compact wall storage.",
                    "target_object_id": None,
                    "region_id": "r2",
                    "requirements": [
                        {
                            "category": "floating shelf",
                            "search_query": "minimalist floating wall shelf",
                            "style": "minimalist",
                            "color": "black",
                            "material": "metal",
                            "size_hint": "compact",
                            "maximum_budget_inr": 2500,
                            "placement_surface": "wall",
                        }
                    ],
                },
            )
        )
        initial_req = DesignRequest(instruction="Initial", budget_inr=5000, consent=True)
        initial_plan = apply_proposal(initial_prop, initial_req, evidence, key)
        locked_id = initial_plan.items[0].item_id
        editable_id = initial_plan.items[1].item_id

        tamil_reply = {
            "message": "சுவர் அலமாரி இயற்கையான மர நிறத்தில் குறைந்த பட்ஜெட்டில் மாற்றப்பட்டது.",
            "clarification_needed": False,
            "patches": [
                {
                    "operation": "update",
                    "item_id": editable_id,
                    "idea": {
                        "action": "add",
                        "title": "மர சுவர் அலமாரி",
                        "rationale": "இயற்கையான மர நிறம் மற்றும் குறைந்த பட்ஜெட்.",
                        "target_object_id": None,
                        "region_id": "r2",
                        "requirements": [
                            {
                                "category": "floating shelf",
                                "search_query": "minimalist natural wood floating shelf",
                                "style": "minimalist",
                                "color": "natural wood",
                                "material": "wood",
                                "size_hint": "compact",
                                "maximum_budget_inr": 1800,
                                "placement_surface": "wall",
                            }
                        ],
                    },
                }
            ],
        }
        calls = []

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append(request)
            return httpx.Response(
                200,
                json={
                    "usageMetadata": {"totalTokenCount": 900},
                    "candidates": [
                        {
                            "finishReason": "STOP",
                            "content": {"parts": [{"text": json.dumps(tamil_reply)}]},
                        }
                    ],
                },
            )

        settings = Settings(
            _env_file=None,
            gemini_api_key="test-key",
            gemini_design_model="gemini-3.5-flash-lite",
            roomiq_gemini_free_tier_verified=True,
            roomiq_design_free_tier_verified=True,
            roomiq_cache_dir=tmp_path / "cache",
            roomiq_quota_ledger_path=tmp_path / "ledger.json",
        )
        cache = LocalArtifactCache(settings.roomiq_cache_dir)
        ledger = QuotaLedger(settings.roomiq_quota_ledger_path, strict_free_tier_only=True)
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            client = GeminiDesignClient(settings, cache, ledger, http)
            ta_req = DesignRequest(
                instruction=f"{editable_id} மட்டும் இயற்கையான மர நிறத்தில் மாற்று.",
                budget_inr=4000,
                style="minimalist",
                language="ta",
                previous_plan=initial_plan,
                locked_item_ids=[locked_id],
                consent=True,
                allow_live=True,
            )
            res = await client.plan(raw, ta_req)
            assert res.source == "gemini"
            assert res.plan.allocated_budget_inr == 3800
            assert res.plan.items[0].item_id == locked_id
            assert res.plan.items[0].title == "Wall Art"
            assert res.plan.items[1].item_id == editable_id
            assert "அலமாரி" in res.message

            replay = await client.plan(raw, ta_req.model_copy(update={"allow_live": False}))
            assert replay.cache_hit is True
            assert replay.requests == 0
            assert len(calls) == 1

    asyncio.run(_run())
