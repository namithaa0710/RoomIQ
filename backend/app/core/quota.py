"""Server-side quota ledger and strict free-tier enforcement."""

import json
from threading import RLock
from app.core.cache import atomic_text_write
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.schemas.quota import ProviderName, QuotaCheckResult, QuotaLedgerState, UsageRecord


class QuotaExhaustedError(Exception):
    """Raised when a provider's free-tier quota is exhausted and strict mode blocks paid fallback."""

    def __init__(self, provider: ProviderName, reason: str) -> None:
        self.provider = provider
        self.reason = reason
        super().__init__(f"Quota exhausted for {provider}: {reason}")


DEFAULT_LIMITS: dict[ProviderName, dict[str, float | int]] = {
    "roboflow": {"monthly_credits": 10.0},
    "gemini_reasoning": {"daily_requests": 20},
    "gemini_tts": {"daily_requests": 50},
    "groq_qwen": {"daily_requests": 100, "daily_tokens": 200000},
    "groq_whisper": {"daily_requests": 100, "daily_audio_seconds": 7200.0},
    "cloudflare_qwen": {"daily_neurons": 10000},
    "aws_polly": {"daily_requests": 20, "daily_tokens": 40000},  # tokens track characters for Polly only
    "aws_bedrock": {"daily_requests": 0},
}


class QuotaLedger:
    """Tracks API calls, tokens, audio seconds, Roboflow credits, and Cloudflare neurons.

    Persists locally to JSON in Phase 0; mirrors the DynamoDB `quota_ledger` schema
    for seamless Phase 6 migration.
    """

    def __init__(self, ledger_path: Path, strict_free_tier_only: bool = True, unlimited_usage: bool = False) -> None:
        self.ledger_path = Path(ledger_path)
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        self.strict_free_tier_only = strict_free_tier_only
        self.unlimited_usage = unlimited_usage
        self._lock=RLock()
        self._state = self._load_or_init()

    @staticmethod
    def _today_utc() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    @staticmethod
    def _month_utc() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m")

    def _empty_state(self) -> QuotaLedgerState:
        return QuotaLedgerState(
            day_utc=self._today_utc(),
            month_utc=self._month_utc(),
            providers={},
            recent_events=[],
        )

    def _load_or_init(self) -> QuotaLedgerState:
        if not self.ledger_path.exists():
            state = self._empty_state()
            self._save(state)
            return state
        try:
            data = json.loads(self.ledger_path.read_text(encoding="utf-8"))
            state = QuotaLedgerState.model_validate(data)
            return self._rollover_if_needed(state)
        except (json.JSONDecodeError, OSError, ValueError):
            state = self._empty_state()
            self._save(state)
            return state

    def _rollover_if_needed(self, state: QuotaLedgerState) -> QuotaLedgerState:
        today = self._today_utc()
        month = self._month_utc()
        changed = False

        if state.day_utc != today:
            for usage in state.providers.values():
                usage.requests_today = 0
                usage.tokens_today = 0
                usage.audio_seconds_today = 0.0
                usage.neurons_today = 0
                if usage.fallback_active and state.month_utc == month:
                    usage.fallback_active = False
            state.day_utc = today
            changed = True

        if state.month_utc != month:
            for usage in state.providers.values():
                usage.credits_month = 0.0
                usage.fallback_active = False
            state.month_utc = month
            changed = True

        if changed:
            self._save(state)
        return state

    def _save(self, state: QuotaLedgerState) -> None:
        atomic_text_write(self.ledger_path,state.model_dump_json(indent=2))

    def _get_or_create_usage(self, provider: ProviderName) -> dict[str, Any]:
        self._state = self._rollover_if_needed(self._state)
        if provider not in self._state.providers:
            from app.schemas.quota import ProviderUsage

            self._state.providers[provider] = ProviderUsage(provider=provider)
        return self._state.providers[provider].model_dump()

    def check_quota(
        self,
        provider: ProviderName,
        estimated_tokens: int = 0,
        estimated_audio_seconds: float = 0.0,
        estimated_credits: float = 0.0,
        estimated_neurons: int = 0,
    ) -> QuotaCheckResult:
        """Check whether a provider has remaining free-tier capacity."""
        with self._lock:
            self._state = self._rollover_if_needed(self._state)
            if provider == "aws_bedrock" and self.strict_free_tier_only:
                return QuotaCheckResult(
                    allowed=False,
                    provider=provider,
                    reason="Bedrock is not recurring-free and is disabled in strict free-tier mode.",
                )

            if self.unlimited_usage:
                return QuotaCheckResult(allowed=True, provider=provider, reason="Usage tracking only")

            usage_dict = self._get_or_create_usage(provider)
            limits = DEFAULT_LIMITS.get(provider, {})

            checks = [
                ("daily_requests", usage_dict["requests_today"] + 1, "Daily request limit reached"),
                ("daily_tokens", usage_dict["tokens_today"] + estimated_tokens, "Daily token limit reached"),
                (
                    "daily_audio_seconds",
                    usage_dict["audio_seconds_today"] + estimated_audio_seconds,
                    "Daily audio seconds limit reached",
                ),
                ("monthly_credits", usage_dict["credits_month"] + estimated_credits, "Monthly credit limit reached"),
                ("daily_neurons", usage_dict["neurons_today"] + estimated_neurons, "Daily neuron limit reached"),
            ]

            for limit_key, projected, reason in checks:
                if limit_key in limits and projected > limits[limit_key]:
                    return QuotaCheckResult(allowed=False, provider=provider, reason=reason)

            return QuotaCheckResult(allowed=True, provider=provider, reason="OK")

    def record_usage(
        self,
        provider: ProviderName,
        requests: int = 1,
        tokens: int = 0,
        audio_seconds: float = 0.0,
        credits: float = 0.0,
        neurons: int = 0,
        cache_hit: bool = False,
        fallback_triggered: bool = False,
    ) -> QuotaLedgerState:
        """Record consumption for a provider and persist to disk."""
        with self._lock:
            self._state = self._rollover_if_needed(self._state)
            self._get_or_create_usage(provider)
            entry = self._state.providers[provider]

            if not cache_hit:
                entry.requests_today += requests
                entry.tokens_today += tokens
                entry.audio_seconds_today += audio_seconds
                entry.credits_month += credits
                entry.neurons_today += neurons
            if fallback_triggered:
                entry.fallback_active = True

            event = UsageRecord(
                timestamp=datetime.now(timezone.utc),
                provider=provider,
                requests=0 if cache_hit else requests,
                tokens=0 if cache_hit else tokens,
                audio_seconds=0.0 if cache_hit else audio_seconds,
                credits=0.0 if cache_hit else credits,
                neurons=0 if cache_hit else neurons,
                cache_hit=cache_hit,
            )
            self._state.recent_events = (self._state.recent_events + [event])[-50:]
            self._save(self._state)
            return self._state

    def get_state(self) -> QuotaLedgerState:
        """Return current quota ledger state after any UTC rollover."""
        with self._lock:
            self._state = self._rollover_if_needed(self._state)
            return self._state

