import asyncio,json,tempfile,unittest
from pathlib import Path
import httpx
from app.config import Settings
from app.core.cache import LocalArtifactCache
from app.core.quota import QuotaLedger
from app.diy.models import DIYIdea,CompletedDIY,DIYRequest,DIYProposal
from app.diy.history import SQLiteHistory,DynamoHistory,history_for,HistoryError
from app.diy.service import DIYService,validate
from app.reasoning.design_intent import compact_scene,DesignUnavailable,DesignProviderError
from tests.unit.test_design_intent import artifact

def idea(**kw):
    return DIYIdea.model_validate(dict({"title":"Paper wall art","outcome":"wall_art","technique":"insert","base_material":"paper","materials":["paper","frame"],"steps":["Fold paper","Insert into frame"],"cost_inr":100,"minutes":20,"difficulty":"easy","region_id":"r1","placement_surface":"wall"},**kw))

class FakeDynamo:
    def __init__(self):self.items={}
    def query(self,**kw):
        assert kw["ConsistentRead"]
        pk=kw["ExpressionAttributeValues"][":owner"]["S"]
        return {"Items":[v for (p,k),v in self.items.items() if p==pk]}
    def put_item(self,**kw):
        v=kw["Item"];k=(v["pk"]["S"],v["sk"]["S"])
        assert kw["ConditionExpression"]
        self.items[k]=v

class DIYTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();p=Path(self.tmp.name)
        self.s=Settings(_env_file=None,roomiq_unlimited_usage=False,roomiq_diy_sqlite_path=p/"diy.sqlite",groq_api_key="fake",roomiq_groq_free_tier_verified=True,roomiq_groq_zdr_verified=True,roomiq_diy_live_attempt_limit=3)
        self.history=history_for(self.s);self.cache=LocalArtifactCache(p/"cache");self.ledger=QuotaLedger(p/"ledger.json")
        self.req=DIYRequest(budget_inr=500,groq_consent=True,allow_live=True)
        self.raw=artifact();_,self.e,self.key=compact_scene(self.raw);self.calls=0
    def tearDown(self):self.tmp.cleanup()
    def record(self,i=None):return CompletedDIY(scene_key=self.key,idea=i or idea())
    def test_sqlite_persistence_isolation_idempotence(self):
        self.assertTrue(self.history.complete("a",self.record()))
        self.assertFalse(self.history.complete("a",self.record()))
        self.assertEqual(SQLiteHistory(self.s.roomiq_diy_sqlite_path).list("a"),[self.record()])
        self.assertEqual(self.history.list("b"),[])
    def test_dynamo_mock_persistence_isolation(self):
        f=FakeDynamo();db=DynamoHistory(f,"fake-table")
        self.assertTrue(db.complete("a",self.record()))
        self.assertFalse(db.complete("a",self.record()))
        self.assertEqual(db.list("a"),[self.record()]);self.assertEqual(db.list("b"),[])
    def test_aws_disabled(self):
        self.s.roomiq_diy_store="dynamodb"
        with self.assertRaises(HistoryError):history_for(self.s)
    def test_duplicate_cross_language(self):
        p=DIYProposal(ideas=[idea(title="மர சுவர் கலை",base_material="paper",technique="arrange")])
        self.assertEqual(validate(p,self.req,self.e,[idea()]),[])
    def test_invalid_safety_fit_budget(self):
        for i in [idea(cost_inr=501),idea(region_id="fake"),idea(steps=["Drill wall","Mount frame"]),idea(region_id=None,target_object_id="tv",placement_surface="existing_location")]:
            with self.assertRaises(ValueError):validate(DIYProposal(ideas=[i]),self.req,self.e,[])
    async def generate(self,req=None,owner="a",output=None):
        def handler(r):
            self.calls+=1
            body=json.loads(r.content)
            self.assertNotIn("polygon_px",body["messages"][0]["content"])
            return httpx.Response(200,json={"choices":[{"finish_reason":"stop","message":{"content":json.dumps({"ideas":[i.model_dump() for i in (output if output is not None else [idea()])]})}}],"usage":{"total_tokens":333}})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            return await DIYService(self.s,self.cache,self.ledger,self.history,http).generate(self.raw,req or self.req,owner)
    def test_cache_history_and_fresh_idea(self):
        a=asyncio.run(self.generate());b=asyncio.run(self.generate(self.req.model_copy(update={"allow_live":False})))
        self.assertEqual(a.ideas,b.ideas);self.assertEqual(b.requests,0);self.assertEqual(self.calls,1)
        self.history.complete("a",self.record())
        with self.assertRaises(DesignUnavailable):asyncio.run(self.generate(self.req.model_copy(update={"allow_live":False})))
        new=idea(title="Fold fabric runner",outcome="table_runner",technique="fold",base_material="fabric",region_id=None,placement_surface="unassigned")
        c=asyncio.run(self.generate(output=[idea(),new]))
        self.assertEqual(c.ideas,[new]);self.assertEqual(self.calls,2)
        self.assertEqual(self.ledger.get_state().providers["groq_qwen"].tokens_today,666)
    def test_consent_and_unlimited_usage(self):
        with self.assertRaises(DesignUnavailable):asyncio.run(self.generate(self.req.model_copy(update={"groq_consent":False})))
        self.s.roomiq_diy_live_attempt_limit=0
        with self.assertRaises(DesignUnavailable):asyncio.run(self.generate())
        self.assertEqual(self.calls,0)
        self.s.roomiq_unlimited_usage=True
        self.ledger.record_usage("groq_qwen",requests=1000,tokens=2_000_000)
        result=asyncio.run(self.generate())
        self.assertEqual(result.requests,1)
        self.assertEqual(self.calls,1)
    def test_invalid_output_charged_no_retry(self):
        with self.assertRaises(DesignProviderError) as ctx:
            asyncio.run(self.generate(output=[idea(region_id="fake")]))
        self.assertIn("Invalid DIY candidate region", str(ctx.exception))
        self.assertEqual(self.calls,1)
        self.assertEqual(self.ledger.get_state().providers["groq_qwen"].requests_today,1)
    def test_preserves_valid_idea_when_second_idea_has_invalid_placement(self):
        valid=idea()
        bad=idea(title="Organizer",outcome="organizer",technique="fold",base_material="cardboard",region_id="r2",placement_surface="wall")
        res=asyncio.run(self.generate(output=[bad,valid]))
        self.assertEqual(res.ideas,[valid])
    def test_sanitized_schema_error_on_bad_enum(self):
        def handler(r):
            self.calls+=1
            return httpx.Response(200,json={"choices":[{"finish_reason":"stop","message":{"content":json.dumps({"ideas":[{"title":"Bad","outcome":"invalid_enum"}]})}}],"usage":{"total_tokens":111}})
        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
                return await DIYService(self.s,self.cache,self.ledger,self.history,http).generate(self.raw,self.req,"a")
        with self.assertRaises(DesignProviderError) as ctx:
            asyncio.run(run())
        self.assertIn("Schema validation error",str(ctx.exception))
        self.assertNotIn("fake",str(ctx.exception))
