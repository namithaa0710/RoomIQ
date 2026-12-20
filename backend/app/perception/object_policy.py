"""Conservative object editability policy; not proof of physical movability."""
import re

# Exact category matching avoids treating e.g. wall art as a wall.
FIXED = frozenset({
    "wall", "floor", "ceiling", "door", "window", "outlet", "socket", "switch",
    "radiator", "pillar", "column", "air vent", "vent", "recessed light",
    "ceiling light", "ceiling fan", "window sill", "window blind", "roman shade",
    "wall shelf", "built in cabinet", "built in wardrobe", "wall cabinet", "television",
})
MOVABLE = frozenset({
    "sofa", "table", "chair", "bed", "desk", "coffee table", "side table",
    "dining table", "end table", "nightstand", "bedside table", "office chair",
    "armchair", "stool", "ottoman", "bench", "tv stand", "floor lamp", "table lamp",
    "desk lamp", "plant", "potted plant", "rug", "pillow", "throw pillow",
    "cushion", "blanket", "book", "binder", "vase", "coaster", "keyboard",
    "mouse", "desk mat", "printer", "telephone", "candle", "picture frame",
    "painting", "mirror", "curtain", "headboard", "bookshelf", "computer monitor",
    "monitor",
})
ALIASES = {
    "houseplant": "plant", "house plant": "plant", "houseplants": "plant",
    "potted plants": "potted plant", "throw pillows": "throw pillow",
    "pillows": "pillow", "cushions": "cushion", "couch": "sofa",
    "couches": "sofa", "sofas": "sofa", "office chairs": "office chair",
    "tv": "television", "tv stands": "tv stand", "carpet": "rug",
    "area rug": "rug", "rugs": "rug", "books": "book", "binders": "binder",
    "vases": "vase", "chairs": "chair", "tables": "table", "beds": "bed",
    "desks": "desk", "outlets": "outlet", "air vents": "air vent",
    "recessed lights": "recessed light", "window blinds": "window blind",
    "wall shelves": "wall shelf", "window sills": "window sill",
    "cabinets": "cabinet", "nightstands": "nightstand",
    "picture frames": "picture frame", "curtains": "curtain",
    "floor lamps": "floor lamp", "table lamps": "table lamp",
}
# Groups of synonymous descriptions, NOT broad groups of nested components.
# E.g. vase is not plant, headboard is not bed, cabinet is not nightstand.
FAMILIES = {
    "potted plant": "plant", "coffee table": "table", "side table": "table",
    "dining table": "table", "end table": "table", "nightstand": "table",
    "bedside table": "table", "office chair": "chair", "armchair": "chair",
    "floor lamp": "lamp", "table lamp": "lamp", "desk lamp": "lamp",
    "throw pillow": "pillow", "cushion": "pillow",
    "storage cabinet": "cabinet", "wall cabinet": "cabinet",
}

def normalize_label(label):
    key = " ".join(re.sub(r"[_-]", " ", label.casefold()).split())
    return ALIASES.get(key, key)

def family(label):
    label = normalize_label(label)
    return FAMILIES.get(label, label)

def mobility(label, previous=None):
    """Respect existing fixed labels and do not infer attachments from a photo."""
    label = normalize_label(label)
    if previous is False or label in FIXED:
        return False
    if label in MOVABLE:
        return True
    # cabinets, lamps without type, mirrors, curtains, monitors, art, etc.
    return None

def editor_status(obj):
    state = mobility(obj.category, obj.movable)
    return "protected" if state is False else "removable" if state is True else "confirm"
