"""Phase 5: direct Groq only, one explicitly approved live call per run."""
import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.config import Settings
from app.core.cache import LocalArtifactCache
from app.core.quota import QuotaLedger
from app.reasoning.design_intent import DesignUnavailable, DesignProviderError, compact_scene, verify_previous
from app.reasoning.groq_design import GroqDesignClient
from app.schemas.design_intent import DesignRequest, DesignPlan


async def run(args):
    if not args.consent:
        raise ValueError("Supply --consent only after agreeing to Groq processing compact room data.")
    settings = Settings(_env_file=ROOT / ".env")
    path = args.spatial_result or ROOT / "test_results/phase_3/living_room_spatial_result.json"
    raw = path.read_bytes()
    _, evidence, key = compact_scene(raw)
    out = ROOT / "test_results/phase_5"
    out.mkdir(parents=True, exist_ok=True)
    previous = None
    locks = []
    editable = None
    language = "en"
    budget = 5000
    if args.scenario == "initial":
        instruction = ("Suggest two small compatible additions using distinct candidate regions within INR 5000. "
                       "Use wall art on wall or floor-standing decor on floor. If unavailable use two different wall regions. "
                       "Allocate at most INR 2000 per idea so that a later budget reduction is possible.")
    else:
        prior = "initial" if args.scenario == "edit" else "edit"
        previous = DesignPlan.model_validate(json.loads((out / f"{prior}_design_result.json").read_text(encoding="utf-8"))["plan"])
        if len(previous.items) < 2:
            raise ValueError("Previous Phase 5 plan must have two valid ideas; stop and inspect before spending credits.")
        editable = next((i for i in previous.items if i.action in ("add","replace") and i.item_id not in previous.locked_item_ids), None)
        if editable is None:
            raise ValueError("No editable purchase idea; stop and inspect.")
        locks = [i.item_id for i in previous.items if i.item_id != editable.item_id]
        locked_total = sum(r.maximum_budget_inr for i in previous.items if i.item_id in locks for r in i.requirements)
        old_cost = sum(r.maximum_budget_inr for r in editable.requirements)
        if args.scenario == "edit":
            if old_cost < 2:
                raise ValueError("Cannot lower a positive purchase allocation below current budget.")
            target = max(1, old_cost - min(500, old_cost - 1))
            budget = min(previous.budget_inr, locked_total + target)
            instruction = f"Change only {editable.item_id} to warm neutral style and lower its allocated budget to at most INR {target}; preserve its region and every other idea."
        else:
            language = "ta"
            budget = previous.budget_inr
            instruction = f"{editable.item_id} மட்டும் இயற்கையான மர நிறத்தில் மாற்று. அதே இடத்தையும் மற்ற எல்லா பரிந்துரைகளையும் பட்ஜெட்டையும் மாற்ற வேண்டாம். தமிழில் பதில் கொடு."
    req = DesignRequest(instruction=instruction, budget_inr=budget, style="minimalist", language=language,
                         previous_plan=previous, locked_item_ids=locks or None, provider="groq",
                         groq_consent=True, allow_live=args.live)
    verify_previous(req,evidence,key)
    client = GroqDesignClient(settings, LocalArtifactCache(settings.roomiq_cache_dir),
                              QuotaLedger(settings.roomiq_quota_ledger_path, settings.roomiq_strict_free_tier_only))
    result = await client.plan(raw, req)
    # Preserve actual result, even if an acceptance check later fails.
    (out / f"{args.scenario}_design_result.json").write_text(result.model_dump_json(indent=2),encoding="utf-8")
    if result.clarification_needed or result.plan is None:
        raise ValueError("Clarification or missing plan returned. Inspect saved result; stop.")
    replay = await client.plan(raw,req.model_copy(update={"allow_live":False}))
    assert replay.cache_hit and replay.requests == 0 and replay.plan == result.plan
    assert result.plan.allocated_budget_inr <= budget
    if previous:
        assert all(i in result.plan.items for i in previous.items if i.item_id in locks)
        assert {i.item_id for i in previous.items} == {i.item_id for i in result.plan.items}
        updated=next(i for i in result.plan.items if i.item_id==editable.item_id)
        assert updated != editable and updated.region_id == editable.region_id
        if args.scenario == "edit":
            assert result.plan.allocated_budget_inr < previous.allocated_budget_inr
            assert result.plan.budget_inr < previous.budget_inr
    elif len(result.plan.items)<2:
        raise ValueError("Fewer than two ideas; inspect before next scenario.")
    print(json.dumps({"scenario":args.scenario,"provider":result.provider,"model":result.model,
                      "requests":result.requests,"reported_tokens":result.tokens,"cache_replay":True,
                      "allocated_budget_inr":result.plan.allocated_budget_inr,
                      "items":len(result.plan.items),"amazon_requests":0,
                      "message":result.message},ensure_ascii=True,indent=2))


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--scenario",required=True,choices=["initial","edit","tamil"])
    p.add_argument("--spatial-result",type=Path)
    p.add_argument("--consent",action="store_true")
    p.add_argument("--live",action="store_true")
    try:
        asyncio.run(run(p.parse_args()))
    except DesignProviderError as exc:
        print(json.dumps({"error":str(exc),"requests":exc.requests,"reported_tokens":exc.tokens,"kind":exc.kind}))
        sys.exit(1)
    except (DesignUnavailable, ValueError, AssertionError, OSError) as exc:
        print(json.dumps({"error":str(exc) or "Acceptance check failed; inspect saved output.", "next":"Stop; no retries."}))
        sys.exit(1)
