import json
import unittest
import numpy as np
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api.spatial_routes import router
from app.perception.depth import encode_depth

class SpatialApiTests(unittest.TestCase):
    def test_offline_endpoint(self):
        app=FastAPI();app.include_router(router,prefix="/api/v1")
        w=h=100
        scene={"scene_id":"s","image_sha256":"a"*64,"image_width":w,"image_height":h,
            "surfaces":[{"id":"floor","type":"floor","confidence":.9,"polygon_px":[{"x":5,"y":5},{"x":95,"y":5},{"x":95,"y":95},{"x":5,"y":95}]}],
            "depth":{"image_sha256":"a"*64,"width":w,"height":h,"map_ref":"b"*64,"generated_at":"2026-01-01T00:00:00Z"}}
        payload={"scene":scene,"normalized_depth_png16":encode_depth(np.tile(np.linspace(0,1,w),(h,1)))}
        with TestClient(app) as client:
            def post(data):
                return client.post("/api/v1/perception/spatial",files={"depth_file":("result.json",json.dumps(data),"application/json")})
            response=post(payload)
            self.assertEqual(response.status_code,200,response.text[:500])
            self.assertEqual(response.json()["external_requests"],0)
            self.assertGreater(len(response.json()["region_details"]),0)
            self.assertEqual(post({"scene":scene}).status_code,400)

if __name__=="__main__":unittest.main()
