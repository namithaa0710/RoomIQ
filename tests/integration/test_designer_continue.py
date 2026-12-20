"""Offline regression for the edited-photo continuation endpoint."""
import base64
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from PIL import Image

from app.config import Settings
from app.main import create_app
from app.api import design_agent_routes as route
from app.perception.image_utils import validate_and_preprocess_image
from app.reasoning.design_intent import digest
from app.shopping.replacement import scene_from
from app.voice.design_agent import State, Edit, Decision


class ContinuationTest(unittest.TestCase):
    def test_continue_from_exact_output_then_edit_again(self):
        root=Path(__file__).resolve().parents[2]
        raw=(root/"test_results/phase_1b/study_room_dynamic_result.json").read_bytes()
        original=scene_from(raw)
        with Image.open(root/"room_test_images/study_room.jpeg") as img:
            # Synthetic fixture only: real model calls are not made.
            im=img.convert("RGB")
            im.paste("red",(10,10,60,60))
            buf=io.BytesIO()
            im.save(buf,format="PNG")
        edited=buf.getvalue()
        canonical=validate_and_preprocess_image(edited)
        fresh=original.model_copy(update={"image_sha256":canonical.sha256})
        fresh_raw=fresh.model_dump_json().encode()
        with tempfile.TemporaryDirectory() as tmp:
            app=create_app(Settings(_env_file=None,roomiq_env="test",
                roomiq_cache_dir=Path(tmp)/"cache",roomiq_quota_ledger_path=Path(tmp)/"quota.json"))
            st=State("local-single-user",digest([original.image_sha256,original.model_dump(mode="json")]))
            st.stage="done";st.revision=3;st.memory="User prefers warm colors."
            st.messages=[{"role":"user","text":"Change the chair."},{"role":"assistant","text":"Completed."}]
            st.edits=[Edit(target_id="obj-office chair-1",action="replace",category="chair",budget=5000)]
            st.keep_ids={"obj-desk-1"};st.chosen={"obj-office chair-1":"B000000001"}
            st.products={"obj-office chair-1":[]};st.total_budget=5000
            st.result={"output_base64":base64.b64encode(edited).decode(),"output_mime":"image/png"}
            app.state.design_agent_sessions={st.id:st}
            def files(photo=edited,scene=fresh_raw):
                return {"file":("edited.png",photo,"image/png"),"scene_file":("scene.json",scene,"application/json")}
            def post(client,revision=3,upload=None):
                return client.post("/api/v1/voice/designer/continue",data={"session_id":st.id,"revision":revision},files=upload or files())
            with TestClient(app) as client:
                # Wrong scene, old revision, and different image must not mutate the result.
                bad=post(client,upload=files(scene=raw))
                self.assertEqual(bad.status_code,409,bad.text)
                self.assertEqual(post(client,revision=2).status_code,409)
                self.assertEqual(st.stage,"done")
                with patch.object(route,"owner",return_value="another-user"):
                    self.assertEqual(post(client).status_code,409)
                # Correct scene for a different photo still cannot continue.
                old=(root/"room_test_images/study_room.jpeg").read_bytes()
                self.assertEqual(post(client,upload=files(photo=old,scene=raw)).status_code,409)
                self.assertIsNotNone(st.result)
                result=post(client)
                self.assertEqual(result.status_code,200,result.text)
                d=result.json()
                self.assertEqual(d["session_id"],st.id)
                self.assertEqual(d["revision"],4)
                self.assertEqual(d["stage"],"discuss")
                self.assertEqual(d["messages"][0]["text"],"Change the chair.")
                self.assertIn("warm colors",st.memory)
                self.assertEqual(d["edits"],[])
                self.assertEqual(d["chosen"],{})
                self.assertEqual(d["keep_ids"],[])
                self.assertIsNone(d["mask_png"])
                self.assertIsNone(d["result"])
                self.assertEqual(post(client).status_code,409)
                with patch.object(route,"decide",new=AsyncMock(return_value=(Decision(action="discuss",reply="Next change?"),0))) as decide:
                    data={"session_id":st.id,"revision":4,"event":"message","text":"Change another object","language":"en","consent":"true","allow_live":"false"}
                    replay=client.post("/api/v1/voice/designer/chat",data=data,files=files())
                    self.assertEqual(replay.status_code,200,replay.text)
                    self.assertEqual(decide.await_count,1)
                    self.assertEqual(decide.call_args.args[3].image_sha256,canonical.sha256)
                    self.assertEqual(replay.json()["session_id"],st.id)
                    self.assertEqual(replay.json()["messages"][-1]["text"],"Next change?")
                    self.assertEqual(client.post("/api/v1/voice/designer/chat",data={**data,"revision":5},files=files(photo=old,scene=raw)).status_code,409)


if __name__=="__main__":
    unittest.main()
