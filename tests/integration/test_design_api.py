import json
import tempfile
import unittest
from pathlib import Path
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api.routes import router
from app.config import Settings
from app.core.cache import LocalArtifactCache
from app.core.quota import QuotaLedger

class DesignApiTests(unittest.TestCase):
    def test_route_rejects_bad_request_without_provider(self):
        with tempfile.TemporaryDirectory() as tmp:
            app=FastAPI();app.include_router(router)
            p=Path(tmp)
            app.state.settings=Settings(_env_file=None)
            app.state.cache=LocalArtifactCache(p/"cache")
            app.state.quota_ledger=QuotaLedger(p/"ledger.json")
            with TestClient(app) as client:
                res=client.post("/api/v1/design/reason",files={"spatial_file":("bad.json",b"{}","application/json")},
                    data={"request_json":json.dumps({"instruction":"design","budget_inr":5000})})
                self.assertEqual(res.status_code,400,res.text)
                self.assertEqual(app.state.quota_ledger.get_state().providers,{})
if __name__=="__main__":unittest.main()
