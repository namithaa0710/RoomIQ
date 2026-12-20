import unittest,json
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api.routes import router
from app.editor.powerpaint import ModelUnavailable
from tests.unit.test_room_editor import fixture,ring
class RemovalAPI(unittest.TestCase):
    def test_mask_only_route_and_model_unavailable(self):
        app=FastAPI();app.include_router(router)
        photo,s=fixture([("chair",ring(10,10,40,40))])
        data={"selection_json":json.dumps({"image_sha256":s.image_sha256,"selected_ids":["obj-chair-1"]}),"mask_only":"true"}
        files={"scene_file":("scene.json",s.model_dump_json()),"file":("room.png",photo)}
        with TestClient(app) as client:
            self.assertEqual(client.get("/api/v1/editor/removal/status").status_code,200)
            r=client.post("/api/v1/editor/removal",data=data,files=files)
            self.assertEqual(r.status_code,200,r.text[:300]);self.assertGreater(r.json()["edited_pixels"],0)
            self.assertEqual(r.json()["external_requests"],0)
            with patch("app.api.editor_routes.render",side_effect=ModelUnavailable("Install model")):
                r=client.post("/api/v1/editor/removal",data={**data,"mask_only":"false"},files=files)
                self.assertEqual(r.status_code,503)
            r=client.post("/api/v1/editor/removal",data={**data,"example_id":"living_room"},files=files)
            self.assertEqual(r.status_code,400)
