"""Voice contracts. No automatic live provider fallback."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from app.schemas.languages import Language

SupportedLanguage = Language


class TranscriptionResult(BaseModel):
    text: str
    detected_language: str
    duration_seconds: float = Field(ge=0.0)
    model_used: str
    provider_used: str = "groq"
    cache_hit: bool = False
    requests: int = 0


class SpeechSynthesisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=2000)
    language: SupportedLanguage = "en"
    provider: Literal["auto", "polly", "gemini", "espeak", "browser"] = "auto"
    consent: bool = False
    allow_live: bool = False


class SpeechSynthesisResponse(BaseModel):
    audio_base64: str | None = None
    mime_type: str | None = None
    use_browser_fallback: bool = False
    fallback_reason: str | None = None
    model_used: str | None = None
    provider_used: str
    cache_hit: bool = False
    requests: int = 0
