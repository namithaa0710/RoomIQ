"""Phase 8R: one existing-object replacement, no generative product alteration.

A deliberately conservative 2D MVP. The original detected mask is the edit
boundary; small exposed gaps are estimated only from nearby visible surfaces.
"""
import io
import json
import re
import math
import numpy as np
from PIL import Image
from app.schemas.scene import RoomScene
from app.schemas.design_intent import ProductRequirement, StrictModel
from app.perception.image_utils import validate_and_preprocess_image
from app.perception.depth import check_alignment
from app.perception.spatial import entity_mask
from app.shopping.preview import cutout, png
from pydantic import Field

# Category aliases are semantic rules, not a list of sample room IDs or products.
CATEGORIES = {
    "blanket": ("blanket", "throw blanket", "knitted throw", "quilt"),
    "pillow": ("pillow", "throw pillow", "cushion"),
    "curtain": ("curtain", "curtains", "drape"),
    "cabinet": ("cabinet", "cupboard", "wardrobe"),
    "sofa": ("sofa", "couch", "settee"),
    "chair": ("chair", "armchair"),
    "office chair": ("office chair", "desk chair", "computer chair", "task chair"),
    "bed": ("bed frame", "bed"),
    "desk": ("desk", "computer table", "study table", "writing table"),
    "table": ("table",),
    "coffee table": ("coffee table", "centre table", "center table"),
    "side table": ("side table", "end table"),
    "nightstand": ("nightstand", "bedside table"),
    "bookshelf": ("bookshelf", "bookcase", "book rack"),
    "rug": ("rug", "carpet"),
    "vase": ("vase",),
    "wall art": ("wall art", "painting", "framed print", "picture frame"),
    "floor lamp": ("floor lamp", "standing lamp"),
    "table lamp": ("table lamp", "desk lamp", "bedside lamp"),
}
ALIASES = {alias: cat for cat, aliases in CATEGORIES.items() for alias in (cat, *aliases)}
ALIASES.update({"picture frame": "wall art", "painting": "wall art", "carpet": "rug"})
# Avoid results whose title identifies a related accessory rather than furniture.
ACCESSORIES = r"\b(?:covers?|slipcovers?|replacement parts?|repair kits?|protector|bedsheets?|mattress|pillowcases?|spare parts?|decals?|stickers?|dollhouse|miniature|toy)\b"
WALL = {"wall art"}

class ReplacementRequest(StrictModel):
    target_object_id: str = Field(min_length=1, max_length=160)
    budget_inr: int = Field(gt=0, le=10_000_000, strict=True)
    style: str = Field(default="", max_length=60)
    confirm_movable: bool = False

def category_for(label):
    return ALIASES.get(" ".join(label.casefold().split()))

def scene_from(raw):
    data = json.loads(raw)
    scene = RoomScene.model_validate(data.get("scene", data))
    if len(scene.objects)>256 or len(scene.surfaces)>128 or max(scene.image_width,scene.image_height)>1280:
        raise ValueError("Scene exceeds replacement limits.")
    if len({o.id for o in scene.objects})!=len(scene.objects):
        raise ValueError("Duplicate object IDs.")
    return scene

def bounds(mask):
    yy,xx=np.nonzero(mask)
    if not len(xx): raise ValueError("No visible polygon mask.")
    return int(xx.min()),int(yy.min()),int(xx.max())+1,int(yy.max())+1

def eligible(scene,obj):
    if obj.movable is False: return "Fixed object."
    if not category_for(obj.category): return "Unsupported or ambiguous replacement category."
    if obj.confidence<.5: return "Low detection confidence."
    try:
        mask=entity_mask(obj,scene.image_width,scene.image_height)
        x0,y0,x1,y1=bounds(mask)
        if min(x1-x0,y1-y0)<(32 if max(scene.image_width,scene.image_height)>=300 else 8):
            return "Object is too small for a clear preview."
        other,_=protected_masks(scene,obj)
        if (mask & other).sum()>.15*mask.sum(): return "Substantial overlapping detections; cannot isolate object safely."
    except ValueError as exc: return str(exc)
    return None

