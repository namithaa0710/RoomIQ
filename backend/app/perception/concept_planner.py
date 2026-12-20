"""Deterministic vocabulary planning. Retain existing baseline cache."""
from app.perception.sam3 import DEFAULT_SAM3_CONCEPTS, SAM3_MAX_PROMPTS_PER_REQUEST

ALIASES = {
    "walls": "wall", "flooring": "floor", "floors": "floor", "ceilings": "ceiling",
    "windows": "window", "french window": "window", "glass window": "window",
    "doors": "door", "french door": "door", "sliding door": "door",
    "couch": "sofa", "couches": "sofa", "sofas": "sofa", "chairs": "chair",
    "beds": "bed", "tables": "table", "desks": "desk", "wardrobe": "cabinet",
    "wardrobes": "cabinet", "cabinets": "cabinet", "tv": "television",
    "televisions": "television", "bookshelves": "bookshelf", "bookcase": "bookshelf",
    "curtains": "curtain", "paintings": "painting", "lamps": "lamp",
    "plants": "plant", "rugs": "rug", "outlets": "outlet", "monitors": "monitor",
    "coffee tables": "coffee table", "side tables": "side table",
    "radiators": "radiator", "nightstands": "nightstand", "mirrors": "mirror",
}
# Only known related categories may be merged across batches, not arbitrary overlaps.
FAMILY = {
    "coffee table": "table", "side table": "table", "dining table": "table",
    "nightstand": "table", "bedside table": "table",
    "office chair": "chair", "armchair": "chair",
    "floor lamp": "lamp", "table lamp": "lamp",
    "potted plant": "plant", "area rug": "rug",
    "storage cabinet": "cabinet", "wall cabinet": "cabinet",
}


def normalize_concepts(concepts: list[str]) -> list[str]:
    out = []
    for concept in concepts:
        c = " ".join(concept.lower().strip().split())
        c = ALIASES.get(c, c)
        if c and c not in out:
            out.append(c)
    return out


def plan_batches(discovered: list[str]) -> tuple[list[list[str]], list[str], list[str]]:
    # Retain original order and exact vocabulary for reuse of Phase 1 cache.
    base = list(DEFAULT_SAM3_CONCEPTS)
    candidates = normalize_concepts(discovered)
    extra = [c for c in candidates if c not in base]
    # Explicit bound: one baseline and one extension; report any omitted concepts.
    second = extra[:SAM3_MAX_PROMPTS_PER_REQUEST]
    batches = [base] + ([second] if second else [])
    return batches, candidates, extra[SAM3_MAX_PROMPTS_PER_REQUEST:]
