"""Integration tests for FastAPI health, quota ledger, and 429 guardrails."""

from fastapi.testclient import TestClient

from app.core.quota import QuotaExhaustedError


def test_health_endpoint(client: TestClient) -> None:
    res = client.get("/api/v1/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["service"] == "RoomIQ"
    assert body["strict_free_tier_only"] is True
    assert body["providers_configured"]["aws_bedrock_escalation"] is False


def test_quota_and_cache_endpoints(client: TestClient) -> None:
    quota_res = client.get("/api/v1/quota")
    assert quota_res.status_code == 200
    assert "providers" in quota_res.json()

    cache_res = client.get("/api/v1/cache/stats")
    assert cache_res.status_code == 200
    assert cache_res.json()["entries"] == 0


def test_quota_exhausted_returns_429(client: TestClient) -> None:
    @client.app.get("/api/v1/_test_429")
    async def _trigger_429():
        raise QuotaExhaustedError("groq_qwen", "Daily request limit reached")

    res = client.get("/api/v1/_test_429")
    assert res.status_code == 429
    body = res.json()
    assert body["error"] == "free_quota_exhausted"
    assert body["provider"] == "groq_qwen"