def targets(scene):
    return [{"object_id":o.id,"category":o.category,"search_category":category_for(o.category),
             "confidence":o.confidence,"bbox_px":o.bbox.model_dump(),"requires_mobility_confirmation":o.movable is None,
             "eligible":(reason:=eligible(scene,o)) is None,"reason":reason} for o in scene.objects]

def requirement(scene,req):
    obj=next((o for o in scene.objects if o.id==req.target_object_id),None)
    if obj is None: raise ValueError("Unknown object ID.")
    reason=eligible(scene,obj)
    if reason: raise ValueError(reason)
    if not req.confirm_movable: raise ValueError("Confirm that the selected object can be replaced.")
    cat=category_for(obj.category)
    # Validate style as simple query words, not an arbitrary URL or instructions.
    if req.style and not re.fullmatch(r"[\w -]{1,60}",req.style): raise ValueError("Invalid style text.")
    query=" ".join(x for x in (req.style.strip(),cat) if x)
    return obj, ProductRequirement(category=cat,search_query=query,style=req.style,
        maximum_budget_inr=req.budget_inr,placement_surface="existing_location")

def matches(category,title):
    title=title.casefold()
    if re.search(ACCESSORIES,title): return False
    # Exclude bedding that merely mentions a bed, etc. Conservative title filter.
    if category in {"table","desk","chair","sofa","office chair","coffee table","side table","nightstand","bookshelf"} and re.search(r"\b(?:lamp|mat|coaster|cushion|tablecloth|organizer|clock|wall art)\b",title): return False
    if category=="bed" and re.search(r"\b(?:blanket|bedding|duvet|pillow|comforter|headboard)\b",title): return False
    return any(re.search(r"(?<!\w)"+re.escape(a)+r"(?!\w)",title) for a in CATEGORIES[category])

def protected_masks(scene,obj):
    w,h=scene.image_width,scene.image_height
    other=np.zeros((h,w),bool)
    for e in scene.objects:
        if e.id==obj.id: continue
        m=entity_mask(e,w,h)
        if not m.any():
            b=e.bbox
            m=m.copy()
            m[max(0,int(b.y_min)):min(h,math.ceil(b.y_max)),max(0,int(b.x_min)):min(w,math.ceil(b.x_max))]=True
        other |= m
    background=np.zeros((h,w),bool)
    for s in scene.surfaces:
        m=entity_mask(s,w,h)
        if s.type in ("window","door","ceiling"): other|=m
        elif s.type in ("wall","floor"): background|=m
    return other,background

def fill_small_gaps(rgb,gaps,known,max_steps=8):
    """Estimate only narrow holes from neighbouring known wall/floor pixels.
    Never sample the old object, unsegmented pixels or protected objects.
    """
    out=rgb.astype(np.float32).copy()
    valid=known.copy()
    todo=gaps.copy()
    for _ in range(max_steps):
        if not todo.any(): break
        counts=np.zeros(valid.shape,np.float32)
        sums=np.zeros_like(out)
        for ys,yd,xs,xd in ((slice(None,-1),slice(1,None),slice(None),slice(None)),
                            (slice(1,None),slice(None,-1),slice(None),slice(None)),
                            (slice(None),slice(None),slice(None,-1),slice(1,None)),
                            (slice(None),slice(None),slice(1,None),slice(None,-1))):
            v=valid[ys,xs]
            counts[yd,xd]+=v
            sums[yd,xd]+=out[ys,xs]*v[...,None]
        ready=todo & (counts>0)
        if not ready.any(): break
        out[ready]=sums[ready]/counts[ready,None]
        todo[ready]=False
        valid[ready]=True
    if todo.any(): raise ValueError("Exposed background is not reconstructable from nearby known surfaces.")
    return np.rint(out).clip(0,255).astype(np.uint8)

