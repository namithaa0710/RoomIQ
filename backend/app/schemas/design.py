"""Interior design reasoning, edit command, and product sourcing schemas."""

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.scene import ProductDimensionsCm
from app.schemas.languages import Language


class DesignPreferences(BaseModel):
    """User preferences for interior design generation."""

    style: str = "warm minimalist"
    budget_inr: float = Field(default=15000.0, ge=0.0)
    language: Language = "en"
    sustainability_priority: bool = True
    keep_existing_furniture: bool = True
    reference_dimension_cm: float | None = Field(default=None, gt=0.0)


class ProductRequirement(BaseModel):
    """Structured product requirement used both for Creators API and fallback UI."""

    category: str
    max_width_cm: float | None = Field(default=None, gt=0.0)
    max_depth_cm: float | None = Field(default=None, gt=0.0)
    min_price_inr: float = Field(default=0.0, ge=0.0)
    max_price_inr: float = Field(ge=0.0)
    style_tags: list[str] = Field(default_factory=list)
    preferred_region_id: str | None = None
    reuse_existing: bool = False


class ProductCandidate(BaseModel):
    """Verified product from Amazon Creators API or retrieval-grounded DIY recipe."""

    source: Literal["amazon_creators", "diy_kb", "requirement_fallback"]
    asin: str | None = None
    title: str
    category: str
    price_inr: float | None = Field(default=None, ge=0.0)
    currency: str = "INR"
    image_url: str | None = None
    product_url: str | None = None
    dimensions_cm: ProductDimensionsCm | None = None
    sustainability_note: str | None = None


class DesignProposal(BaseModel):
    """Structured output from Gemini 4 Hydrogen / Groq Qwen3.8 / Cloudflare."""

    scene_id: str
    room_type: str
    color_palette: list[str] = Field(default_factory=list)
    design_rationale: str
    requirements: list[ProductRequirement] = Field(default_factory=list)
    diy_suggestions: list[str] = Field(default_factory=list)
    provider_used: str
    model_used: str


class EditCommand(BaseModel):
    """Conversational state-edit command routed to Groq Qwen3.8."""

    scene_id: str
    instruction: str = Field(min_length=1)
    language: Language = "en"
    action: Literal["move", "remove", "add", "swap", "style_change", "undo", "unknown"] = "unknown"
    target_placement_id: str | None = None
    parameters: dict[str, str | float] = Field(default_factory=dict)
