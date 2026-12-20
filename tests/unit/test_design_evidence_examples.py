"""Use fixture-based localized outputs and validate replacement/upcycling contracts."""
import unittest
from tests.unit.test_design_intent import artifact, req, proposal
from app.reasoning.design_intent import compact_scene, apply_proposal
from app.schemas.design_intent import DesignRequest, ModelProposal

class DesignExamples(unittest.TestCase):
    def test_tamil_upcycle_reuse(self):
        _,e,key=compact_scene(artifact())
        r=DesignRequest(instruction="நாற்காலியை மீண்டும் பயன்படுத்தவும்",style="minimalist",language="ta",budget_inr=500)
        p=ModelProposal.model_validate(proposal({"action":"upcycle","title":"நாற்காலி புதுப்பித்தல்","rationale":"மீண்டும் பயன்படுத்தலாம்","target_object_id":"chair","requirements":[{"category":"fabric","search_query":"chair seat fabric","maximum_budget_inr":300,"placement_surface":"craft_supply"}]}))
        result=apply_proposal(p,r,e,key)
        self.assertEqual(result.allocated_budget_inr,300)
        self.assertEqual(result.language,"ta")
        self.assertEqual(result.items[0].requirements[0].placement_surface,"craft_supply")

    def test_unknown_mobility_flag_and_reposition_reject(self):
        _,e,key=compact_scene(artifact())
        e["objects"][0]["movable"]=None
        p=ModelProposal.model_validate(proposal({"action":"replace","title":"New chair","rationale":"Verify mobility first","target_object_id":"chair","requirements":[{"category":"chair","search_query":"compact chair","maximum_budget_inr":600,"placement_surface":"existing_location"}]}))
        result=apply_proposal(p,req(),e,key)
        self.assertTrue(result.items[0].requires_mobility_confirmation)
        p=ModelProposal.model_validate(proposal({"action":"reposition","title":"Move chair","rationale":"Maybe move","target_object_id":"chair","region_id":"r1"}))
        with self.assertRaises(ValueError):apply_proposal(p,req(),e,key)

if __name__=="__main__":unittest.main()
