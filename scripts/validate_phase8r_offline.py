"""Audit real saved rooms for eligible existing-object targets, without provider calls."""
import sys,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"backend"))
from app.shopping.replacement import scene_from,targets,canonical_room
report=[]
for path in sorted((ROOT/"test_results/phase_3").glob("*_spatial_result.json")):
    name=path.name.removesuffix("_spatial_result.json")
    scene=scene_from(path.read_bytes())
    canonical_room(scene,(ROOT/"room_test_images"/(name+".jpeg")).read_bytes())
    rows=targets(scene)
    report.append({"room":name,"detected_objects":len(rows),"eligible_count":sum(r["eligible"] for r in rows),
                   "eligible":[r for r in rows if r["eligible"]],"excluded":[r for r in rows if not r["eligible"]]})
    print(name,report[-1]["eligible_count"],"/",len(rows),"eligible; exact photo hash verified")
out=ROOT/"test_results/phase_8r"
out.mkdir(exist_ok=True)
(out/"target_audit.json").write_text(json.dumps({"rooms":report,"external_requests":0,"real_replacement_renders":0},indent=2),encoding="utf-8")
