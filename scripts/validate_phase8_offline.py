"""Check existing photo/scene alignment and region geometry; no network."""
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"backend"))
from app.schemas.spatial import SpatialResponse
from app.shopping.preview import compose, region_usable_for_preview, preview_score
from PIL import Image

def main():
    results=[]
    for name in ("living_room","bed_room","study_room"):
        src=SpatialResponse.model_validate_json((ROOT/"test_results"/"phase_3"/f"{name}_spatial_result.json").read_text(encoding="utf-8"))
        photo=(ROOT/"room_test_images"/f"{name}.jpeg").read_bytes()
        result=compose(src,photo,[])
        assert result["before_png"]==result["after_png"]
        w,h=src.scene.image_width,src.scene.image_height
        usable=[r for r in src.region_details if region_usable_for_preview(r.bbox_px_exclusive,w,h)]
        # Synthetic shape geometry only; these are not catalog photos or verified products.
        scores={}
        for shape,dimensions in {"square":(300,300),"portrait":(100,300),"landscape":(300,100)}.items():
            eligible=[]
            for r in usable:
                try:
                    score=preview_score(Image.new("RGBA",dimensions,"red"),r.bbox_px_exclusive,w,h)
                    eligible.append({"region_id":r.region_id,"coverage":round(score[0],4),"min_visible_px":score[1]})
                except ValueError:pass
            scores[shape]=eligible
        results.append({"room":name,"dimensions":[w,h],"image_alignment_verified":True,"regions":len(src.region_details),"usable_regions":len(usable),"synthetic_aspect_geometry":scores,"no_selection_original_unchanged":True,"real_catalog_render":"not attempted","external_requests":0})
    out=ROOT/"test_results"/"phase_8_refinement"/"offline_geometry.json"
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(results,indent=2),encoding="utf-8")
    for r in results:print(r["room"],r["usable_regions"],"/",r["regions"],"usable regions; original unchanged")
if __name__=="__main__":main()
