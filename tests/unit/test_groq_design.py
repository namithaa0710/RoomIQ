"""Offline Groq and shared validator regression checks."""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path

import httpx
from app.config import Settings
from app.core.cache import LocalArtifactCache
from app.core.quota import QuotaLedger
from app.reasoning.design_intent import compact_scene, apply_proposal, verify_previous, _plan_hash, DesignUnavailable, DesignProviderError
from app.reasoning.groq_design import GroqDesignClient, NAMESPACE, ENDPOINT
from app.schemas.design_intent import DesignRequest, DesignPlan, ModelProposal
from tests.unit.test_design_intent import artifact, idea, proposal


def groq_response(payload, tokens=123):
    return httpx.Response(200, json={"choices":[{"finish_reason":"stop","message":{"content":json.dumps(payload)}}],"usage":{"total_tokens":tokens}})


class GroqTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.settings=Settings(_env_file=None,roomiq_unlimited_usage=False,groq_api_key="fake",roomiq_groq_free_tier_verified=True,roomiq_groq_zdr_verified=True)
        self.cache=LocalArtifactCache(self.root/"cache")
        self.ledger=QuotaLedger(self.root/"ledger.json")
        self.raw=artifact()
        self.req=DesignRequest(instruction="Design",budget_inr=1000,groq_consent=True,provider="groq",allow_live=True)
        self.calls=0
    def tearDown(self):self.temp.cleanup()

    async def call(self, handler, request=None):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            return await GroqDesignClient(self.settings,self.cache,self.ledger,http).plan(self.raw,request or self.req)

    def test_json_cache_and_credit(self):
        def handle(r):
            self.calls+=1
            self.assertEqual(str(r.url),ENDPOINT)
            self.assertEqual(r.headers["Authorization"],"Bearer fake")
            body=json.loads(r.content)
            self.assertEqual(body["response_format"],{"type":"json_object"})
            self.assertNotIn("classification_png",body["messages"][0]["content"])
            self.assertNotIn("polygon_px",body["messages"][0]["content"])
            return groq_response(proposal(idea()))
        a=asyncio.run(self.call(handle))
        b=asyncio.run(self.call(handle,self.req.model_copy(update={"allow_live":False})))
        self.assertEqual(a.plan,b.plan);self.assertEqual(a.provider,"groq");self.assertEqual(b.provider,"groq")
        self.assertEqual(b.requests,0);self.assertEqual(self.calls,1);self.assertEqual(a.tokens,123)
        self.assertEqual(self.ledger.get_state().providers["groq_qwen"].tokens_today,123)
        self.assertEqual(a.attempted_providers,["groq"])

    def test_missing_consent_and_verification(self):
        def no(r):self.fail("No network")
        with self.assertRaises(DesignUnavailable):asyncio.run(self.call(no,self.req.model_copy(update={"groq_consent":False})))
        self.settings.roomiq_groq_zdr_verified=False
        with self.assertRaises(DesignUnavailable):asyncio.run(self.call(no))
        self.settings.roomiq_groq_zdr_verified=True
        self.settings.roomiq_groq_free_tier_verified=False
        with self.assertRaises(DesignUnavailable):asyncio.run(self.call(no))

    def test_invalid_output_not_cached(self):
        with self.assertRaises(DesignProviderError):
            asyncio.run(self.call(lambda r:groq_response(proposal(idea("invented")))))
        with self.assertRaises(DesignUnavailable):
            asyncio.run(self.call(lambda r:self.fail("No network"),self.req.model_copy(update={"allow_live":False})))
        self.assertEqual(len(list((self.cache.base_dir/NAMESPACE).glob("*.json"))),0)

    def test_failed_attempt_persists_and_usage_reserved(self):
        self.settings.roomiq_groq_live_attempt_limit=1
        with self.assertRaises(DesignProviderError):
            asyncio.run(self.call(lambda r:httpx.Response(503)))
        self.assertGreater(self.ledger.get_state().providers["groq_qwen"].tokens_today,0)
        # Use a new client, same persisted markers, no further request.
        with self.assertRaises(DesignUnavailable):
            asyncio.run(self.call(lambda r:self.fail("No additional request")))
        self.assertEqual(self.ledger.get_state().providers["groq_qwen"].requests_today,1)

    def test_unlimited_usage_ignores_local_groq_limits(self):
        self.settings.roomiq_unlimited_usage=True
        self.settings.roomiq_groq_tpm_limit=100
        self.settings.roomiq_groq_live_attempt_limit=0
        self.ledger.record_usage("groq_qwen",requests=1000,tokens=2_000_000)
        result=asyncio.run(self.call(lambda r:groq_response(proposal(idea()))))
        self.assertEqual(result.requests,1)
        self.assertFalse((self.cache.base_dir/"phase5_live_attempts"/"attempt_1.lock").exists())
        self.assertEqual(self.ledger.get_state().providers["groq_qwen"].requests_today,1001)

    def test_tamil_edit_and_lock(self):
        _,e,key=compact_scene(self.raw)
        initial=apply_proposal(ModelProposal.model_validate(proposal(idea(),idea("r2"))),self.req,e,key)
        a,b=initial.items
        edit=self.req.model_copy(update={"previous_plan":initial,"locked_item_ids":[a.item_id],"language":"ta","instruction":"மாற்று","budget_inr":850})
        reply={"message":"மாற்றப்பட்டது","patches":[{"operation":"update","item_id":b.item_id,"idea":idea("r2",300)}]}
        out=asyncio.run(self.call(lambda r:groq_response(reply),edit))
        self.assertEqual(out.plan.items[0],a)
        self.assertEqual(out.plan.items[1].item_id,b.item_id)
        self.assertEqual(out.plan.allocated_budget_inr,800)
        self.assertIn("மாற்றப்பட்டது",out.message)
        self.assertEqual(out.plan.language,"ta")
        replay=asyncio.run(self.call(lambda r:self.fail("No network"),edit.model_copy(update={"allow_live":False})))
        self.assertEqual(replay.plan,out.plan)

    def test_legacy_incompatible_plan_rejected_before_call(self):
        _,e,key=compact_scene(self.raw)
        p=apply_proposal(ModelProposal.model_validate(proposal(idea())),self.req,e,key)
        data=p.model_dump()
        data["items"][0]["requirements"][0].update(category="floor lamp",search_query="floor lamp")
        invalid=DesignPlan.model_validate(data)
        invalid=invalid.model_copy(update={"plan_id":_plan_hash(invalid)})
        with self.assertRaises(ValueError):
            verify_previous(self.req.model_copy(update={"previous_plan":invalid}),e,key)
        with self.assertRaises(ValueError):
            asyncio.run(self.call(lambda r:self.fail("No network"),self.req.model_copy(update={"previous_plan":invalid})))

    def test_clarification_not_sourced(self):
        _,e,key=compact_scene(self.raw)
        p=apply_proposal(ModelProposal.model_validate(proposal(idea())),self.req,e,key)
        out=asyncio.run(self.call(lambda r:groq_response({"message":"Clarify","clarification_needed":True}),self.req.model_copy(update={"previous_plan":p})))
        self.assertEqual(out.plan,p)
        self.assertEqual(out.sourcing_requirements,[])
