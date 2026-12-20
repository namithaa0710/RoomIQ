"""One approved reasoning call per invocation, followed by cache-only replay."""
import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"backend"))
from app.config import Settings
from app.core.cache import LocalArtifactCache
from app.core.quota import QuotaLedger
from app.reasoning.design_intent import GeminiDesignClient, DesignProviderError
from app.schemas.design_intent import DesignRequest, DesignPlan

async def run(a):
    settings=Settings(_env_file=ROOT/".env")
    source=a.spatial_result or ROOT/"test_results"/"phase_3"/"living_room_spatial_result.json"
    raw=source.read_bytes();photo=a.photo.read_bytes() if a.photo else None
    out=ROOT/"test_results"/"phase_4";out.mkdir(parents=True,exist_ok=True)
    previous=None;locks=None
    if a.scenario=="initial":
        instruction="Suggest a minimalist redesign using up to two small additions in Phase 3 candidate regions and reuse existing items. Keep within INR 5000."
        language="en"
    else:
        prior="initial" if a.scenario=="edit" else "edit"
        previous=DesignPlan.model_validate(json.loads((out/f"{prior}_design_result.json").read_text(encoding="utf-8"))["plan"])
        if len(previous.items)<2:raise ValueError("Need at least two initial ideas to test selective editing and locks; inspect results before another call.")
        editable=next((i for i in previous.items if i.action in ("add","replace") and i.item_id not in previous.locked_item_ids),None)
        if editable is None:raise ValueError("No editable purchase idea; stop before another live call.")
        locks=[i.item_id for i in previous.items if i.item_id!=editable.item_id]
        if a.scenario=="edit":
            instruction=f"Change only idea {editable.item_id} to a warm neutral style and lower its allocated budget if possible. Preserve every other idea."
            language="en"
        else:
            instruction=f"{editable.item_id} மட்டும் இயற்கையான மர நிறத்தில் மாற்று. மற்ற எல்லா பரிந்துரைகளையும் மாற்ற வேண்டாம். தமிழில் பதில் கொடு."
            language="ta"
    req=DesignRequest(instruction=instruction,budget_inr=5000,style="minimalist",language=language,
                      previous_plan=previous,locked_item_ids=locks,consent=a.consent,allow_live=a.live)
    client=GeminiDesignClient(settings,LocalArtifactCache(settings.roomiq_cache_dir),
        QuotaLedger(settings.roomiq_quota_ledger_path,settings.roomiq_strict_free_tier_only))
    result=await client.plan(raw,req,photo)
    if result.source=="local_guard":raise ValueError(result.message)
    replay=await client.plan(raw,req.model_copy(update={"allow_live":False}),photo)
    assert replay.cache_hit and replay.requests==0 and replay.plan==result.plan
    if previous and result.plan:
        for item in previous.items:
            if item.item_id in locks:
                assert item in result.plan.items
    (out/f"{a.scenario}_design_result.json").write_text(result.model_dump_json(indent=2),encoding="utf-8")
    print(json.dumps({"scenario":a.scenario,"source":result.source,"model":result.model,"requests":result.requests,
                      "tokens":result.tokens,"cache_replay":replay.cache_hit,"clarification_needed":result.clarification_needed,
                      "items":len(result.plan.items) if result.plan else 0,
                      "allocated_budget_inr":result.plan.allocated_budget_inr if result.plan else None,
                      "amazon_requests":0},ensure_ascii=False,indent=2))

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--scenario",choices=["initial","edit","tamil"],required=True)
    p.add_argument("--spatial-result",type=Path)
    p.add_argument("--photo",type=Path,help="Optional exact matching canonical source photo.")
    p.add_argument("--consent",action="store_true",help="Explicitly consent to Gemini processing of compact room data and any supplied photo.")
    p.add_argument("--live",action="store_true",help="Allow one live attempt if cache miss.")
    args=p.parse_args()
    try:asyncio.run(run(args))
    except DesignProviderError as exc:
        print(json.dumps({"error":str(exc),"requests":exc.requests,"tokens":exc.tokens,"amazon_requests":0}))
        sys.exit(1)
