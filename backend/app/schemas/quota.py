"""Quota ledger and API usage tracking schemas."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ProviderName = Literal[
    "roboflow",
    "gemini_reasoning",
    "gemini_tts",
    "groq_qwen",
    "groq_whisper",
    "cloudflare_qwen",
    "aws_bedrock",
    "aws_polly",
]


class ProviderUsage(BaseModel):
    """Current usage counters for a single provider."""

    provider: ProviderName
    requests_today: int = 0
    tokens_today: int = 0
    audio_seconds_today: float = 0.0
    credits_month: float = 0.0
    neurons_today: int = 0
    fallback_active: bool = False


class UsageRecord(BaseModel):
    """Immutable audit log entry for an API call or cache hit."""

    timestamp: datetime
    provider: ProviderName
    requests: int = 0
    tokens: int = 0
    audio_seconds: float = 0.0
    credits: float = 0.0
    neurons: int = 0
    cache_hit: bool = False


class QuotaLedgerState(BaseModel):
    """Serializable quota ledger matching future DynamoDB `quota_ledger` table."""

    day_utc: str
    month_utc: str
    providers: dict[ProviderName, ProviderUsage] = Field(default_factory=dict)
    recent_events: list[UsageRecord] = Field(default_factory=list)


class QuotaCheckResult(BaseModel):
    """Result of pre-flight quota check."""

    allowed: bool
    provider: ProviderName
    reason: str
