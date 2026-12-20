"""Unit tests for server-side QuotaLedger and strict free-tier enforcement."""

from pathlib import Path

from app.core.quota import QuotaLedger


def test_quota_ledger_tracks_usage_and_blocks_over_limit(tmp_path: Path) -> None:
    ledger = QuotaLedger(tmp_path / "ledger.json", strict_free_tier_only=True)

    check = ledger.check_quota("roboflow", estimated_credits=0.0008125)
    assert check.allowed is True

    ledger.record_usage("roboflow", requests=1, credits=9.9995)
    over = ledger.check_quota("roboflow", estimated_credits=0.001)
    assert over.allowed is False
    assert "Monthly credit limit" in over.reason


def test_quota_ledger_blocks_bedrock_in_strict_free_mode(tmp_path: Path) -> None:
    ledger = QuotaLedger(tmp_path / "ledger.json", strict_free_tier_only=True)
    check = ledger.check_quota("aws_bedrock")
    assert check.allowed is False
    assert "not recurring-free" in check.reason


def test_cache_hit_does_not_increment_quota(tmp_path: Path) -> None:
    ledger = QuotaLedger(tmp_path / "ledger.json", strict_free_tier_only=True)
    state = ledger.record_usage("gemini_reasoning", requests=1, tokens=1000, cache_hit=True)
    assert state.providers["gemini_reasoning"].requests_today == 0
    assert state.providers["gemini_reasoning"].tokens_today == 0


def test_unlimited_ledger_tracks_usage_without_blocking(tmp_path: Path) -> None:
    ledger=QuotaLedger(tmp_path/"unlimited.json",unlimited_usage=True)
    ledger.record_usage("groq_qwen",requests=1000,tokens=2_000_000)
    assert ledger.check_quota("groq_qwen",estimated_tokens=100_000).allowed
    ledger.record_usage("roboflow",credits=100)
    assert ledger.check_quota("roboflow",estimated_credits=1).allowed
    assert ledger.get_state().providers["groq_qwen"].requests_today==1000
    assert not ledger.check_quota("aws_bedrock").allowed
