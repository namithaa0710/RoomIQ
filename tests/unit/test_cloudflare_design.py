"""Cloudflare adapter only — no network calls."""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
import httpx
from app.config import Settings
from app.core.cache import LocalArtifactCache
from app.core.quota import QuotaLedger
from app.reasoning.design_intent import DesignUnavailable, DesignProviderError, compact_scene, apply_proposal
from app.reasoning.cloudflare_design import CloudflareDesignClient, estimate_neurons, usage_neurons, NAMESPACE
from app.schemas.design_intent import DesignRequest, ModelProposal
from tests.unit.test_design_intent import artifact, idea, proposal


def cf_response(payload, usage=None, finish="stop"):
    body={"choices":[{"finish_reason":finish,"message":{"content":json.dumps(payload)}}]}
    if usage is not None: body["usage"]=usage
    return httpx.Response(200,json=body)


class CloudflareTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        root=Path(self.tmp.name)
        self.settings=Settings(_env_file=None,roomiq_unlimited_usage=False,cloudflare_account_id="a"*32,cloudflare_api_token="fake",
            roomiq_cloudflare_free_tier_verified=True,roomiq_cloudflare_verified_remaining_neurons=10000)
        self.cache=LocalArtifactCache(root/"cache")
        self.ledger=QuotaLedger(root/"ledger.json")
        self.raw=artifact()
        self.req=DesignRequest(instruction="Design",budget_inr=1000,provider="cloudflare",cloudflare_consent=True,allow_live=True)
    def tearDown(self): self.tmp.cleanup()

    async def call(self,handler,request=None):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            return await CloudflareDesignClient(self.settings,self.cache,self.ledger,http).plan(self.raw,request or self.req)

    def test_neuron_formula_and_usage(self):
        self.assertEqual(estimate_neurons(3500,500),289)
        self.assertEqual(estimate_neurons(1000000,0),40910)
        self.assertEqual(estimate_neurons(0,1000000),290910)
        self.assertEqual(usage_neurons({},400),(0,400,"estimated"))
        self.assertEqual(usage_neurons({"usage":{"total_tokens":100}},400),(100,400,"estimated"))
        self.assertEqual(usage_neurons({"usage":{"prompt_tokens":100,"completion_tokens":10,"total_tokens":150}},400),(150,estimate_neurons(100,50),"usage_based"))

    def test_live_request_reservation_and_cache(self):
        calls=[]
        def handler(r):
            calls.append(r)
            self.assertEqual(str(r.url),f"https://api.cloudflare.com/client/v4/accounts/{'a'*32}/ai/v1/chat/completions")
            self.assertEqual(r.headers["Authorization"],"Bearer fake")
            body=json.loads(r.content)
            self.assertEqual(body["model"],"@cf/qwen/qwen3.8-27b")
            self.assertEqual(body["reasoning_effort"],"low")
            self.assertEqual(body["response_format"],{"type":"json_object"})
            self.assertEqual(body["max_completion_tokens"],2048)
            self.assertFalse(body["store"]);self.assertFalse(body["stream"])
            self.assertNotIn("classification_png",body["messages"][0]["content"])
            self.assertNotIn("polygon_px",body["messages"][0]["content"])
            used=self.ledger.get_state().providers["cloudflare_qwen"]
            self.assertGreater(used.neurons_today,0);self.assertEqual(used.requests_today,1)
            return cf_response(proposal(idea()),{"prompt_tokens":1000,"completion_tokens":500,"total_tokens":1500})
        out=asyncio.run(self.call(handler))
        replay=asyncio.run(self.call(handler,self.req.model_copy(update={"allow_live":False})))
        self.assertEqual(out.plan,replay.plan);self.assertEqual(out.provider,"cloudflare")
        self.assertEqual(out.attempted_providers,["cloudflare"])
        self.assertEqual(out.tokens,1500);self.assertEqual(out.cloudflare_neurons,estimate_neurons(1000,500))
        self.assertEqual(out.cloudflare_neuron_accounting,"usage_based")
        self.assertTrue(replay.cache_hit);self.assertEqual(replay.requests,0);self.assertEqual(replay.cloudflare_neurons,0)
        self.assertEqual(len(calls),1)
        self.assertEqual(self.ledger.get_state().providers["cloudflare_qwen"].neurons_today,out.cloudflare_neurons)
        self.assertEqual(self.ledger.get_state().providers["cloudflare_qwen"].tokens_today,1500)

    def test_consent_for_live_and_cache(self):
        no=lambda r:self.fail("Outbound request forbidden")
        with self.assertRaises(DesignUnavailable):
            asyncio.run(self.call(no,self.req.model_copy(update={"cloudflare_consent":False})))
        asyncio.run(self.call(lambda r:cf_response(proposal(idea()))))
        with self.assertRaises(DesignUnavailable):
            asyncio.run(self.call(no,self.req.model_copy(update={"cloudflare_consent":False,"allow_live":False})))

    def test_free_tier_and_verified_headroom(self):
        no=lambda r:self.fail("Outbound request forbidden")
        self.settings.roomiq_cloudflare_free_tier_verified=False
        with self.assertRaises(DesignUnavailable):asyncio.run(self.call(no))
        self.settings.roomiq_cloudflare_free_tier_verified=True
        self.settings.roomiq_cloudflare_verified_remaining_neurons=0
        with self.assertRaises(DesignUnavailable):asyncio.run(self.call(no))
        self.settings.roomiq_cloudflare_verified_remaining_neurons=10000
        self.settings.roomiq_strict_free_tier_only=False
        with self.assertRaises(DesignUnavailable):asyncio.run(self.call(no))
        self.assertFalse((self.cache.base_dir/"phase6_live_attempts"/"attempt_1.lock").exists())

    def test_quota_already_used(self):
        self.ledger.record_usage("cloudflare_qwen",neurons=9900)
        with self.assertRaises(DesignUnavailable) as ctx:
            asyncio.run(self.call(lambda r:self.fail("Quota exceeded")))
        self.assertEqual(ctx.exception.kind,"quota")

    def test_missing_usage_and_attempt_persistence(self):
        result=asyncio.run(self.call(lambda r:cf_response(proposal(idea()))))
        self.assertGreater(result.cloudflare_neurons,0);self.assertEqual(result.cloudflare_neuron_accounting,"estimated")
        self.assertEqual(self.ledger.get_state().providers["cloudflare_qwen"].neurons_today,result.cloudflare_neurons)
        with self.assertRaises(DesignUnavailable):
            asyncio.run(self.call(lambda r:self.fail("Second attempt forbidden"),self.req.model_copy(update={"instruction":"Another design"})))

    def test_invalid_response_never_cached(self):
        with self.assertRaises(DesignProviderError):
            asyncio.run(self.call(lambda r:cf_response(proposal(idea("invented")))))
        self.assertFalse(list((self.cache.base_dir/NAMESPACE).glob("*.json")))
        self.assertGreater(self.ledger.get_state().providers["cloudflare_qwen"].neurons_today,0)

    def test_http_failure_charge_and_no_retry(self):
        with self.assertRaises(DesignProviderError) as ctx:
            asyncio.run(self.call(lambda r:httpx.Response(503)))
        self.assertEqual(ctx.exception.kind,"unavailable")
        self.assertGreater(self.ledger.get_state().providers["cloudflare_qwen"].neurons_today,0)
        self.assertEqual(self.ledger.get_state().providers["cloudflare_qwen"].requests_today,1)

    def test_truncated_response_rejected_with_reported_usage(self):
        with self.assertRaises(DesignProviderError):
            asyncio.run(self.call(lambda r:cf_response(proposal(idea()),{"prompt_tokens":100,"completion_tokens":200},finish="length")))
        self.assertEqual(self.ledger.get_state().providers["cloudflare_qwen"].neurons_today,estimate_neurons(100,200))

    def test_edit_lock_and_budget(self):
        _,e,key=compact_scene(self.raw)
        old=apply_proposal(ModelProposal.model_validate(proposal(idea(),idea("r2"))),self.req,e,key)
        a,b=old.items
        req=self.req.model_copy(update={"previous_plan":old,"locked_item_ids":[a.item_id],"budget_inr":850,"instruction":"Lower second budget"})
        reply={"message":"Updated","patches":[{"operation":"update","item_id":b.item_id,"idea":idea("r2",300)}]}
        out=asyncio.run(self.call(lambda r:cf_response(reply),req))
        self.assertEqual(out.plan.items[0],a);self.assertEqual(out.plan.items[1].item_id,b.item_id)
        self.assertEqual(out.plan.allocated_budget_inr,800)
