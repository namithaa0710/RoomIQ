"""Unit tests for image preprocessing and Roboflow SAM 3 client (mocked)."""

import io
from pathlib import Path

import httpx
import pytest
import respx
from PIL import Image

from app.config import Settings
from app.core.cache import LocalArtifactCache
from app.core.quota import QuotaExhaustedError, QuotaLedger
from app.perception.image_utils import ImageValidationError, validate_and_preprocess_image
from app.perception.sam3 import RoboflowSAM3Client, SAM3_CREDIT_COST_PER_IMAGE, parse_sam3_response


def _make_sample_jpeg(width: int = 800, height: int = 600) -> bytes:
    img = Image.new("RGB", (width, height), color=(210, 200, 190))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


SAMPLE_SAM3_RESPONSE = {
    "prompt_results": [
        {
            "echo": {"type": "text", "text": "wall"},
            "predictions": [
                {
                    "confidence": 0.95,
                    "masks": [[[0, 0], [800, 0], [800, 400], [0, 400]]],
                }
            ],
        },
        {
            "echo": {"type": "text", "text": "sofa"},
            "predictions": [
                {
                    "confidence": 0.91,
                    "masks": [[[100, 300], [500, 300], [500, 550], [100, 550]]],
                }
            ],
        },
        {
            "echo": {"type": "text", "text": "lamp"},
            "predictions": [
                {
                    "confidence": 0.82,
                    "masks": [[[550, 200], [620, 200], [620, 450], [550, 450]]],
                }
            ],
        },
        {
            "echo": {"type": "text", "text": "television"},
            "predictions": [
                {
                    "confidence": 0.88,
                    "masks": [[[200, 100], [450, 100], [450, 250], [200, 250]]],
                }
            ],
        },
    ]
}


def test_image_preprocessing_valid_and_invalid() -> None:
    raw = _make_sample_jpeg(2000, 1000)
    processed = validate_and_preprocess_image(raw, max_dimension=1280)
    assert processed.width == 1280
    assert processed.height == 640
    assert len(processed.sha256) == 64

    with pytest.raises(ImageValidationError):
        validate_and_preprocess_image(b"")

    with pytest.raises(ImageValidationError):
        validate_and_preprocess_image(b"not-an-image")


def test_sam3_parse_multiple_concepts_and_normalized_coords() -> None:
    processed = validate_and_preprocess_image(_make_sample_jpeg(800, 600))
    scene = parse_sam3_response(
        SAMPLE_SAM3_RESPONSE,
        image=processed,
        concepts=["wall", "sofa", "lamp", "television"],
    )
    assert scene.image_width == 800
    assert scene.image_height == 600
    assert len(scene.surfaces) == 1
    assert scene.surfaces[0].id == "surf-wall-1"
    assert scene.surfaces[0].polygon_norm[2].x == 1.0

    assert len(scene.objects) == 3
    by_cat = {obj.category: obj for obj in scene.objects}
    assert by_cat["sofa"].movable is True
    assert by_cat["sofa"].obstacle is True
    assert by_cat["lamp"].is_decoration is True
    assert by_cat["television"].movable is False


@pytest.mark.asyncio
@respx.mock
async def test_sam3_client_caches_and_tracks_credits(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        roboflow_api_key="rf_test_key_1234567890",
        roomiq_cache_dir=tmp_path / "cache",
        roomiq_quota_ledger_path=tmp_path / "ledger.json",
    )
    cache = LocalArtifactCache(settings.roomiq_cache_dir)
    ledger = QuotaLedger(settings.roomiq_quota_ledger_path, strict_free_tier_only=True)

    route = respx.post(settings.roboflow_sam3_endpoint).mock(
        return_value=httpx.Response(200, json=SAMPLE_SAM3_RESPONSE)
    )

    processed = validate_and_preprocess_image(_make_sample_jpeg(800, 600))
    client = RoboflowSAM3Client(settings=settings, cache=cache, quota_ledger=ledger)

    first = await client.segment_image(processed, concepts=["wall", "sofa", "lamp", "television"])
    assert first.cache_hit is False
    assert first.estimated_credits == SAM3_CREDIT_COST_PER_IMAGE
    assert route.call_count == 1
    assert ledger.get_state().providers["roboflow"].credits_month == pytest.approx(0.0005)

    second = await client.segment_image(processed, concepts=["wall", "sofa", "lamp", "television"])
    assert second.cache_hit is True
    assert second.estimated_credits == 0.0
    assert route.call_count == 1
    assert ledger.get_state().providers["roboflow"].credits_month == pytest.approx(0.0005)


@pytest.mark.asyncio
async def test_sam3_client_blocks_when_quota_exhausted(tmp_path: Path) -> None:
    settings = Settings(
        roomiq_unlimited_usage=False,
        _env_file=None,
        roboflow_api_key="rf_test_key_1234567890",
        roomiq_cache_dir=tmp_path / "cache",
        roomiq_quota_ledger_path=tmp_path / "ledger.json",
    )
    cache = LocalArtifactCache(settings.roomiq_cache_dir)
    ledger = QuotaLedger(settings.roomiq_quota_ledger_path, strict_free_tier_only=True)
    ledger.record_usage("roboflow", requests=1, credits=10.0)

    processed = validate_and_preprocess_image(_make_sample_jpeg(800, 600))
    def unexpected_request(_request):
        pytest.fail("Quota validation must not dispatch a provider request")

    async with httpx.AsyncClient(transport=httpx.MockTransport(unexpected_request)) as http:
        client = RoboflowSAM3Client(settings=settings, cache=cache, quota_ledger=ledger, http_client=http)
        with pytest.raises(QuotaExhaustedError):
            await client.segment_image(processed)


def test_sam3_parse_preserves_multi_ring_polygons_and_unknown_policy() -> None:
    multi_ring_payload = {
        "prompt_results": [
            {
                "echo": {"type": "text", "text": "sofa"},
                "predictions": [
                    {
                        "confidence": 0.93,
                        "masks": [
                            [[10, 10], [20, 10], [20, 20], [10, 20]],
                            [[100, 200], [500, 200], [500, 450], [100, 450]],
                        ],
                    }
                ],
            }
        ]
    }
    processed = validate_and_preprocess_image(_make_sample_jpeg(800, 600))
    scene = parse_sam3_response(multi_ring_payload, image=processed, concepts=["sofa"])
    assert scene.unsegmented_policy == "unknown_not_empty"
    assert len(scene.objects) == 1
    assert len(scene.objects[0].polygons_px) == 2
    assert scene.objects[0].bbox.x_min == 10.0
    assert scene.objects[0].bbox.x_max == 500.0
