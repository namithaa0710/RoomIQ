"""API fallback tests: mocked transports only."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api.routes import router
from app.config import Settings
from app.core.cache import LocalArtifactCache
from app.core.quota import QuotaLedger
from app.reasoning.router import DesignReasoningRouter
from tests.unit.test_design_intent import artifact, idea, proposal
from tests.unit.test_groq_design import groq_response

class FallbackApiTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        root=Path(self.temp.name)
        self.app=FastAPI();self.app.include_router(router)
        self.settings=Settings(_env_file=None,roomiq_unlimited_usage=False,groq_api_key="fake",roomiq_groq_free_tier_verified=True,roomiq_groq_zdr_verified=True,
            gemini_api_key="fake",gemini_design_model="gemini-test",roomiq_gemini_free_tier_verified=True,roomiq_design_free_tier_verified=True)
        self.cache=LocalArtifactCache(root/"cache");self.ledger=QuotaLedger(root/"ledger.json")
        self.app.state.settings=self.settings;self.app.state.cache=self.cache;self.app.state.quota_ledger=self.ledger
        self.calls=[]
        self.request={"instruction":"Design","budget_inr":1000,"consent":True,"groq_consent":True,"allow_live":True,"allow_live_fallback":True}
    def tearDown(self):self.temp.cleanup()
    def post(self, status=503, groq_status=200, changes=None):
        def g(r):
            self.calls.append("gemini")
            if status=="timeout":raise httpx.ReadTimeout("mock",request=r)
            if status==200:
                return httpx.Response(200,json={"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":json.dumps(proposal(idea("fake")))}]}}]})
            return httpx.Response(status)
        def q(r):
            self.calls.append("groq")
            return groq_response(proposal(idea())) if groq_status==200 else httpx.Response(groq_status)
        a=httpx.AsyncClient(transport=httpx.MockTransport(g))
        b=httpx.AsyncClient(transport=httpx.MockTransport(q))
        def factory(s,c,l):return DesignReasoningRouter(s,c,l,a,b)
        try:
            with patch("app.api.design_routes.DesignReasoningRouter",side_effect=factory):
                with TestClient(self.app) as client:
                    return client.post("/api/v1/design/reason",files={"spatial_file":("room.json",artifact(),"application/json")},data={"request_json":json.dumps(self.request| (changes or {}))})
        finally:
            import asyncio
            asyncio.run(a.aclose());asyncio.run(b.aclose())

    def test_503_fallback_and_cache_first(self):
        res=self.post()
        self.assertEqual(res.status_code,200,res.text)
        data=res.json();self.assertEqual(data["provider"],"groq");self.assertEqual(data["requests"],2)
        self.assertEqual(data["attempted_providers"],["gemini","groq"])
        self.assertTrue(data["fallback_used"]);self.assertEqual(self.calls,["gemini","groq"])
        replay=self.post(changes={"allow_live":False})
        self.assertEqual(replay.status_code,200,replay.text);self.assertEqual(replay.json()["requests"],0)
        self.assertEqual(self.calls,["gemini","groq"])

    def test_both_429(self):
        res=self.post(429,429)
        self.assertEqual(res.status_code,429,res.text)
        self.assertEqual(res.json()["detail"]["requests"],2)

    def test_timeout_fallback(self):
        self.assertEqual(self.post("timeout").status_code,200)
        self.assertEqual(self.calls,["gemini","groq"])

    def test_invalid_output_no_fallback(self):
        self.assertEqual(self.post(200).status_code,502)
        self.assertEqual(self.calls,["gemini"])

    def test_no_authorized_second_call(self):
        self.assertEqual(self.post(changes={"allow_live_fallback":False}).status_code,503)
        self.assertEqual(self.calls,["gemini"])

    def test_no_groq_consent(self):
        self.assertEqual(self.post(changes={"groq_consent":False}).status_code,503)
        self.assertEqual(self.calls,["gemini"])

    def test_direct_groq_no_gemini_consent(self):
        res=self.post(changes={"provider":"groq","consent":False})
        self.assertEqual(res.status_code,200,res.text)
        self.assertEqual(self.calls,["groq"])

    def test_phase4_cap_no_gemini_request(self):
        self.settings.roomiq_design_live_attempt_limit=0
        res=self.post(changes={"allow_live_fallback":False})
        self.assertEqual(res.status_code,200,res.text)
        self.assertEqual(self.calls,["groq"])
