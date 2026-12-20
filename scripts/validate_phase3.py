"""Offline validation of one or all saved Phase 2 rooms. No cloud calls."""
import argparse
import base64
import json
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"backend"))
from app.perception.spatial import analyze_spatial

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--room",choices=["living_room","bed_room","study_room","all"],default="all")
    p.add_argument("--photo",type=Path,help="Optional exact original photo; only for one room.")
    p.add_argument("--depth-result",type=Path,help="Optional custom Phase 2 JSON path; only for one room.")
    p.add_argument("--output-dir",type=Path,default=ROOT/"test_results"/"phase_3")
    a=p.parse_args()
    if a.room=="all" and (a.photo or a.depth_result):p.error("Select a single room with --photo or --depth-result.")
    out=a.output_dir;out.mkdir(parents=True,exist_ok=True)
    for room in (["living_room","bed_room","study_room"] if a.room=="all" else [a.room]):
        source=a.depth_result or ROOT/"test_results"/"phase_2"/f"{room}_depth_result.json"
        result=analyze_spatial(source.read_bytes(),a.photo.read_bytes() if a.photo else None)
        (out/f"{room}_spatial_result.json").write_text(result.model_dump_json(indent=2),encoding="utf-8")
        for k in ["classification","overlay"]:
            (out/f"{room}_{k}.png").write_bytes(base64.b64decode(getattr(result,k+"_png")))
        print(json.dumps({"room":room,"regions":len(result.region_details),"coverage":result.coverage.model_dump(),
                          "latency_ms":result.latency_ms,"external_requests":result.external_requests,
                          "estimated_credits":result.estimated_credits,"overlay_source":result.overlay_source,
                          "regions_by_surface":[{"surface":r.surface_type,"area_px":r.area_px,"score":r.score} for r in result.region_details]},indent=2))

if __name__=="__main__":main()
