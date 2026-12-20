import tempfile,unittest
from pathlib import Path
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api.routes import router
from app.config import Settings
from tests.unit.test_diy import idea
from app.diy.models import CompletedDIY
class DIYAPI(unittest.TestCase):
    def test_history_complete_and_auth(self):
        with tempfile.TemporaryDirectory() as t:
            app=FastAPI();app.include_router(router)
            app.state.settings=Settings(_env_file=None,roomiq_env="test",roomiq_diy_sqlite_path=Path(t)/"data.sqlite")
            c=TestClient(app)
            record=CompletedDIY(scene_key="a"*64,idea=idea()).model_dump(mode="json")
            self.assertEqual(c.get("/api/v1/diy/history").json(),{"completed":[]})
            self.assertTrue(c.post("/api/v1/diy/complete",json=record).json()["created"])
            self.assertFalse(c.post("/api/v1/diy/complete",json=record).json()["created"])
            self.assertEqual(len(c.get("/api/v1/diy/history").json()["completed"]),1)
            app.state.settings.roomiq_env="production"
            self.assertEqual(c.get("/api/v1/diy/history").status_code,401)
            self.assertEqual(c.post("/api/v1/diy/complete",json=record).status_code,401)
