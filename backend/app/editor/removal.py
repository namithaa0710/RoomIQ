"""Build edit masks only from verified source detections; composite local inpainting."""
import base64,hashlib,io,json,time
import numpy as np
from PIL import Image,ImageFilter
from app.perception.editor import editor_index,raster
from app.perception.object_policy import editor_status
from app.editor.powerpaint import MODEL_ID,run_powerpaint,status,ModelUnavailable
from typing import Literal
from pydantic import BaseModel,Field,ConfigDict

VERSION="local-powerpaint-removal-v1"
class RemovalSelection(BaseModel):
    model_config=ConfigDict(extra="forbid")
    image_sha256:str=Field(pattern=r"^[a-f0-9]{64}$")
    selected_ids:list[str]=Field(min_length=1,max_length=256)
    confirmed_ids:list[str]=Field(default_factory=list,max_length=256)
    expand_px:int=Field(default=5,ge=0,le=20)
    allow_containing_overlap:bool=False
    background_prompt:str=Field(default="",max_length=450)
    seed:int=Field(default=42,ge=0,le=2147483647)
    steps:int=Field(default=28,ge=4,le=50)
    resolution:Literal[512,768]=512
    task:Literal["object-remove","text-guided"]="object-remove"

def bool_mask(entity,w,h):
    return np.asarray(raster(entity,w,h),dtype=bool)

def build_mask(scene,body):
    if body.image_sha256!=scene.image_sha256:raise ValueError("Selection belongs to another photograph.")
    idx=editor_index(scene)
    entries={o["id"]:o for o in idx["objects"]}
    selected=set(body.selected_ids);confirmed=set(body.confirmed_ids)
    if len(selected)!=len(body.selected_ids) or not selected<=entries.keys() or not confirmed<=selected:
        raise ValueError("Invalid selection IDs or duplicate selection.")
    w,h=scene.image_width,scene.image_height
    raw_by_id={o.id:o for o in scene.objects}
    raw_selected={sid for key in selected for sid in entries[key]["source_ids"]}
    masks={}
    for key in selected:
        entry=entries[key]
        if entry["status"]=="protected":raise ValueError("Protected objects cannot be erased.")
        if entry["status"]=="confirm" and key not in confirmed:raise ValueError("Confirm uncertain objects before removal.")
        m=np.zeros((h,w),bool)
        for sid in entry["source_ids"]:
            m|=bool_mask(raw_by_id[sid],w,h)
        if not m.any():raise ValueError("Selected object has no usable mask.")
        masks[key]=m
    target=np.logical_or.reduce(list(masks.values()))
    protected=np.zeros((h,w),bool);preserved=[];allowed_containing=[]
    for obj in scene.objects:
        if obj.id in raw_selected:continue
        m=bool_mask(obj,w,h)
        # Optional explicit override for a large potentially underlying object
        # (e.g. bed mask behind a selected pillow); never for fixed objects.
        overlap=int((m&target).sum())
        if overlap and body.allow_containing_overlap and editor_status(obj)!="protected":
            if m.sum()>=3*target.sum() and overlap>=.85*target.sum():
                allowed_containing.append(obj.id);continue
        protected|=m
        if overlap:preserved.append(obj.id)
    for surf in scene.surfaces:
        # Wall/floor are supporting background; windows and doors are protected.
        if surf.type in {"window","door","ceiling"}:protected|=bool_mask(surf,w,h)
    dilated=target
    if body.expand_px:
        dilated=np.asarray(Image.fromarray(target.astype(np.uint8)*255).filter(ImageFilter.MaxFilter(2*body.expand_px+1)))>0
    edit=dilated & ~protected
    original_count=int(target.sum())
    retained=int((target&protected).sum())
    if not edit.any() or not (target&edit).any():
        raise ValueError("Selected mask is fully covered by protected or unselected objects. Change the selection.")
    if int(edit.sum())>.70*w*h:
        raise ValueError("Selected mask covers over 70% of the image. Remove smaller groups first.")
    return edit,{"selected_ids":sorted(selected),"selected_pixels":original_count,
                 "edited_pixels":int(edit.sum()),"preserved_overlap_pixels":retained,
                 "preserved_object_ids":preserved,"allowed_containing_ids":allowed_containing,
                 "coverage":round(float(edit.mean()),4),"expand_px":body.expand_px}

def crop_context(image,mask):
    """Crop around all selected pixels, keep surrounding context, square-pad."""
    ys,xs=np.where(mask);h,w=mask.shape
    x0,x1=int(xs.min()),int(xs.max()+1);y0,y1=int(ys.min()),int(ys.max()+1)
    side=max(x1-x0,y1-y0)
    pad=max(64,int(side*.45))
    a,b,c,d=max(0,x0-pad),max(0,y0-pad),min(w,x1+pad),min(h,y1+pad)
    crop=np.asarray(image.crop((a,b,c,d)).convert("RGB"))
    m=mask[b:d,a:c].astype(np.uint8)*255
    ch,cw=m.shape;size=max(ch,cw)
    top=(size-ch)//2;left=(size-cw)//2
    crop=np.pad(crop,((top,size-ch-top),(left,size-cw-left),(0,0)),mode="edge")
    m=np.pad(m,((top,size-ch-top),(left,size-cw-left)),mode="constant")
    return Image.fromarray(crop),Image.fromarray(m), (a,b,c,d,left,top,size)

