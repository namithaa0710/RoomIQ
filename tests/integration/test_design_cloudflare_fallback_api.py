"""Mock the real FastAPI endpoint and all three transport clients."""
import asyncio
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
from tests.unit.test_cloudflare_design import cf_response


class ThreeProviderTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();root=Path(self.tmp.name)
        self.app=FastAPI();self.app.include_router(router)
        self.settings=Settings(_env_file=None,roomiq_unlimited_usage=False,groq_api_key="fake",roomiq_groq_free_tier_verified=True,roomiq_groq_zdr_verified=True,
            gemini_api_key="fake",gemini_design_model="gemini-test",roomiq_gemini_free_tier_verified=True,roomiq_design_free_tier_verified=True,
            cloudflare_account_id="a"*32,cloudflare_api_token="fake",roomiq_cloudflare_free_tier_verified=True,roomiq_cloudflare_verified_remaining_neurons=10000)
        self.cache=LocalArtifactCache(root/"cache");self.ledger=QuotaLedger(root/"ledger.json")
        self.app.state.settings=self.settings;self.app.state.cache=self.cache;self.app.state.quota_ledger=self.ledger
        self.calls=[]
        self.request={"instruction":"Design","budget_inr":1000,"consent":True,"groq_consent":True,"cloudflare_consent":True,
                      "allow_live":True,"allow_live_fallback":True,"allow_third_live_call":True}
    def tearDown(self):self.tmp.cleanup()
    def post(self,g_status=503,q_status=429,c_status=200,changes=None):
        def g(r):
            self.calls.append("gemini")
            if g_status==200:return httpx.Response(200,json={"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":json.dumps(proposal(idea("fake")))}]}}]})
            return httpx.Response(g_status)
        def q(r):
            self.calls.append("groq");return httpx.Response(q_status)
        def c(r):
            self.calls.append("cloudflare")
            return cf_response(proposal(idea()),{"prompt_tokens":100,"completion_tokens":200}) if c_status==200 else httpx.Response(c_status)
        clients=[httpx.AsyncClient(transport=httpx.MockTransport(x)) for x in (g,q,c)]
        def factory(s,cache,ledger):return DesignReasoningRouter(s,cache,ledger,*clients)
        try:
            with patch("app.api.design_routes.DesignReasoningRouter",side_effect=factory):
                with TestClient(self.app) as client:
                    return client.post("/api/v1/design/reason",files={"spatial_file":("room.json",artifact(),"application/json")},data={"request_json":json.dumps(self.request|(changes or {}))})
        finally:
            async def close():
                for cl in clients:await cl.aclose()
            asyncio.run(close())

    def test_tertiary_and_cache_first(self):
        res=self.post();self.assertEqual(res.status_code,200,res.text)
        data=res.json();self.assertEqual(data["provider"],"cloudflare")
        self.assertEqual(data["requests"],3);self.assertEqual(data["attempted_providers"],["gemini","groq","cloudflare"])
        self.assertTrue(data["fallback_used"]);self.assertGreater(data["cloudflare_neurons"],0)
        replay=self.post(changes={"allow_live":False});self.assertEqual(replay.status_code,200,replay.text)
        self.assertEqual(replay.json()["requests"],0);self.assertEqual(replay.json()["cloudflare_neurons"],0)
        self.assertEqual(self.calls,["gemini","groq","cloudflare"])

    def test_legacy_two_call_cap(self):
        res=self.post(changes={"allow_third_live_call":False})
        self.assertEqual(res.status_code,503,res.text)
        self.assertEqual(res.json()["detail"]["requests"],2)
        self.assertEqual(self.calls,["gemini","groq"])

    def test_third_flag_without_second_permission(self):
        res=self.post(changes={"allow_live_fallback":False})
        self.assertEqual(res.status_code,503,res.text);self.assertEqual(self.calls,["gemini"])

    def test_all_exhausted(self):
        res=self.post(429,429,429)
        self.assertEqual(res.status_code,429,res.text)
        self.assertEqual(res.json()["detail"]["requests"],3)

    def test_no_cloudflare_consent(self):
        res=self.post(changes={"cloudflare_consent":False})
        self.assertEqual(res.status_code,503,res.text);self.assertEqual(self.calls,["gemini","groq"])

    def test_direct_cloudflare(self):
        res=self.post(changes={"provider":"cloudflare","consent":False,"groq_consent":False})
        self.assertEqual(res.status_code,200,res.text)
        self.assertEqual(res.json()["attempted_providers"],["cloudflare"]);self.assertEqual(self.calls,["cloudflare"])

    def test_previous_caps_dont_consume_outbound_allowance(self):
        self.settings.roomiq_design_live_attempt_limit=0;self.settings.roomiq_groq_live_attempt_limit=0
        res=self.post(changes={"allow_live_fallback":False,"allow_third_live_call":False})
        self.assertEqual(res.status_code,200,res.text);self.assertEqual(self.calls,["cloudflare"])
        self.assertEqual(res.json()["requests"],1)

    def test_invalid_output_stops(self):
        res=self.post(200)
        self.assertEqual(res.status_code,502,res.text);self.assertEqual(self.calls,["gemini"])
