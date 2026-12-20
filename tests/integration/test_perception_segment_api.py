"""Integration tests for POST /api/v1/perception/segment."""

import io
from pathlib import Path

import httpx
import respx
from fastapi.testclient import TestClient
from PIL import Image

from app.config import Settings
from app.main import create_app
from tests.unit.test_sam3 import SAMPLE_SAM3_RESPONSE


def _sample_jpeg_bytes() -> bytes:
    img = Image.new("RGB", (800, 600), color=(220, 215, 210))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


def test_segment_endpoint_returns_503_when_key_missing(client: TestClient) -> None:
    res = client.post(
        "/api/v1/perception/segment",
        files={"file": ("room.jpg", _sample_jpeg_bytes(), "image/jpeg")},
    )
    assert res.status_code == 503
    assert "ROBOFLOW_API_KEY" in res.json()["detail"]


def test_segment_endpoint_returns_400_on_invalid_image(client: TestClient) -> None:
    res = client.post(
        "/api/v1/perception/segment",
        files={"file": ("bad.jpg", b"not-an-image", "image/jpeg")},
    )
    assert res.status_code == 400


@respx.mock
def test_segment_endpoint_mocked_success_and_cache_hit(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        roomiq_env="test",
        roboflow_api_key="rf_test_key_1234567890",
        roomiq_cache_dir=tmp_path / "cache",
        roomiq_quota_ledger_path=tmp_path / "ledger.json",
    )
    route = respx.post(settings.roboflow_sam3_endpoint).mock(
        return_value=httpx.Response(200, json=SAMPLE_SAM3_RESPONSE)
    )

    app = create_app(settings_override=settings)
    raw = _sample_jpeg_bytes()
    with TestClient(app) as tc:
        r1 = tc.post(
            "/api/v1/perception/segment",
            files={"file": ("living.jpg", raw, "image/jpeg")},
            data={"concepts": "wall,sofa,lamp,television"},
        )
        assert r1.status_code == 200
        b1 = r1.json()
        assert b1["cache_hit"] is False
        assert b1["estimated_credits"] == 0.0005
        assert len(b1["scene"]["surfaces"]) == 1
        assert len(b1["scene"]["objects"]) == 3
        assert route.call_count == 1

        # Second identical upload must hit cache and consume 0 credits
        r2 = tc.post(
            "/api/v1/perception/segment",
            files={"file": ("living.jpg", raw, "image/jpeg")},
            data={"concepts": "wall,sofa,lamp,television"},
        )
        assert r2.status_code == 200
        b2 = r2.json()
        assert b2["cache_hit"] is True
        assert b2["estimated_credits"] == 0.0
        assert route.call_count == 1
