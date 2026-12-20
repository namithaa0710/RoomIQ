import io,base64,tempfile,unittest
from pathlib import Path
import numpy as np
from PIL import Image
from app.editor.removal import RemovalSelection,build_mask,render,crop_context
from app.editor.powerpaint import prepare_inputs
from app.perception.image_utils import validate_and_preprocess_image
from app.core.cache import LocalArtifactCache
from tests.unit.test_room_editor import fixture,ring

def selection(s,ids,**kw):
    return RemovalSelection(image_sha256=s.image_sha256,selected_ids=ids,**kw)
def decode(encoded):
    return np.array(Image.open(io.BytesIO(base64.b64decode(encoded))).convert("RGB"))

class RemovalTests(unittest.TestCase):
    def test_mask_preserves_other_and_fixed(self):
        _,s=fixture([("chair",ring(10,10,50,50)),("vase",ring(25,25,35,35)),("outlet",ring(45,45,60,60)),("wall",ring(0,0,99,99))])
        m,meta=build_mask(s,selection(s,["obj-chair-1"],expand_px=3))
        self.assertTrue(m[12,12]);self.assertFalse(m[30,30]);self.assertFalse(m[48,48]);self.assertTrue(meta["preserved_overlap_pixels"]>0)
    def test_protected_and_uncertain(self):
        _,s=fixture([("outlet",ring(5,5,10,10)),("cabinet",ring(20,20,70,70))])
        with self.assertRaises(ValueError):build_mask(s,selection(s,["obj-outlet-1"]))
        with self.assertRaises(ValueError):build_mask(s,selection(s,["obj-cabinet-1"]))
        self.assertTrue(build_mask(s,selection(s,["obj-cabinet-1"],confirmed_ids=["obj-cabinet-1"]))[0].any())
    def test_mismatch_and_invalid_id(self):
        _,s=fixture([("chair",ring(5,5,20,20))])
        with self.assertRaises(ValueError):build_mask(s,selection(s,["fake"]))
        with self.assertRaises(ValueError):build_mask(s,RemovalSelection(image_sha256="0"*64,selected_ids=["obj-chair-1"]))
    def test_containing_override_never_fixed(self):
        _,s=fixture([("bed",ring(0,0,90,90)),("pillow",ring(20,20,30,30)),("outlet",ring(22,22,25,25))])
        with self.assertRaises(ValueError):build_mask(s,selection(s,["obj-pillow-1"]))
        m,meta=build_mask(s,selection(s,["obj-pillow-1"],allow_containing_overlap=True))
        self.assertTrue(m[29,29]);self.assertFalse(m[23,23]);self.assertIn("obj-bed-1",meta["allowed_containing_ids"])
    def test_multiple_and_grouped_masks(self):
        _,s=fixture([("plant",ring(10,10,25,25)),("potted plant",ring(10,10,26,26)),("chair",ring(60,60,80,80))])
        from app.perception.editor import editor_index
        ids=[o["id"] for o in editor_index(s)["objects"]]
        m,_=build_mask(s,selection(s,ids,expand_px=0))
        self.assertTrue(m[26,26]);self.assertTrue(m[70,70]);self.assertFalse(m[45,45])
    def test_model_contract_and_composite_mock(self):
        photo,s=fixture([("chair",ring(10,10,40,40))]);canonical=validate_and_preprocess_image(photo)
        b=selection(s,["obj-chair-1"])
        calls=[]
        def fake_model(image,mask):
            a,m=prepare_inputs(image,mask)
            self.assertEqual(a.size,(512,512));self.assertEqual(m.size,(512,512))
            self.assertTrue(set(np.unique(m))<={0,255})
            calls.append(1);return Image.new("RGB",(512,512),"red")
        with tempfile.TemporaryDirectory() as temp:
            cache=LocalArtifactCache(Path(temp))
            result=render(s,canonical,b,cache=cache,runner=fake_model)
            mask=decode(result["mask_png"])[:,:,0]>0;before=decode(result["before_png"]);after=decode(result["after_png"])
            self.assertTrue(np.array_equal(before[~mask],after[~mask]));self.assertTrue((after[mask,0]==255).all())
            replay=render(s,canonical,b,cache=cache,runner=fake_model)
            self.assertTrue(replay["cache_hit"]);self.assertEqual(len(calls),1);self.assertEqual(result["after_png"],replay["after_png"])

    def test_blanket_prompt_and_override(self):
        from app.editor.removal import reconstruction_prompt
        _,s=fixture([("blanket",ring(10,10,40,40))])
        body=selection(s,["obj-blanket-1"])
        prompt,negative,cats=reconstruction_prompt(s,body)
        self.assertIn("original furniture shape",prompt)
        self.assertIn("blanket",negative)
        self.assertEqual(cats,["blanket"])
        self.assertEqual(reconstruction_prompt(s,body.model_copy(update={"background_prompt":"smooth beige bedspread"}))[0],"smooth beige bedspread")

    def test_settings_change_cache_identity(self):
        photo,s=fixture([("chair",ring(10,10,40,40))])
        canonical=validate_and_preprocess_image(photo)
        body=selection(s,["obj-chair-1"])
        fake=lambda im,m:Image.new("RGB",(512,512),"blue")
        with tempfile.TemporaryDirectory() as temp:
            cache=LocalArtifactCache(Path(temp))
            a=render(s,canonical,body,cache=cache,runner=fake)
            for update in ({"seed":99},{"background_prompt":"new prompt"},{"steps":30},{"task":"text-guided"}):
                b=render(s,canonical,body.model_copy(update=update),cache=cache,runner=fake)
                self.assertNotEqual(a["result_id"],b["result_id"])
                self.assertFalse(b["cache_hit"])

    def test_no_model_no_fallback(self):
        from unittest.mock import patch
        from app.editor.powerpaint import ModelUnavailable
        photo,s=fixture([("chair",ring(10,10,40,40))])
        with patch("app.editor.removal.status",return_value={"ready":False,"fingerprint":None}):
            with self.assertRaises(ModelUnavailable):
                render(s,validate_and_preprocess_image(photo),selection(s,["obj-chair-1"]))
