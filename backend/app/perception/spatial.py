"""Conservative image-space placement proposals from saved Phase 2 data.

No model calls. Masks represent visible pixels, not a 3D occupancy grid.
"""
import base64
import hashlib
import io
import json
import math
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from app.perception.depth import decode_depth, DepthError, check_alignment
from app.perception.image_utils import validate_and_preprocess_image
from app.schemas.scene import RoomScene, CandidateRegion, Point2D, BoundingBox, ProvenanceRecord
from app.schemas.spatial import SpatialResponse, SpatialCoverage, SpatialRegionDetails

MAX_JSON_BYTES = 32 * 1024 * 1024
MAX_PIXELS = 1280 * 1280
MAX_ENTITIES = 256
ALGORITHM = "spatial_rectangles_v1"


@dataclass(frozen=True)
class SpatialConfig:
    support_confidence: float = .65
    margin_fraction: float = .009
    minimum_side_fraction: float = .035
    minimum_area_fraction: float = .001
    depth_jump_threshold: float = .035
    maximum_regions_per_surface: int = 3
    maximum_regions: int = 12


def load_depth_result(raw):
    if len(raw) > MAX_JSON_BYTES:
        raise ValueError("Depth result exceeds size limit.")
    data = json.loads(raw)
    if not isinstance(data, dict) or "scene" not in data or "normalized_depth_png16" not in data:
        raise ValueError("Upload the complete Phase 2 depth result JSON, not only the scene or heatmap.")
    scene = RoomScene.model_validate(data["scene"])
    if not scene.depth or scene.depth.image_sha256 != scene.image_sha256:
        raise ValueError("Depth metadata does not match the scene image identity.")
    if scene.depth.encoding != "png16" or scene.depth.convention != "relative_inverse_1_near_0_far":
        raise ValueError("Unsupported depth representation.")
    w,h = scene.image_width,scene.image_height
    if w*h > MAX_PIXELS or len(scene.objects)+len(scene.surfaces)>MAX_ENTITIES:
        raise ValueError("Scene exceeds local spatial processing limits.")
    if (scene.depth.width,scene.depth.height)!=(w,h):
        raise ValueError("Phase 3 requires the depth raster to match canonical image dimensions exactly.")
    try:
        depth = decode_depth({"normalized_depth":data["normalized_depth_png16"],"depth_map_format":"png16"})
    except DepthError as exc:
        raise ValueError("Invalid or missing 16-bit numeric depth map.") from exc
    if depth.shape != (h,w):
        raise ValueError("Depth raster dimensions differ from scene dimensions.")
    return scene, depth, hashlib.sha256(base64.b64decode(data["normalized_depth_png16"])).hexdigest()


def entity_mask(entity,w,h):
    """Rasterize every canonical component, not a convex hull or an object bbox."""
    img=Image.new("1",(w,h),0)
    draw=ImageDraw.Draw(img)
    for ring in entity.polygons_px or [entity.polygon_px]:
        if len(ring)<3:
            continue
        pts=[(p.x,p.y) for p in ring]
        area=abs(sum(x*pts[(i+1)%len(pts)][1]-y*pts[(i+1)%len(pts)][0] for i,(x,y) in enumerate(pts)))/2
        if area>=1:
            draw.polygon(pts,fill=1)
    return np.asarray(img,dtype=bool)


def _bbox_mask(entity,w,h):
    mask=np.zeros((h,w),bool)
    b=entity.bbox
    if b is not None:
        mask[max(0,math.floor(b.y_min)):min(h,math.ceil(b.y_max)),
             max(0,math.floor(b.x_min)):min(w,math.ceil(b.x_max))]=True
    return mask


def _dilate(mask,r):
    if not r:
        return mask.copy()
    img=Image.fromarray(mask.astype(np.uint8)*255)
    return np.asarray(img.filter(ImageFilter.MaxFilter(2*r+1)))>0


def _erode(mask,r):
    # Explicit zero padding: a candidate cannot touch the image edge.
    if not r:
        return mask.copy()
    img=Image.fromarray(np.pad(mask.astype(np.uint8)*255,r))
    return np.asarray(img.filter(ImageFilter.MinFilter(2*r+1)))[r:-r,r:-r]>0


def _verify_stats(entity,mask,depth):
    # Detect incorrect same-size numeric maps by checking stored Phase 2 evidence.
    # This is a consistency check, not a cryptographic authentication of the scene.
    stats=entity.depth_stats
    if stats is None:
        return
    values=depth[mask]
    if values.size!=stats.pixel_count or not values.size:
        raise ValueError(f"Depth mask pixel-count mismatch for {entity.id}.")
    p10,median,p90=np.percentile(values,[10,50,90])
    if max(abs(float(p10)-stats.p10),abs(float(median)-stats.median),abs(float(p90)-stats.p90))>2/65535:
        raise ValueError(f"Depth map does not match saved statistics for {entity.id}.")


