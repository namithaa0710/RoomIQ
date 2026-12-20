"""Run exactly one room, then confirm zero-call cache replay. Default cache-only."""
import argparse
import asyncio
import base64
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.api.depth_routes import parse_scene
from app.config import Settings
from app.core.cache import LocalArtifactCache
from app.core.quota import QuotaLedger
from app.perception.depth import RoboflowDepthClient
from app.perception.image_utils import validate_and_preprocess_image


async def run(args):
    # Run from repository root, with the dev API stopped (shared JSON quota ledger).
    settings = Settings(_env_file=ROOT / ".env")
    image_path = ROOT / "room_test_images" / f"{args.room}.jpeg"
    scene_path = ROOT / "test_results" / "phase_1b" / f"{args.room}_dynamic_result.json"
    img = validate_and_preprocess_image(image_path.read_bytes())
    scene = parse_scene(scene_path.read_bytes())
    cache = LocalArtifactCache(settings.roomiq_cache_dir)
    ledger = QuotaLedger(settings.roomiq_quota_ledger_path, settings.roomiq_strict_free_tier_only)
    client = RoboflowDepthClient(settings, cache, ledger)
    result = await client.estimate(img, scene, allow_live=args.live)
    replay = await client.estimate(img, scene, allow_live=False)
    assert replay.cache_hit and replay.depth_requests == 0 and replay.estimated_credits == 0
    assert result.scene == replay.scene
    out = ROOT / "test_results" / "phase_2"
    out.mkdir(parents=True, exist_ok=True)
    prefix = out / args.room
    prefix.with_name(prefix.name + "_depth_result.json").write_text(result.model_dump_json(indent=2), encoding="utf-8")
    prefix.with_name(prefix.name + "_depth16.png").write_bytes(base64.b64decode(result.normalized_depth_png16))
    prefix.with_name(prefix.name + "_heatmap.png").write_bytes(base64.b64decode(result.heatmap_png))
    summary = {"room": args.room, "sha256": img.sha256, "map_size": [result.scene.depth.width, result.scene.depth.height],
               "requests": result.depth_requests, "estimated_credits": result.estimated_credits,
               "latency_ms": result.latency_ms, "replay_cache_hit": replay.cache_hit,
               "surfaces": len(scene.surfaces), "objects": len(scene.objects),
               "with_depth": sum(e.depth_relative is not None for e in [*result.scene.surfaces,*result.scene.objects]),
               "relative_depth_only": True}
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--room", choices=["living_room", "bed_room", "study_room"], required=True)
    parser.add_argument("--live", action="store_true", help="Explicitly authorize at most one live request")
    asyncio.run(run(parser.parse_args()))
