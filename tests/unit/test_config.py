"""Unit tests for Settings and secret redaction."""

from app.config import Settings
from app.core.logging import redact_secrets


def test_default_strict_free_tier_guardrails() -> None:
    settings = Settings(_env_file=None)
    assert settings.roomiq_strict_free_tier_only is True
    assert settings.roomiq_allow_aws_credit_ai is False
    assert settings.amazon_creators_enabled is False
    assert settings.gemini_reasoning_model == "gemini-4-hydrogen"
    assert settings.groq_reasoning_model == "qwen/qwen3.8-27b"
    assert settings.cloudflare_reasoning_model == "@cf/qwen/qwen3.8-27b"


def test_configured_providers_never_expose_raw_keys() -> None:
    settings = Settings(_env_file=None, groq_api_key="gsk_secret12345678901234567890")
    providers = settings.configured_providers()
    assert providers["groq"] is True
    assert providers["gemini"] is False
    assert providers["aws_bedrock_escalation"] is False


def test_redact_secrets_masks_tokens() -> None:
    raw = "Authorization: Bearer my_secret_token_123 and gsk_abcdefghijklmnopqrstuvwxyz1234"
    redacted = redact_secrets(raw)
    assert "my_secret_token_123" not in redacted
    assert "gsk_abcdefghijklmnopqrstuvwxyz1234" not in redacted
    assert "[REDACTED]" in redacted
