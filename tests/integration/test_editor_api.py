import unittest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api.routes import router
from tests.unit.test_room_editor import fixture,ring

class EditorAPI(unittest.TestCase):
    def test_offline_routes(self):
        app=FastAPI();app.include_router(router)
        with TestClient(app) as c:
            self.assertEqual(c.get("/api/v1/editor/examples").status_code,200)
            r=c.get("/api/v1/editor/examples/living_room")
            self.assertEqual(r.status_code,200,r.text[:300])
            self.assertEqual(r.json()["external_requests"],0)
            self.assertEqual(c.get("/api/v1/editor/examples/unknown").status_code,404)
            photo,s=fixture([("chair",ring(5,5,50,50))])
            files={"scene_file":("scene.json",s.model_dump_json()),"file":("room.png",photo)}
            r=c.post("/api/v1/editor/prepare",files=files)
            self.assertEqual(r.status_code,200,r.text[:300])
            self.assertEqual(r.json()["objects"][0]["status"],"removable")
            files["file"]=("bad.png",b"invalid")
            self.assertEqual(c.post("/api/v1/editor/prepare",files=files).status_code,400)
