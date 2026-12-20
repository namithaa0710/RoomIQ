"""Application configuration and strict zero-cost/free-tier guardrails."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized RoomIQ configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    roomiq_env: Literal["development", "staging", "production", "test"] = "development"
    roomiq_log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    roomiq_cache_dir: Path = Path(".roomiq_cache")
    roomiq_quota_ledger_path: Path = Path(".roomiq_cache/quota_ledger.json")
    roomiq_cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )

    # Zero-cost & privacy guardrails
    roomiq_strict_free_tier_only: bool = True
    roomiq_allow_aws_credit_ai: bool = False
    roomiq_require_gemini_consent: bool = True

    # Roboflow Serverless Cloud API
    roboflow_api_key: str = ""
    roboflow_sam3_endpoint: str = "https://serverless.roboflow.com/sam3/concept_segment"
    roboflow_depth_endpoint: str = "https://serverless.roboflow.com/infer/depth-estimation/depth-anything-v3/small"
    roomiq_depth_free_tier_verified: bool = False
    roomiq_depth_live_attempt_limit: int = Field(default=3, ge=0)
    roboflow_depth_workflow_url: str = ""
    roboflow_monthly_credit_limit: float = 10.0
    # Legacy capped validation can be selected by offline tests. Public deployment always uses unlimited usage.
    roomiq_unlimited_usage: bool = True

    # Google Gemini Developer API
    gemini_api_key: str = ""
    # Operator must verify the actual Google project/model is Free Tier first.
    roomiq_gemini_free_tier_verified: bool = False
    gemini_discovery_model: str = ""  # empty -> configured reasoning model
    gemini_design_model: str = ""  # Phase 4 requires an explicitly verified model
    roomiq_design_free_tier_verified: bool = False
    roomiq_design_live_attempt_limit: int = Field(default=3, ge=0)
    gemini_design_thinking_level: Literal["", "low", "minimal", "medium", "high"] = "low"

    gemini_reasoning_model: str = "gemini-4-hydrogen"
    gemini_tts_model: str = "gemini-3.8-flash-tts"
    gemini_tts_fallback_model: str = "gemini-3.8-flash-lite-tts"

    # Groq Cloud API
    groq_api_key: str = ""
    groq_reasoning_model: str = "qwen/qwen3.8-27b"
    groq_stt_model: str = "whisper-large-v3"
    groq_stt_fallback_model: str = "whisper-large-v3-turbo"
    groq_enable_zdr: bool = True
    # Verify these in the Groq account before enabling real inference.
    roomiq_groq_free_tier_verified: bool = False
    roomiq_groq_zdr_verified: bool = False
    roomiq_voice_intent_live_attempt_limit: int = Field(default=3, ge=0)
    roomiq_groq_live_attempt_limit: int = Field(default=3, ge=0)
    roomiq_groq_rpm_limit: int = Field(default=10, ge=1)
    roomiq_groq_tpm_limit: int = Field(default=8000, ge=1)
    roomiq_groq_rpd_limit: int = Field(default=100, ge=1)
    roomiq_groq_tpd_limit: int = Field(default=200000, ge=1)
    groq_design_max_completion_tokens: int = Field(default=1536, ge=128)

    # Phase 9 voice. All outbound speech and AWS archive operations are opt-in.
    roomiq_stt_free_verified: bool = False
    roomiq_stt_live_attempt_limit: int = Field(default=0, ge=0)
    roomiq_stt_verified_audio_seconds: int = Field(default=0, ge=0)
    roomiq_tts_free_verified: bool = False
    roomiq_tts_live_attempt_limit: int = Field(default=0, ge=0)
    roomiq_polly_free_verified: bool = False
    roomiq_polly_live_attempt_limit: int = Field(default=0, ge=0)
    roomiq_polly_verified_characters: int = Field(default=0, ge=0)
    roomiq_voice_espeak_enabled: bool = False
    roomiq_voice_aws_archive_verified: bool = False
    roomiq_voice_archive_limit: int = Field(default=0, ge=0)
    aws_voice_table: str = ""
    aws_voice_bucket: str = ""

    # Cloudflare Workers AI
    cloudflare_account_id: str = ""
    cloudflare_api_token: str = ""
    cloudflare_reasoning_model: str = "@cf/qwen/qwen3.8-27b"
    cloudflare_daily_neuron_limit: int = Field(default=10000, ge=0)
    # Verify account is Workers Free, model eligible and remaining headroom before a live request.
    roomiq_cloudflare_free_tier_verified: bool = False
    roomiq_cloudflare_live_attempt_limit: int = Field(default=1, ge=0)
    roomiq_cloudflare_verified_remaining_neurons: int = Field(default=0, ge=0)
    roomiq_flux_free_tier_verified: bool = False
    roomiq_flux_live_attempt_limit: int = Field(default=0, ge=0)
    cloudflare_design_max_tokens: int = Field(default=2048, ge=256)

    # DIY: disabled for live inference and AWS by default.
    roomiq_diy_live_attempt_limit: int = Field(default=0, ge=0)
    roomiq_diy_store: Literal["sqlite", "dynamodb"] = "sqlite"
    roomiq_diy_sqlite_path: Path = Path(".roomiq_cache/diy_history.sqlite3")
    roomiq_diy_aws_verified: bool = False
    aws_diy_table: str = ""

    # Amazon Creators API
    amazon_creators_client_id: str = ""
    amazon_creators_client_secret: str = ""
    amazon_associate_tag: str = ""
    amazon_marketplace: str = "www.amazon.in"
    amazon_creators_enabled: bool = False

    # AWS Infrastructure (Phase 6)
    aws_region: str = "ap-southeast-2"
    aws_s3_bucket: str = ""
    aws_dynamodb_table: str = ""
    aws_cognito_user_pool_id: str = ""

    # Phase 10 studio: local development only; verified AWS for public deployment.
    roomiq_studio_auth: Literal["local", "cognito"] = "local"
    roomiq_studio_aws_verified: bool = False
    aws_cognito_app_client_id: str = ""
    roomiq_weather_enabled: bool = True

    # Account email delivery and keyed OTP hashing.
    roomiq_email_provider: Literal["smtp", "ses"] = "smtp"
    roomiq_otp_secret: str = ""
    ses_from_email: str = "verify.roomiq@gmail.com"

    # Gmail SMTP (local testing)
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from_email: str = "verify.roomiq@gmail.com"
    smtp_use_tls: bool = True

    @field_validator("roomiq_cache_dir", "roomiq_quota_ledger_path", mode="before")
    @classmethod
    def _coerce_path(cls, value: str | Path) -> Path:
        return Path(value)

    def configured_providers(self) -> dict[str, bool]:
        """Return a safe boolean map of which external providers have credentials set."""
        return {
            "roboflow": bool(self.roboflow_api_key),
            "gemini": bool(self.gemini_api_key),
            "groq": bool(self.groq_api_key),
            "cloudflare": bool(self.cloudflare_account_id and self.cloudflare_api_token),
            "amazon_creators": bool(
                self.amazon_creators_enabled
                and self.amazon_creators_client_id
                and self.amazon_creators_client_secret
            ),
            "aws_bedrock_escalation": bool(self.roomiq_allow_aws_credit_ai),
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
