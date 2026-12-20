"""Design intentions and Amazon search specifications, never product listings."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
import re

Action=Literal["add","remove","replace","reposition","retain","reuse","upcycle"]
from app.schemas.languages import Language

class StrictModel(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)

class ProductRequirement(StrictModel):
    category: str=Field(min_length=2,max_length=80)
    search_query: str=Field(min_length=2,max_length=160)
    style: str=Field(default="",max_length=80)
    color: str=Field(default="",max_length=80)
    material: str=Field(default="",max_length=80)
    size_hint: str=Field(default="",max_length=80)
    maximum_budget_inr: int=Field(strict=True,gt=0,le=10_000_000)
    placement_surface:Literal["wall","floor","existing_location","craft_supply"]
    @field_validator("category","search_query","style","color","material","size_hint")
    @classmethod
    def no_urls(cls,v):
        if re.search(r"https?://|www\.|\bASIN\b|\bB0[A-Z0-9]{8}\b",v,re.I):
            raise ValueError("Requirements must be generic, not product listings.")
        return v

class Idea(StrictModel):
    action:Action
    title:str=Field(min_length=2,max_length=120)
    rationale:str=Field(min_length=2,max_length=600)
    target_object_id:str|None=Field(default=None,max_length=120)
    region_id:str|None=Field(default=None,max_length=120)
    requirements:list[ProductRequirement]=Field(default_factory=list,max_length=5)

    @model_validator(mode="after")
    def rules(self):
        if self.action=="add":
            if self.target_object_id or not self.region_id:
                raise ValueError("Add requires a candidate region and no existing object.")
        elif not self.target_object_id:
            raise ValueError("Existing-object action requires a detected object ID.")
        if self.action=="reposition" and not self.region_id:
            raise ValueError("Reposition needs a candidate region.")
        if self.action in ("remove","retain","reuse","upcycle") and self.region_id:
            raise ValueError("This action uses the existing object location.")
        if self.action in ("add","replace"):
            if len(self.requirements)!=1 or self.requirements[0].placement_surface=="craft_supply":
                raise ValueError("Add/replace requires exactly one generic product specification.")
        elif self.action=="upcycle":
            if any(r.placement_surface!="craft_supply" for r in self.requirements):
                raise ValueError("Upcycle may request craft supplies only.")
        elif self.requirements:
            raise ValueError("Non-purchase actions cannot allocate product budget.")
        return self

class PlanItem(Idea):
    item_id:str=Field(pattern=r"^idea-[a-f0-9]{16}$")
    fit_status:Literal["physical_fit_unverified"]="physical_fit_unverified"
    requires_mobility_confirmation:bool=False

class Patch(StrictModel):
    operation:Literal["add","update","delete"]
    item_id:str|None=Field(default=None,max_length=120)
    idea:Idea|None=None

    @model_validator(mode="after")
    def valid_operation(self):
        if self.operation=="add" and (self.item_id is not None or self.idea is None):
            raise ValueError("Add patch needs idea only.")
        if self.operation=="update" and (not self.item_id or self.idea is None):
            raise ValueError("Update patch needs ID and idea.")
        if self.operation=="delete" and (not self.item_id or self.idea is not None):
            raise ValueError("Delete patch needs ID only.")
        return self

class ModelProposal(StrictModel):
    message:str=Field(min_length=1,max_length=1200)
    patches:list[Patch]=Field(default_factory=list,max_length=12)
    clarification_needed:bool=False
    @model_validator(mode="after")
    def no_partial_clarification(self):
        if self.clarification_needed and self.patches:
            raise ValueError("Clarification must not modify the plan.")
        return self

class DesignPlan(StrictModel):
    scene_key:str=Field(pattern=r"^[a-f0-9]{64}$")
    plan_id:str=Field(pattern=r"^[a-f0-9]{64}$")
    revision:int=Field(ge=1,le=1000)
    budget_inr:int=Field(strict=True,ge=0,le=10_000_000)
    style:str=Field(min_length=1,max_length=120)
    language:Language
    items:list[PlanItem]=Field(default_factory=list,max_length=12)
    locked_item_ids:list[str]=Field(default_factory=list,max_length=12)
    allocated_budget_inr:int=Field(ge=0,le=10_000_000)
    marketplace:Literal["amazon.in"]="amazon.in"

class DesignRequest(StrictModel):
    instruction:str=Field(min_length=1,max_length=2000)
    budget_inr:int=Field(strict=True,ge=0,le=10_000_000)
    style:str=Field(default="minimalist",min_length=1,max_length=120)
    language:Language="en"
    previous_plan:DesignPlan|None=None
    locked_item_ids:list[str]|None=Field(default=None,max_length=12)
    consent:bool=False  # Existing Gemini-specific consent
    groq_consent:bool=False
    cloudflare_consent:bool=False
    provider:Literal["auto","gemini","groq","cloudflare"]="auto"
    allow_live:bool=False
    allow_live_fallback:bool=False  # permits a second outbound request after primary failure
    allow_third_live_call:bool=False  # additional explicit permission, only in auto mode with fallback

class SourcingRequirement(StrictModel):
    item_id:str
    marketplace:Literal["amazon.in"]="amazon.in"
    requirement:ProductRequirement
    region_id:str|None=None
    target_object_id:str|None=None
    verified_product:Literal[False]=False

class DesignResponse(StrictModel):
    plan:DesignPlan|None
    message:str
    clarification_needed:bool=False
    source:Literal["gemini","groq","cloudflare","cache","local_guard"]
    provider:Literal["gemini","groq","cloudflare"]|None=None
    attempted_providers:list[Literal["gemini","groq","cloudflare"]]=Field(default_factory=list)
    fallback_used:bool=False
    model:str|None=None
    requests:int=Field(ge=0,le=3)
    tokens:int=Field(ge=0)
    cloudflare_neurons:int=Field(default=0,ge=0)  # locally charged estimate, not provider invoice
    cloudflare_neuron_accounting:Literal["none","estimated","usage_based"]="none"
    cache_hit:bool=False
    sourcing_requirements:list[SourcingRequirement]=Field(default_factory=list)
    amazon_requests:Literal[0]=0
    notes:list[str]=Field(default_factory=list)