def encode_png(image):
    buf=io.BytesIO();image.save(buf,format="PNG");return base64.b64encode(buf.getvalue()).decode()

def reconstruction_prompt(scene,body):
    """Zero-cost context from detected categories. No LLM call or assumed hidden geometry."""
    entries={x["id"]:x for x in editor_index(scene)["objects"]}
    targets=sorted({entries[k]["category"].lower() for k in body.selected_ids})
    # General category policies, not hardcoded room IDs or image coordinates.
    policies=[
      (("blanket","throw","quilt","bedspread","comforter","duvet","pillow","cushion"),"continuous underlying upholstery or bedding with the original furniture shape, natural fabric texture"),
      (("rug","carpet","mat"),"continuous flooring matching the visible nearby floor, consistent material and perspective"),
      (("painting","picture","wall art","picture frame","mirror","television","tv"),"continuous adjacent wall or supporting surface, matching texture and perspective"),
      (("sofa","bed","chair","desk","table","cabinet","bookshelf","dresser"),"unoccupied room space, continuous wall and floor where visible, natural room perspective"),
      (("curtain","blind","shade"),"existing window or wall surface continued naturally without changing visible fixtures"),
    ]
    fills=[]
    for target in targets:
        fill=next((v for keys,v in policies if any(k in target for k in keys)), "matching visible adjacent supporting surface and room background")
        if fill not in fills:fills.append(fill)
    prompt=body.background_prompt.strip() or ("Photorealistic interior photograph. "+"; ".join(fills)+". Match existing lighting, color, geometry and texture; preserve surrounding objects.")
    negative=", ".join(targets+["duplicate object","distorted furniture","warped geometry","blur","seam","artifacts"])
    return prompt,negative,targets

def render(scene,canonical,body,cache=None,runner=None):
    edit,meta=build_mask(scene,body)
    base=Image.open(io.BytesIO(canonical.jpeg_bytes)).convert("RGB")
    prompt,negative,targets=reconstruction_prompt(scene,body)
    fingerprint=status().get("fingerprint") if runner is None else "mock-test"
    if not fingerprint:raise ModelUnavailable("PowerPaint not ready. Run SETUP_POWERPAINT.cmd first.")
    spec={"version":VERSION,"model":MODEL_ID,"fingerprint":fingerprint,"photo":scene.image_sha256,
          "prompt":prompt,"negative":negative,"seed":body.seed,"steps":body.steps,"resolution":body.resolution,"task":body.task}
    digest=hashlib.sha256(json.dumps(spec,sort_keys=True).encode()+edit.tobytes()).hexdigest()
    result=cache.get("editor_powerpaint_v1",digest) if cache else None
    hit=bool(result and "after_png" in result)
    if hit:
        after_png=result["after_png"];elapsed=0
    else:
        start=time.perf_counter()
        patch,mask,geo=crop_context(base,edit)
        generated=runner(patch,mask) if runner else run_powerpaint(patch,mask,prompt=prompt,negative_prompt=negative,
                  seed=body.seed,steps=body.steps,resolution=body.resolution,task=body.task)
        if not isinstance(generated,Image.Image) or generated.size!=(body.resolution,body.resolution):
            raise ModelUnavailable("PowerPaint runner returned invalid output.")
        a,b,c,d,left,top,size=geo
        generated=generated.convert("RGB").resize((size,size),Image.Resampling.LANCZOS).crop((left,top,left+c-a,top+d-b))
        after=base.copy()
        after.paste(generated,(a,b),Image.fromarray(edit[b:d,a:c].astype(np.uint8)*255))
        after_png=encode_png(after)
        elapsed=round((time.perf_counter()-start)*1000,1)
        if cache:cache.set("editor_powerpaint_v1",digest,{"after_png":after_png})
    return {"model":MODEL_ID,"image_sha256":scene.image_sha256,"result_id":digest,
            "before_png":encode_png(base),"after_png":after_png,"mask_png":encode_png(Image.fromarray(edit.astype(np.uint8)*255)),
            "cache_hit":hit,"latency_ms":elapsed,"external_requests":0,"prompt":prompt,"negative_prompt":negative,
            "selected_categories":targets,"seed":body.seed,"steps":body.steps,"resolution":body.resolution,"task":body.task,**meta,
            "notes":["Reconstructed background is an AI estimate, not a view of what is physically behind the object.",
                     "All pixels outside the final edit mask are preserved exactly relative to the canonical photo.",
                     "Overlapping protected or unselected masks may leave parts of a selected item visible."]}
