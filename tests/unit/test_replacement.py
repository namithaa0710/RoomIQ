"""Offline replacement tests; no real Amazon data or provider calls."""
import io
import unittest
import numpy as np
from PIL import Image,ImageDraw
from app.schemas.scene import RoomScene
from app.shopping.catalog import Product
from app.shopping.replacement import (ReplacementRequest,targets,requirement,matches,canonical_room,
    render_candidate,fill_small_gaps,response)
from app.perception.image_utils import validate_and_preprocess_image

def bytes_of(im):
    out=io.BytesIO(); im.save(out,format="PNG"); return out.getvalue()

def sample():
    im=Image.new("RGB",(100,100),(160,160,160))
    ImageDraw.Draw(im).rectangle((20,20,49,49),fill=(180,0,0))
    photo=bytes_of(im)
    def ring(x,y,X,Y): return [{"x":a,"y":b} for a,b in [(x,y),(X,y),(X,Y),(x,Y)]]
    scene=RoomScene.model_validate({"scene_id":"mock","image_sha256":validate_and_preprocess_image(photo).sha256,
        "image_width":100,"image_height":100,
        "surfaces":[{"id":"wall","type":"wall","confidence":1,"polygon_px":ring(0,0,99,99)}],
        "objects":[{"id":"paint","category":"picture frame","movable":None,"confidence":.9,
                    "bbox":{"x_min":20,"y_min":20,"x_max":49,"y_max":49},"polygon_px":ring(20,20,49,49)}]})
    product=Product(asin="B000TEST01",title="Mock framed print wall art",price_inr=200,url="https://www.amazon.in/dp/B000TEST01",image_url="https://m.media-amazon.com/images/mock.png")
    cut=Image.new("RGB",(40,40),"white")
    ImageDraw.Draw(cut).rectangle((5,5,34,34),fill="green")
    return scene,photo,product,bytes_of(cut)

class ReplacementTests(unittest.TestCase):
    def test_dynamic_category_and_confirmation(self):
        scene,_,_,_=sample()
        self.assertTrue(targets(scene)[0]["eligible"])
        req=ReplacementRequest(target_object_id="paint",budget_inr=500,style="modern")
        with self.assertRaises(ValueError): requirement(scene,req)
        _,r=requirement(scene,req.model_copy(update={"confirm_movable":True}))
        self.assertEqual(r.search_query,"modern wall art")
        self.assertEqual(r.placement_surface,"existing_location")
        scene.objects[0].movable=False
        self.assertFalse(targets(scene)[0]["eligible"])
    def test_title_filter(self):
        self.assertTrue(matches("sofa","Modern 3 seater couch"))
        self.assertFalse(matches("sofa","Sofa cover"))
        self.assertFalse(matches("desk","Desk lamp"))
        self.assertFalse(matches("bed","Bed mattress"))
    def test_replace_pixels_only_inside_original_mask(self):
        scene,photo,p,raw=sample()
        base=canonical_room(scene,photo)
        after,meta,_=render_candidate(scene,base,scene.objects[0],p,raw)
        diff=np.any(np.array(base)!=np.array(after),axis=2)
        self.assertTrue(diff.any())
        diff[20:50,20:50]=False
        self.assertFalse(diff.any())
        self.assertEqual(meta["background_estimated_pixels"],0)
        self.assertEqual(meta["asin"],p.asin)
    def test_protected_object(self):
        scene,photo,p,raw=sample()
        scene.objects.append(scene.objects[0].model_copy(update={"id":"other"}))
        with self.assertRaises(ValueError):render_candidate(scene,canonical_room(scene,photo),scene.objects[0],p,raw)
    def test_shape_mismatch(self):
        scene,photo,p,_=sample()
        cut=Image.new("RGBA",(40,40))
        ImageDraw.Draw(cut).rectangle((12,5,20,34),fill="green")
        with self.assertRaises(ValueError):render_candidate(scene,canonical_room(scene,photo),scene.objects[0],p,bytes_of(cut))
    def test_small_gap_algorithm(self):
        rgb=np.full((9,9,3),200,dtype=np.uint8); rgb[3:6,3:6]=0
        gap=np.zeros((9,9),bool);gap[3:6,3:6]=True
        result=fill_small_gaps(rgb,gap,~gap)
        self.assertTrue((result[gap]==200).all())
        with self.assertRaises(ValueError):fill_small_gaps(rgb,gap,np.zeros_like(gap))
    def test_mismatched_photo_and_fallback(self):
        scene,photo,_,_=sample()
        with self.assertRaises(ValueError):canonical_room(scene,bytes_of(Image.new("RGB",(100,100),"blue")))
        r=response(canonical_room(scene,photo))
        self.assertEqual(r["before_png"],r["after_png"])