def _largest_rectangle(mask,min_side,min_area):
    """Largest fully true axis-aligned rectangle, half-open coordinates.

    Histogram/monotonic-stack algorithm. Never fills holes in the support mask.
    """
    ys,xs=np.where(mask)
    if not len(xs):
        return None
    xoff,yoff=int(xs.min()),int(ys.min())
    crop=mask[yoff:int(ys.max())+1,xoff:int(xs.max())+1]
    heights=np.zeros(crop.shape[1],np.int32)
    best=None;best_area=0
    for y,row in enumerate(crop):
        heights=np.where(row,heights+1,0)
        stack=[]
        for x,height in enumerate([*heights.tolist(),0]):
            left=x
            while stack and stack[-1][1]>height:
                left,old=stack.pop()
                width=x-left
                area=width*old
                if width>=min_side and old>=min_side and area>=min_area and area>best_area:
                    best_area=area
                    best=(left+xoff,y+1-old+yoff,x+xoff,y+1+yoff)
            if not stack or stack[-1][1]<height:
                stack.append((left,height))
    return best


def _png(im):
    buf=io.BytesIO()
    im.save(buf,format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def analyze_spatial(raw:bytes, photo:bytes|None=None, config:SpatialConfig=SpatialConfig()):
    start=time.perf_counter()
    scene,depth,depth_sha=load_depth_result(raw)
    if scene.placements:
        raise ValueError("Input already contains placements. Use the original Phase 2 result to avoid invalid anchors.")
    w,h=scene.image_width,scene.image_height
    if photo is not None:
        prepared=validate_and_preprocess_image(photo)
        check_alignment(prepared,scene)
        with Image.open(io.BytesIO(prepared.jpeg_bytes)) as im:
            background=im.convert("RGB")
        overlay_source="verified_canonical_photo"
    else:
        background=Image.fromarray(np.rint(depth*255).astype(np.uint8)).convert("RGB")
        overlay_source="depth_grayscale"
    margin=max(2,round(max(w,h)*config.margin_fraction))
    min_side=max(8,round(max(w,h)*config.minimum_side_fraction))
    min_area=max(min_side**2,round(w*h*config.minimum_area_fraction))
    occupied=np.zeros((h,w),bool); openings=occupied.copy()
    all_surface=occupied.copy(); support_count=np.zeros((h,w),np.uint16)
    supports=[]; notes=[]
    # Include all object classes, including rugs and ambiguous objects. Do not infer free
    # space from occupancy_status == "unknown", confidence, or duplicate class labels.
    for obj in scene.objects:
        mask=entity_mask(obj,w,h)
        _verify_stats(obj,mask,depth)
        if not mask.any():
            mask=_bbox_mask(obj,w,h)
            notes.append(f"{obj.id}: missing polygon; bounding box excluded conservatively.")
        occupied|=mask
    for surface in scene.surfaces:
        mask=entity_mask(surface,w,h)
        _verify_stats(surface,mask,depth)
        if not mask.any():
            # A missing polygon is not usable support.
            openings|=_bbox_mask(surface,w,h)
            continue
        all_surface|=mask
        if surface.type in ("floor","wall") and surface.confidence>=config.support_confidence:
            supports.append((surface,mask))
            support_count+=mask.astype(np.uint16)
        else:
            openings|=mask
    blocked=occupied|openings
    unknown=~(all_surface|occupied|openings)
    # Any boundary with rapid depth change is excluded, not treated as empty.
    jump=np.zeros((h,w),bool)
    dx=np.abs(np.diff(depth,axis=1))>config.depth_jump_threshold
    dy=np.abs(np.diff(depth,axis=0))>config.depth_jump_threshold
    jump[:,:-1]|=dx; jump[:,1:]|=dx; jump[:-1,:]|=dy; jump[1:,:]|=dy
    danger=_dilate(blocked|jump,margin)
    eligible=np.zeros((h,w),bool)
    candidates=[]; details=[]; selected=np.zeros((h,w),bool)
    for surface,mask in supports:
        # Exclusive ownership only, and stay away from uncertain mask edges.
        # Erosion makes holes, unknown gaps and the image border conservative.
        safe=_erode(mask&(support_count==1),margin)&~danger
        eligible|=safe
        remaining=safe.copy()
        for _ in range(config.maximum_regions_per_surface):
            if len(candidates)>=config.maximum_regions:
                break
            rect=_largest_rectangle(remaining,min_side,min_area)
            if rect is None: break
            x0,y0,x1,y1=rect
            assert safe[y0:y1,x0:x1].all()
            selected[y0:y1,x0:x1]=True
            remaining[max(0,y0-margin):min(h,y1+margin),max(0,x0-margin):min(w,x1+margin)]=False
            vals=depth[y0:y1,x0:x1]
            p10,med,p90=map(float,np.percentile(vals,[10,50,90]))
            area=(x1-x0)*(y1-y0)
            # Ranking heuristic only, not a probability of fit.
            score=surface.confidence*(.6*min(1,area/(.03*w*h))+.4*(1-(p90-p10)))
            rid="region-"+hashlib.sha256(f"{scene.image_sha256}:{surface.id}:{rect}:{ALGORITHM}".encode()).hexdigest()[:16]
            candidates.append(CandidateRegion(id=rid,surface_id=surface.id,
                polygon_px=[Point2D(x=x,y=y) for x,y in [(x0,y0),(x1-1,y0),(x1-1,y1-1),(x0,y1-1)]],
                clearance_px=float(margin),scale_status="estimated",confidence=surface.confidence))
            details.append(SpatialRegionDetails(region_id=rid,surface_id=surface.id,surface_type=surface.type,
                bbox_px_exclusive=BoundingBox(x_min=x0,y_min=y0,x_max=x1,y_max=y1),
                area_px=area,width_px=x1-x0,height_px=y1-y0,depth_median=med,depth_p10=p10,depth_p90=p90,score=float(score)))
    pairs=sorted(zip(candidates,details),key=lambda x:(-x[1].score,x[0].id))
    candidates=[c for c,_ in pairs];details=[d for _,d in pairs]
    assert not (selected&~eligible).any()
    assert not (eligible&(blocked|unknown)).any()
    # Disjoint coverage classes; selected is a SUBSET of eligible, not an extra class.
    noneligible=~(blocked|unknown|eligible)
    coverage=SpatialCoverage(total_pixels=w*h,blocked_pixels=int(blocked.sum()),unknown_pixels=int(unknown.sum()),
        noneligible_surface_pixels=int(noneligible.sum()),eligible_pixels=int(eligible.sum()),selected_candidate_pixels=int(selected.sum()))
    colors=np.zeros((h,w,3),np.uint8)
    colors[unknown]=(100,116,139);colors[blocked]=(205,66,62)
    colors[noneligible]=(224,166,60);colors[eligible]=(36,156,172);colors[selected]=(35,190,95)
    classification=Image.fromarray(colors)
    overlay=Image.blend(background,classification,.38)
    draw=ImageDraw.Draw(overlay)
    for n,d in enumerate(details,1):
        b=d.bbox_px_exclusive
        x,y=int(b.x_min),int(b.y_min)
        draw.rectangle((x,y,int(b.x_max)-1,int(b.y_max)-1),outline=(22,255,140),width=2)
        draw.text((x+2,y+2),str(n),fill=(255,255,255),stroke_width=1,stroke_fill=(0,0,0))
    scene=scene.model_copy(deep=True)
    scene.candidate_regions=candidates
    scene.provenance=[p for p in scene.provenance if p.model!=ALGORITHM]
    scene.provenance.append(ProvenanceRecord(provider="local",model=ALGORITHM,timestamp=datetime.now(timezone.utc)))
    notes += ["Image-space proposals only: no metres, real-world fit, support strength, or hidden/occluded geometry.",
              "Red = blocked/non-target (includes objects, openings, ceiling and low-confidence surfaces); gray = unknown.",
              "Amber = visible but excluded support; teal = eligible but not selected; green = candidate region.",
              "Rugs and all other detected objects are blocked conservatively; rectangular proposals may miss narrow/irregular spaces.",
              "Depth edges, thresholds, pixel clearance, and ranking are heuristics, not calibrated probabilities."]
    if not details:
        notes.append("No sufficiently large conservative placement region found. Do not invent one.")
    if photo is None:
        notes.append("Overlay uses the numeric depth grayscale; original photo identity was not verified.")
    return SpatialResponse(scene=scene,region_details=details,coverage=coverage,classification_png=_png(classification),
        overlay_png=_png(overlay),overlay_source=overlay_source,numeric_depth_sha256=depth_sha,
        settings={**asdict(config),"margin_px":margin,"minimum_side_px":min_side,"minimum_area_px":min_area},
        notes=notes,latency_ms=round((time.perf_counter()-start)*1000,2))
