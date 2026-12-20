"""Pytest fixtures for isolated config, cache, quota ledger, and FastAPI TestClient."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    """Provide isolated Settings pointing to temporary cache and ledger paths."""
    return Settings(
        _env_file=None,
        roomiq_env="test",
        roomiq_log_level="DEBUG",
        roomiq_otp_secret="mock-test-secret-for-account-otp-only",
        roomiq_cache_dir=tmp_path / "cache",
        roomiq_quota_ledger_path=tmp_path / "quota_ledger.json",
        roomiq_strict_free_tier_only=True,
        roomiq_unlimited_usage=False,
        roomiq_allow_aws_credit_ai=False,
        roboflow_api_key="",
    )


@pytest.fixture
def client(test_settings: Settings) -> TestClient:
    """Return FastAPI TestClient wired with isolated test settings."""
    app = create_app(settings_override=test_settings)
    with TestClient(app) as test_client:
        yield test_client
