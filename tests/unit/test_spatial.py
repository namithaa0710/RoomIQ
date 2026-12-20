import base64
import io
import json
import unittest
import numpy as np
from PIL import Image
from app.perception.spatial import analyze_spatial, _largest_rectangle, entity_mask, load_depth_result
from app.perception.depth import encode_depth
from app.schemas.scene import RoomScene

def fixture():
    w,h=120,100
    depth=np.tile(np.linspace(0,1,w,dtype=np.float32),(h,1))
    def rect(x0,y0,x1,y1):
        return [{"x":x,"y":y} for x,y in [(x0,y0),(x1,y0),(x1,y1),(x0,y1)]]
    scene={"scene_id":"sample","image_sha256":"a"*64,"image_width":w,"image_height":h,"surfaces":[
        {"id":"wall","type":"wall","confidence":.9,"polygon_px":rect(5,5,110,80)},
        {"id":"window","type":"window","confidence":.9,"polygon_px":rect(45,15,70,45)}],
        "objects":[{"id":"object","category":"sofa","confidence":.9,"bbox":{"x_min":15,"y_min":50,"x_max":95,"y_max":80},
                    "polygons_px":[rect(15,50,35,80),rect(75,50,95,80)]}],
        "depth":{"image_sha256":"a"*64,"map_ref":"b"*64,"width":w,"height":h,"generated_at":"2026-01-01T00:00:00Z"}}
    return {"scene":scene,"normalized_depth_png16":encode_depth(depth)}

def run(data):
    return analyze_spatial(json.dumps(data).encode())

class TestSpatial(unittest.TestCase):
    def test_largest_rect_never_fills_hole(self):
        mask=np.ones((12,12),bool); mask[3:8,3:8]=False
        a=_largest_rectangle(mask,2,4)
        x,y,x1,y1=a; self.assertTrue(mask[y:y1,x:x1].all())
        self.assertEqual((x1-x)*(y1-y),48)

    def test_coverage_and_entity_exclusion(self):
        data=fixture(); r=run(data)
        self.assertGreater(len(r.region_details),0)
        self.assertEqual(r.external_requests,0)
        c=r.coverage
        self.assertEqual(c.total_pixels,c.blocked_pixels+c.unknown_pixels+c.noneligible_surface_pixels+c.eligible_pixels)
        self.assertEqual(c.selected_candidate_pixels,sum(x.area_px for x in r.region_details))
        s=RoomScene.model_validate(data["scene"])
        objects=entity_mask(s.objects[0],120,100)|entity_mask(s.surfaces[1],120,100)
        support=entity_mask(s.surfaces[0],120,100)
        for d in r.region_details:
            b=d.bbox_px_exclusive;x,y,x1,y1=map(int,[b.x_min,b.y_min,b.x_max,b.y_max])
            self.assertTrue(support[y:y1,x:x1].all())
            self.assertFalse(objects[y:y1,x:x1].any())
            self.assertEqual(d.fit_status,"physical_fit_unverified")
        self.assertEqual(r.scene.objects,s.objects)
        self.assertEqual(r.scene.surfaces,s.surfaces)

    def test_missing_support_never_creates_candidates(self):
        a=fixture();a["scene"]["surfaces"]=[]
        r=run(a);self.assertEqual(r.region_details,[]);self.assertGreater(r.coverage.unknown_pixels,0)

    def test_low_confidence_support(self):
        a=fixture();a["scene"]["surfaces"][0]["confidence"]=.2
        self.assertEqual(run(a).region_details,[])

    def test_unknown_object_missing_polygon_bbox_block(self):
        a=fixture();a["scene"]["objects"][0]["polygons_px"]=[]
        r=run(a)
        for d in r.region_details:
            b=d.bbox_px_exclusive
            self.assertFalse(b.x_min<95 and b.x_max>15 and b.y_min<80 and b.y_max>50)

    def test_bad_metadata_or_dimensions_or_visualization(self):
        for field in ["image_sha256","width","encoding"]:
            a=fixture();a["scene"]["depth"][field]="bad"
            with self.assertRaises(ValueError):run(a)
        a=fixture();a["normalized_depth_png16"]=encode_depth(np.tile(np.linspace(0,1,100),(100,1)))
        with self.assertRaises(ValueError):run(a)
        a=fixture();del a["normalized_depth_png16"]
        with self.assertRaises(ValueError):run(a)

    def test_depth_discontinuity_blocks(self):
        a=fixture(); depth=np.zeros((100,120),np.float32);depth[:,60:]=.9
        a["normalized_depth_png16"]=encode_depth(depth)
        for d in run(a).region_details:
            b=d.bbox_px_exclusive
            self.assertFalse(b.x_min<=60<b.x_max)

    def test_stats_mismatch_stops(self):
        a=fixture();a["scene"]["objects"][0]["depth_stats"]={"median":.1,"minimum":.1,"maximum":.1,"p10":.1,"p90":.1,"pixel_count":1}
        with self.assertRaisesRegex(ValueError,"pixel-count mismatch"):run(a)

    def test_determinism(self):
        a=fixture();r=run(a);s=run(a)
        self.assertEqual(r.region_details,s.region_details)
        self.assertEqual(r.classification_png,s.classification_png)

    def test_wrong_original_rejected(self):
        a=fixture();buf=io.BytesIO();Image.new("RGB",(120,100),"white").save(buf,"JPEG")
        with self.assertRaises(ValueError):analyze_spatial(json.dumps(a).encode(),buf.getvalue())

if __name__=="__main__":unittest.main()