def canonical_room(scene,photo):
    canonical=validate_and_preprocess_image(photo)
    check_alignment(canonical,scene)
    return Image.open(io.BytesIO(canonical.jpeg_bytes)).convert("RGB")

def render_candidate(scene,base,obj,product,raw):
    """Return preview, metadata and ranking score; raise on unsafe composites."""
    cat=category_for(obj.category)
    if not cat or not matches(cat,product.title): raise ValueError("Product category does not match selected object.")
    w,h=base.size
    target=entity_mask(obj,w,h)
    other,background=protected_masks(scene,obj)
    visible=target & ~other
    if visible.sum()<.85*target.sum(): raise ValueError("Object has substantial overlapping detections; cannot isolate it safely.")
    x0,y0,x1,y1=bounds(target)
    # Preserve the original mask boundary and aspect ratio. Never stretch product.
    im=cutout(raw)
    ratio=min((x1-x0)/im.width,(y1-y0)/im.height)
    if ratio>2: raise ValueError("Product image resolution too low for replacement.")
    im=im.resize((max(1,round(im.width*ratio)),max(1,round(im.height*ratio))),Image.Resampling.LANCZOS)
    x=x0+(x1-x0-im.width)//2
    y=y0+(y1-y0-im.height)//2 if cat in WALL else y1-im.height
    layer=Image.new("RGBA",(w,h))
    layer.paste(im,(x,y))
    rgba=np.array(layer)
    alpha=rgba[:,:,3]
    occupied=alpha>=20
    if not occupied.any(): raise ValueError("Empty product cutout.")
    if (occupied & ~target).sum()>.10*occupied.sum():
        raise ValueError("Product silhouette differs too much from the original.")
    if (occupied & other & ~target).any():
        raise ValueError("Product would cover another object.")
    # Preserve other detections and all pixels outside the selected target.
    rgba[:,:,3][~visible]=0
    # Nonopaque product pixels still expose old content: reconstruct them too.
    gaps=visible & (rgba[:,:,3]<255)
    gap_count=int(gaps.sum())
    if gap_count>min(.20*visible.sum(),4096):
        raise ValueError("Too much of the old object would remain visible.")
    original=np.array(base)
    rgb=original
    if gap_count:
        # Crop to a bounded neighbourhood for predictable CPU cost.
        a,b,c,d=max(0,x0-9),max(0,y0-9),min(w,x1+9),min(h,y1+9)
        rgb=original.copy()
        known=background & ~target & ~other
        filled=fill_small_gaps(original[b:d,a:c],gaps[b:d,a:c],known[b:d,a:c])
        rgb[gaps]=filled[gaps[b:d,a:c]]
    after=Image.alpha_composite(Image.fromarray(rgb).convert("RGBA"),Image.fromarray(rgba)).convert("RGB")
    coverage=1-gap_count/max(1,int(visible.sum()))
    meta={"object_id":obj.id,"category":cat,"asin":product.asin,"title":product.title,
          "price_inr":product.price_inr,"url":product.url,"bbox_px":[x,y,x+im.width,y+im.height],
          "background_estimated_pixels":gap_count,"protected_overlap_pixels":int((target & other).sum()),
          "coverage":round(coverage,4),"physical_fit":"unverified"}
    return after,meta,coverage

def response(base,after=None,placed=None,skipped=None):
    return {"before_png":png(base),"after_png":png(after if after is not None else base),
            "placed":placed,"skipped":skipped or [],
            "preview_status":"rendered" if placed else "no_safe_replacement",
            "notes":["Approximate 2D replacement only. Product appearance is not generated. Small background gaps may be estimated.",
                     "Physical fit, perspective, color match and hidden geometry are not verified. Prices are catalog snapshots."]}
