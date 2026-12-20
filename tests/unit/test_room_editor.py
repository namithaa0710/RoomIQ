import io,json,unittest
from PIL import Image
from app.perception.image_utils import validate_and_preprocess_image
from app.perception.sam3 import parse_sam3_response
from app.perception.editor import editor_index,duplicate_groups,raster,area
from app.perception.pipeline import merge_scenes
from app.perception.object_policy import mobility,normalize_label
from app.api.editor_routes import prepare,examples,example

def fixture(labels):
    out=io.BytesIO();Image.new("RGB",(100,100),"white").save(out,format="PNG")
    photo=out.getvalue();im=validate_and_preprocess_image(photo)
    concepts=list(dict.fromkeys(l for l,_ in labels))
    payload={"prompt_results":[{"echo":{"text":l},"predictions":[{"confidence":.9,"masks":[r]} for key,r in labels if key==l]} for l in concepts]}
    return photo,parse_sam3_response(payload,im,concepts)

def ring(x,y,X,Y):return [[x,y],[X,y],[X,Y],[x,Y]]

class EditorTests(unittest.TestCase):
    def test_duplicate_groups_within_and_cross_category(self):
        _,s=fixture([("plant",ring(10,10,40,40)),("houseplant",ring(10,10,40,40)),("plant",ring(10,10,40,40)),("plant",ring(61,61,90,90))])
        original=s.model_dump_json()
        e=editor_index(s)
        self.assertEqual(e["duplicate_count"],2)
        self.assertEqual(len(e["objects"]),2)
        self.assertEqual(len(e["objects"][0]["source_ids"]),3)
        self.assertEqual(s.model_dump_json(),original)
        self.assertGreater(area(raster(s.objects[0],100,100)),0)
    def test_nested_and_similar_shapes(self):
        _,s=fixture([("sofa",ring(5,5,90,90)),("pillow",ring(15,15,30,30)),("bed",ring(5,5,90,90)),("headboard",ring(5,5,90,12)),("plant",ring(10,10,40,40)),("vase",ring(10,10,40,40))])
        self.assertEqual(len(editor_index(s)["objects"]),6)
    def test_same_family_part_whole_grouping(self):
        # Full cupboard (10..90) contains left door (10..48) and right door (52..90) -> 1 grouped cupboard
        _,s=fixture([("cabinet",ring(10,10,48,90)),("cabinet",ring(52,10,90,90)),("cabinet",ring(10,10,90,90))])
        e=editor_index(s)
        self.assertEqual(len(e["objects"]),1)
        self.assertEqual(e["duplicate_count"],2)
        self.assertEqual(e["objects"][0]["id"],s.objects[2].id)
        self.assertEqual(len(e["objects"][0]["source_ids"]),3)
    def test_mobility_and_unknown(self):
        self.assertTrue(mobility("office chair"))
        self.assertFalse(mobility("wall shelf"))
        self.assertFalse(mobility("plant",False))
        self.assertIsNone(mobility("cabinet"))
        self.assertEqual(normalize_label("Houseplant"),"plant")
        _,s=fixture([("wall",ring(0,0,99,99)),("window blind",ring(5,5,30,30)),("cabinet",ring(5,50,30,90)),("chair",ring(50,50,90,90))])
        e=editor_index(s)
        self.assertEqual(len(e["protected_surface_ids"]),1)
        self.assertEqual({o["category"]:o["status"] for o in e["objects"]},{"window blind":"protected","cabinet":"confirm","chair":"removable"})
    def test_conflicting_protected_alias_keeps_both(self):
        _,s=fixture([("plant",ring(5,5,50,50)),("potted plant",ring(5,5,50,50))])
        s.objects[0].movable=False
        self.assertEqual(len(editor_index(s)["objects"]),2)
    def test_within_batch_merge(self):
        _,s=fixture([("chair",ring(10,10,50,50)),("chair",ring(10,10,50,50))])
        merged,notes=merge_scenes([s])
        self.assertEqual(len(merged.objects),1)
        self.assertEqual(len(notes),1)
        self.assertEqual(merged.objects[0].id,s.objects[0].id)
        self.assertEqual(len(s.objects),2)
    def test_prepare_alignment_and_examples(self):
        photo,scene=fixture([("chair",ring(10,10,50,50))])
        e=prepare(scene.model_dump_json().encode(),photo)
        self.assertEqual(e["external_requests"],0)
        self.assertEqual(e["image_sha256"],scene.image_sha256)
        out=io.BytesIO();Image.new("RGB",(100,100),"black").save(out,format="PNG")
        with self.assertRaises(ValueError):prepare(scene.model_dump_json().encode(),out.getvalue())
        self.assertEqual(len(examples()),3)
        for ex in examples():
            data=example(ex["id"])
            self.assertEqual(data["external_requests"],0)
            source=[sid for o in data["objects"] for sid in o["source_ids"]]
            self.assertEqual(len(set(source)),data["source_object_count"])
            self.assertTrue(all(o["area_px"]>0 for o in data["objects"]))
