"""Strict DIY contracts; generated ideas are not verified physical instructions."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from app.schemas.design_intent import Language

class Strict(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)

class DIYRequest(Strict):
    instruction: str=Field(default="Suggest low-risk reuse ideas",min_length=1,max_length=500)
    available_materials: list[str]=Field(default_factory=list,max_length=20)
    budget_inr: int=Field(ge=0,le=100000,strict=True)
    language: Language="en"
    groq_consent: bool=False
    allow_live: bool=False

class DIYIdea(Strict):
    title: str=Field(min_length=2,max_length=100)
    # Canonical English labels allow comparisons across UI languages.
    outcome: Literal["wall_art","fabric_accent","tray_liner","organizer","decorative_display","book_display","cushion_cover","table_runner"]
    technique: Literal["arrange","fold","tie","insert","hand_sew","paper_glue"]
    base_material: str=Field(min_length=2,max_length=60,pattern=r"^[a-z0-9][a-z0-9 -]*$")
    materials: list[str]=Field(min_length=1,max_length=8)
    steps: list[str]=Field(min_length=2,max_length=6)
    cost_inr: int=Field(ge=0,le=100000,strict=True)
    minutes: int=Field(ge=1,le=180,strict=True)
    difficulty: Literal["easy","medium"]
    region_id: str|None=Field(default=None,max_length=120)
    target_object_id: str|None=Field(default=None,max_length=120)
    placement_surface: Literal["wall","floor","existing_location","unassigned"]

class DIYProposal(Strict):
    ideas: list[DIYIdea]=Field(max_length=2)

class CompletedDIY(Strict):
    scene_key: str=Field(pattern=r"^[a-f0-9]{64}$")
    idea: DIYIdea

class DIYResponse(Strict):
    scene_key: str
    ideas: list[DIYIdea]
    source: Literal["groq","cache"]
    requests: int
    tokens: int
    notes: list[str]
