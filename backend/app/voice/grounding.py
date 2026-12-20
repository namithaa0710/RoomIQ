"""Resolve spoken edit intent against measured image-space detections, never list order."""
import re
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from app.perception.editor import editor_index
from app.perception.object_policy import normalize_label, family
from app.shopping.replacement import CATEGORIES, matches
from app.schemas.design_intent import ProductRequirement
from app.editor.removal import RemovalSelection, build_mask

# Vocabulary, not room-specific IDs. Generic lamp is resolved after location is known.
EXTRA = {"plant": ("plant", "potted plant", "houseplant", "house plant"),
         "vase": ("vase", "pot", "planter", "flower pot", "flower vase"),
         "lamp": ("lamp", "light lamp", "light", "standing light"),
         "cabinet": ("cabinet", "wardrobe", "cupboard"),
         "pillow": ("pillow", "cushion", "throw pillow"),
         "blanket": ("blanket", "throw", "quilt", "duvet"),
         "wall art": ("wall art", "painting", "picture", "picture frame")}
WORDS = {a: k for k, vals in {**CATEGORIES, **EXTRA}.items() for a in (k, *vals)}
WORDS.update({"couch":"sofa", "plants":"plant", "vases":"vase", "pots":"vase",
              "pillows":"pillow", "chairs":"chair", "lamps":"lamp", "books":"book"})
# Common direct multilingual terms. Anything outside the strict local grammar needs semantic analysis.
VOCAB = {
    "idathu":"left", "idathupakkam":"left", "valathu":"right", "valathupakkam":"right",
    "மூலையில்":"corner", "இடது":"left", "வலது":"right", "செடி":"plant",
    "தொட்டி":"pot", "விளக்கு":"lamp", "பூச்சாடி":"vase", "அகற்று":"remove",
    "बाएं":"left", "बायीं":"left", "दाएं":"right", "कोने":"corner", "गमला":"pot",
    "पौधा":"plant", "दीपक":"lamp", "हटाओ":"remove", "left side":"left",
    "right side":"right", "left hand side":"left", "right hand side":"right",
    "baaye":"left", "daaye":"right", "gamla":"pot",
}
GEO = {"leftmost":"leftmost","rightmost":"rightmost","left":"left","right":"right",
       "middle":"center","centre":"center","center":"center"}
ATTR = {"beautiful","modern","minimalist","traditional","vintage","wooden","wood","metal",
        "brass","ceramic","glass","white","black","blue","green","red","brown","gold",
        "golden","silver","beige","grey","gray","pink","warm","led","small","large","tall",
        "decorative","simple","elegant","adjustable","rechargeable","dimmable","yellow","orange","fabric",
        "industrial","bamboo","rattan","marble","cotton","round","square"}

