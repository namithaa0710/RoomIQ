"""Phase 1B bounded orchestration. Semantic candidates are not occupied-space proof."""
import time
from app.perception.concept_discovery import GeminiConceptDiscovery
from app.perception.concept_planner import plan_batches
from app.perception.editor import duplicate_groups, representative
from app.perception.sam3 import RoboflowSAM3Client
from app.schemas.scene import SegmentationResponse, RoomScene, ProvenanceRecord


def merge_scenes(scenes: list[RoomScene]) -> tuple[RoomScene, list[dict]]:
    first = scenes[0]
    if any((s.image_sha256, s.image_width, s.image_height) !=
           (first.image_sha256, first.image_width, first.image_height) for s in scenes):
        raise ValueError("Cannot merge mismatched canonical images")
    surfaces = [surface for scene in scenes for surface in scene.surfaces]
    objects = [obj for scene in scenes for obj in scene.objects]
    # Normal production batches have disjoint prompt labels. Reject an unexpected
    # repeated ID unless it is an exact same detection, never silently conflate it.
    unique = {}
    for obj in objects:
        if obj.id in unique and unique[obj.id] != obj:
            raise ValueError("Conflicting detection IDs across batches")
        unique[obj.id] = obj
    groups = duplicate_groups(list(unique.values()), first.image_width, first.image_height)
    kept = [representative(group) for group in groups]
    merged = [{"kept": winner.category, "alternate": obj.category,
               "kept_id": winner.id, "alternate_id": obj.id}
              for group, winner in zip(groups, kept) for obj in group if obj.id != winner.id]
    data = first.model_dump()
    data.update(surfaces=[s.model_dump() for s in surfaces], objects=[o.model_dump() for o in kept])
    return RoomScene.model_validate(data), merged


async def dynamic_segment(image, discovery: GeminiConceptDiscovery, sam3: RoboflowSAM3Client,
                          *, consent: bool, min_confidence: float = .25) -> SegmentationResponse:
    start = time.perf_counter()
    found = await discovery.discover(image, consent=consent)
    batches, normalized, omitted = plan_batches(found.concepts if found.source == "gemini" else [])
    replies = []
    for batch in batches:
        replies.append(await sam3.segment_image(image, concepts=batch, min_confidence=min_confidence))
    scene, merged = merge_scenes([r.scene for r in replies])
    prompted = [c for batch in batches for c in batch]
    raw_detected = {s.type for r in replies for s in r.scene.surfaces}
    raw_detected.update(o.category for r in replies for o in r.scene.objects)
    scene.discovery = {
        "source": found.source, "fallback_reason": found.reason, "model": found.model,
        "room_type": found.room_type, "candidate_concepts": normalized, "batches": batches,
        "unsegmented_candidates": [c for c in normalized if c in prompted and c not in raw_detected],
        "not_prompted": omitted, "merged_aliases": merged,
        "candidate_only": True, "discovered_at": found.discovered_at.isoformat() if found.discovered_at else None,
        "placement_status": "not_evaluated",
    }
    if found.source == "gemini":
        scene.provenance.append(ProvenanceRecord(provider="google", model=found.model or "gemini",
                                                timestamp=found.discovered_at or scene.provenance[0].timestamp))
    all_cached = all(r.cache_hit for r in replies)
    return SegmentationResponse(
        scene=scene, cache_hit=all_cached and found.requests == 0, raw_cache_hit=all_cached,
        latency_ms=round((time.perf_counter() - start) * 1000, 2),
        estimated_credits=sum(r.estimated_credits for r in replies), concepts_requested=prompted,
        discovery_requests=found.requests, discovery_tokens=found.tokens,
        discovery_cache_hit=found.cache_hit, sam3_requests=sum(not r.cache_hit for r in replies),
    )
