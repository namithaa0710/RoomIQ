"""Phase 6 direct Cloudflare only. No Gemini/Groq/Roboflow/Amazon fallback."""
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
from app.reasoning.design_intent import DesignUnavailable, DesignProviderError, compact_scene, verify_previous
from app.reasoning.cloudflare_design import CloudflareDesignClient
from app.schemas.design_intent import DesignRequest


async def run(args):
    if not args.consent:
        raise ValueError("Supply --consent only after agreeing to Cloudflare processing compact room data.")
    settings=Settings(_env_file=ROOT/".env")
    raw=(args.spatial_result or ROOT/"test_results/phase_3/living_room_spatial_result.json").read_bytes()
    _,evidence,key=compact_scene(raw)
    req=DesignRequest(instruction="Suggest two small compatible additions using distinct candidate regions within INR 5000. Use wall art on wall or floor-standing decor on floor. Provide generic search requirements only.",
        budget_inr=5000,style="minimalist",language="en",provider="cloudflare",cloudflare_consent=True,allow_live=args.live)
    verify_previous(req,evidence,key)
    ledger=QuotaLedger(settings.roomiq_quota_ledger_path,settings.roomiq_strict_free_tier_only)
    client=CloudflareDesignClient(settings,LocalArtifactCache(settings.roomiq_cache_dir),ledger)
    result=await client.plan(raw,req)
    out=ROOT/"test_results/phase_6";out.mkdir(parents=True,exist_ok=True)
    (out/"initial_design_result.json").write_text(result.model_dump_json(indent=2),encoding="utf-8")
    if result.clarification_needed or result.plan is None or len(result.plan.items)<2:
        raise ValueError("Incomplete initial plan. Inspect saved result; stop without retry.")
    replay=await client.plan(raw,req.model_copy(update={"allow_live":False}))
    assert replay.cache_hit and replay.requests==0 and replay.plan==result.plan and replay.cloudflare_neurons==0
    assert result.plan.allocated_budget_inr<=req.budget_inr
    assert result.provider=="cloudflare" and result.requests<=1
    print(json.dumps({"provider":result.provider,"model":result.model,"requests":result.requests,
        "reported_tokens":result.tokens,"local_neuron_charge":result.cloudflare_neurons,
        "neuron_accounting":result.cloudflare_neuron_accounting,"cache_replay":True,
        "allocated_budget_inr":result.plan.allocated_budget_inr,"items":len(result.plan.items),
        "amazon_requests":0,"message":result.message},ensure_ascii=True,indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--scenario",choices=["initial"],default="initial")
    p.add_argument("--spatial-result",type=Path)
    p.add_argument("--consent",action="store_true")
    p.add_argument("--live",action="store_true")
    try:asyncio.run(run(p.parse_args()))
    except DesignProviderError as exc:
        print(json.dumps({"error":str(exc),"requests":exc.requests,"reported_tokens":exc.tokens,"kind":exc.kind,"next":"Inspect ledger, stop; no retries."}))
        sys.exit(1)
    except (DesignUnavailable,ValueError,AssertionError,OSError) as exc:
        print(json.dumps({"error":str(exc) or "Acceptance check failed; inspect saved output.","next":"Stop; no retries."}))
        sys.exit(1)