class Intent(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
    action:Literal["remove","replace","clarify"]
    target:str=Field(default="",max_length=80)
    horizontal:Literal["any","left","right","center","leftmost","rightmost"]="any"
    vertical:Literal["any","top","bottom"]="any"
    corner:bool=False
    relation:Literal["none","near","left_of","right_of","above","below","on","front_of","behind"]="none"
    reference:str=Field(default="",max_length=80)
    scope:Literal["auto","whole","only"]="auto"
    replacement:str=Field(default="",max_length=80)
    attributes:list[str]=Field(default_factory=list,max_length=8)
    budget:int=Field(default=5000,gt=0,le=10_000_000,strict=True)
    question:str=Field(default="",max_length=300)

def norm(x):
    return " ".join(re.sub(r"[_-]", " ", x.casefold()).split())

def canonical(x):
    return WORDS.get(norm(x),normalize_label(x))

def category_match(query, label):
    q=canonical(query); l=canonical(label)
    if q==l:return True
    if q=="table" and l=="desk":return True
    return q in {"table","chair","lamp","plant","pillow"} and family(normalize_label(label))==q

def vocab_for(entries):
    return {**WORDS, **{norm(e["category"]):canonical(e["category"]) for e in entries}}

def phrase_matches(text, vocab):
    hits=[]
    for label,cat in sorted(vocab.items(),key=lambda p:-len(p[0])):
        for m in re.finditer(r"(?<!\w)"+re.escape(label)+r"(?!\w)",text):
            if not any(m.start()<b and m.end()>a for a,b,_ in hits):
                hits.append((m.start(),m.end(),cat))
    return sorted(hits)

def local_parse(text, entries):
    """Strict grammar: return None rather than dropping unknown qualifiers."""
    t=norm(text)
    for a,b in sorted(VOCAB.items(),key=lambda p:-len(p[0])):
        t=re.sub(r"(?<!\w)"+re.escape(a)+r"(?!\w)",b,t)
    if re.search(r"[^\x00-\x7f₹]",t):return None
    if re.search(r"\b(?:not|don't|dont|except|without|then|both|all|and|or|second|third|first)\b",t):return None
    budget=5000
    bm=re.search(r"(?:under|below|within|up to|budget(?: of)?|₹|rs\.?|inr)\s*(\d[\d,]*)(?:\s*(?:rs\.?|rupees|inr|₹))?\s*[.!?]?$",t)
    if not bm:bm=re.search(r"(\d[\d,]*)\s*(?:rs\.?|rupees|inr|₹)\s*[.!?]?$",t)
    if bm:
        budget=int(bm[1].replace(",",""));t=t[:bm.start()].strip()
        if not 1<=budget<=10_000_000:return None
    t=re.sub(r"^(?:(?:can|could|would) (?:you|u)\s+|please\s+|i want to\s+)+","",t).strip(" .!?")
    m=re.fullmatch(r"(replace|change|swap|remove|delete|erase)\s+(.+)",t)
    if not m:return None
    action="remove" if m[1] in {"remove","delete","erase"} else "replace"
    source=m[2]; replacement=""; attrs=[]
    if action=="replace":
        parts=re.split(r"\s+with\s+|(?<!next)\s+to\s+|\s+for\s+",source,maxsplit=1)
        if len(parts)!=2:return None
        source,dest=parts
        h=phrase_matches(dest,WORDS)
        if len(h)!=1:return None
        a,b,replacement=h[0]
        rest=dest[:a]+" "+dest[b:]
        attrs=[w for w in rest.split() if w not in {"a","an","the"}]
        if any(w not in ATTR for w in attrs):return None
    # Explicit relative reference is split before target category extraction.
    relation="none"; reference=""
    rm=re.search(r"\b(left of|right of|next to|beside|near|above|below|on top of|on|in front of|behind)\s+(.+)$",source)
    if rm and not re.fullmatch(r"(?:the )?(?:left|right|center|middle)(?: corner| side)?",rm[2]):
        refs=phrase_matches(rm[2],vocab_for(entries))
        if len(refs)!=1:return None
        a,b,reference=refs[0]
        if re.sub(r"\b(?:the|a|an)\b","",rm[2][:a]+" "+rm[2][b:]).strip():return None
        relation={"left of":"left_of","right of":"right_of","next to":"near","beside":"near","near":"near",
                  "above":"above","below":"below","on top of":"on","on":"on","in front of":"front_of","behind":"behind"}[rm[1]]
        source=source[:rm.start()].strip()
    h=phrase_matches(source,vocab_for(entries))
    if len(h)!=1:return None
    a,b,target=h[0]
    rest=(source[:a]+" "+source[b:]).strip()
    horizontal="any";vertical="any";corner=False;scope="auto"
    for word in rest.split():
        if word in GEO:
            if horizontal!="any" and horizontal!=GEO[word]:return None
            horizontal=GEO[word]
        elif word in {"top","upper","bottom","lower"}:
            v="top" if word in {"top","upper"} else "bottom"
            if vertical!="any" and vertical!=v:return None
            vertical=v
        elif word=="corner":corner=True
        elif word in {"whole","entire"}:scope="whole"
        elif word=="only":scope="only"
        elif word not in {"the","a","an","in","at","on","of","side","from","room","this","that","one"}:return None
    return Intent(action=action,target=target,horizontal=horizontal,vertical=vertical,corner=corner,
                  relation=relation,reference=reference,scope=scope,replacement=replacement,attributes=attrs,budget=budget)

def rect(e,w,h):
    b=e["bbox"];return (b["x_min"]/w,b["y_min"]/h,b["x_max"]/w,b["y_max"]/h)
def center(b):return ((b[0]+b[2])/2,(b[1]+b[3])/2)
def distance(a,b):
    return ((max(0,a[0]-b[2],b[0]-a[2]))**2+(max(0,a[1]-b[3],b[1]-a[3]))**2)**.5

def linked_plant(anchor, entries, scene):
    """Only attach a pot to a plant when their bases align; no transitive chaining."""
    is_plant=category_match("plant",anchor["category"]);is_pot=category_match("vase",anchor["category"])
    if not (is_plant or is_pot):return []
    choices=[]
    for e in entries:
        if e["id"]==anchor["id"] or e["status"]=="protected":continue
        if not category_match("vase" if is_plant else "plant",e["category"]):continue
        plant,pot=(anchor,e) if is_plant else (e,anchor)
        a,b=rect(plant,scene.image_width,scene.image_height),rect(pot,scene.image_width,scene.image_height)
        overlap=max(0,min(a[2],b[2])-max(a[0],b[0]))/max(1e-6,b[2]-b[0])
        # Pot should align with lower half of plant, ending close to plant base.
        vertical=abs(a[3]-b[3])
        if overlap>=.65 and b[1]>=a[1]+.40*(a[3]-a[1]) and b[1]<=a[3]+.035 and vertical<=.09:
            choices.append((vertical+(1-overlap)*.10,e["id"]))
    choices.sort()
    if len(choices)>1 and choices[1][0]-choices[0][0]<.025:
        return None  # indistinguishable linked component; do not guess
    return [choices[0][1]] if choices else []

def candidates(scene,intent):
    entries=editor_index(scene)["objects"]; w,h=scene.image_width,scene.image_height
    if intent.action=="clarify":return [],intent.question or "Please specify one object and the requested action."
    if not intent.target:return [],"Name the object to edit."
    target=[e for e in entries if category_match(intent.target,e["category"]) and e["status"]!="protected" and e["confidence"]>=.45]
    if not target:return [],"No editable detection matches the spoken object."
    def box(e):return rect(e,w,h)
    depth={o.id:o.depth_relative for o in scene.objects}
    if intent.horizontal in {"left","right","center"}:
        target=[e for e in target if {"left":center(box(e))[0]<.48,"right":center(box(e))[0]>.52,"center":.33<=center(box(e))[0]<=.67}[intent.horizontal]]
    if intent.vertical!="any":
        target=[e for e in target if (center(box(e))[1]<.48 if intent.vertical=="top" else center(box(e))[1]>.52)]
    if intent.corner:
        # Image-space corners, not physical 3D room corners.
        target=[e for e in target if min(box(e)[0],1-box(e)[2])<=.20]
    if intent.relation!="none":
        refs=[e for e in entries if category_match(intent.reference,e["category"])]
        if len(refs)!=1:return [],"The reference object is missing or ambiguous. Specify it more clearly."
        ref=refs[0];rb=box(ref);rx,ry=center(rb)
        def relation_ok(e):
            if e["id"]==ref["id"]:return False
            b=box(e);x,y=center(b);r=intent.relation
            if r=="near":return distance(b,rb)<=.11
            if r=="left_of":return x<rx-.03
            if r=="right_of":return x>rx+.03
            if r=="above":return y<ry-.03
            if r=="below":return y>ry+.03
            if r=="on":return abs(b[3]-rb[1])<=.09 and b[0]<rb[2] and b[2]>rb[0]
            a,d=depth.get(e["id"]),depth.get(ref["id"])
            return a is not None and d is not None and (a>d+.08 if r=="front_of" else a<d-.08)
        target=[e for e in target if relation_ok(e)]
    if intent.horizontal in {"leftmost","rightmost"} and target:
        target.sort(key=lambda e:center(box(e))[0],reverse=intent.horizontal=="rightmost")
        best=center(box(target[0]))[0]
        target=[e for e in target if abs(center(box(e))[0]-best)<.045]
    if intent.corner and intent.horizontal in {"left","right"} and target:
        # Prefer the actual outside edge; ambiguity remains if two are similarly close.
        key=lambda e: box(e)[0] if intent.horizontal=="left" else 1-box(e)[2]
        best=min(key(e) for e in target)
        target=[e for e in target if key(e)-best<=.06]
    out=[]
    for e in sorted(target,key=lambda e:(center(box(e))[0],center(box(e))[1],e["id"])):
        links=linked_plant(e,entries,scene)
        group_required=intent.scope=="whole" or (intent.scope=="auto" and (category_match("plant",e["category"]) or category_match("vase",e["category"])))
        if links is None and group_required:continue
        ids=[e["id"]]+(links or [] if group_required else [])
        # Explicit pot-only replacement is unsafe if a plant would remain floating.
        if intent.scope=="only" and category_match("vase",e["category"]) and links:continue
        b=box(e);x,y=center(b)
        loc=("left" if x<.35 else "right" if x>.65 else "center")+", "+("upper" if y<.33 else "lower" if y>.66 else "middle")
        out.append({"id":e["id"],"category":e["category"],"selected_ids":ids,"location":loc,
                    "linked_ids":ids[1:],"confidence":e["confidence"],"bbox":e["bbox"]})
    if not out:return [],"No safe target matches all location and component constraints. Rephrase or choose a narrower instruction."
    return out, ("Confirm the highlighted object and linked components." if len(out)==1 else "More than one object matches. Choose the exact highlighted instance.")

def validated_selection(scene,intent,anchor):
    opts,_=candidates(scene,intent)
    option=next((o for o in opts if o["id"]==anchor),None)
    if option is None:raise ValueError("Selected ID does not match the current instruction and room.")
    selection=RemovalSelection(image_sha256=scene.image_sha256,selected_ids=option["selected_ids"],
                               confirmed_ids=option["selected_ids"],expand_px=5)
    mask,meta=build_mask(scene,selection)
    if meta["preserved_overlap_pixels"]>.30*meta["selected_pixels"]:
        raise ValueError("Too much of the selected object overlaps unselected objects; cannot safely isolate it.")
    return option,selection,mask,meta

def requirement(scene,intent,option):
    if intent.action!="replace":raise ValueError("Removal does not need an Amazon product.")
    cat=canonical(intent.replacement)
    if cat=="lamp":
        # A bottom-edge tall plant/pot is floor-standing; otherwise choose a table lamp.
        b=rect(option,scene.image_width,scene.image_height)
        cat="floor lamp" if b[3]>.76 and (b[3]-b[1])>.09 else "table lamp"
    if cat not in CATEGORIES:raise ValueError("Specify a supported replacement category such as floor lamp or table lamp.")
    attrs=[norm(a) for a in intent.attributes]
    if any(not re.fullmatch(r"[a-z0-9 -]{1,30}",a) for a in attrs):raise ValueError("Replacement attributes must be short English search terms.")
    query=" ".join([*attrs,cat])
    return ProductRequirement(category=cat,search_query=query,style=" ".join(attrs)[:60],
        maximum_budget_inr=intent.budget,placement_surface="existing_location")

def eligible_product(req,p):
    if not p.get("image_url") or not matches(req.category,p["title"]):return False
    # Treat explicit attributes as constraints rather than quietly discarding them.
    words=set(re.findall(r"[a-z0-9]+",p["title"].casefold()))
    return all(x in words for x in req.style.split() if x not in {"beautiful","elegant","simple","modern","decorative"})
