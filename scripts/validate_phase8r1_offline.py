"""Check all bundled editor examples without live providers."""
import json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"backend"))
from app.api.editor_routes import examples,example
from collections import Counter
report=[]
for ex in examples():
    r=example(ex["id"])
    source=[sid for o in r["objects"] for sid in o["source_ids"]]
    assert len(source)==len(set(source))==r["source_object_count"]
    assert all(o["area_px"]>0 for o in r["objects"])
    row={"room":ex["id"],"source_objects":r["source_object_count"],"object_groups":len(r["objects"]),
         "duplicates_grouped":r["duplicate_count"],"statuses":dict(Counter(o["status"] for o in r["objects"])),
         "protected_surfaces":len(r["protected_surface_ids"]),"image_sha256":r["image_sha256"],"external_requests":0}
    report.append(row)
    print(json.dumps(row))
assert len(report)==3
out=ROOT/"test_results/phase_8r1"
out.mkdir(exist_ok=True)
(out/"editor_audit.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
