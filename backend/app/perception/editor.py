"""Local editor preparation: preserve the original evidence, index duplicate masks."""
from PIL import Image, ImageDraw, ImageChops
from app.perception.object_policy import family, normalize_label, editor_status
from app.schemas.scene import RoomScene

MAX_OBJECTS = 256
MAX_POINTS = 300_000

def raster(entity, width, height):
    # Native raster avoids collapsing nearby small objects into one 256px cell.
    mask = Image.new("1", (width, height), 0)
    draw = ImageDraw.Draw(mask)
    for ring in entity.polygons_px or [entity.polygon_px]:
        if len(ring) >= 3:
            draw.polygon([(p.x, p.y) for p in ring], fill=1)
    return mask

def area(mask):
    return mask.width * mask.height - mask.histogram()[0]

def duplicate_groups(objects, width, height):
    """Strict near-identity only; compare against every member to avoid chain merging.
    Return lists of original object records, not merged masks or fabricated IDs.
    """
    if len(objects) > MAX_OBJECTS:
        raise ValueError("Too many objects for interactive editor.")
    if sum(len(r) for o in objects for r in (o.polygons_px or [o.polygon_px])) > MAX_POINTS:
        raise ValueError("Scene geometry exceeds editor limits.")
    masks = [raster(o,width,height) for o in objects]
    sizes = [area(m) for m in masks]
    # Process largest masks first so full objects act as containers for split sub-parts (e.g., cupboard doors).
    from app.perception.object_policy import normalize_label as _norm
    order = sorted(range(len(objects)), key=lambda i: (-sizes[i], _norm(objects[i].category) == family(objects[i].category), -objects[i].confidence, i))
    groups = []
    for i in order:
        obj = objects[i]
        def same(j):
            old = objects[j]
            if not sizes[i] or not sizes[j]:
                return False
            # Do not merge a protected detection with a removable/uncertain label.
            if (editor_status(obj) == "protected") != (editor_status(old) == "protected"):
                return False
            if family(obj.category) != family(old.category):
                return False
            a,b=obj.bbox,old.bbox
            if a.x_max < b.x_min or b.x_max < a.x_min or a.y_max < b.y_min or b.y_max < a.y_min:
                return False
            inter = area(ImageChops.logical_and(masks[i],masks[j]))
            if not inter:
                return False
            small = min(sizes[i],sizes[j])
            # Merge either near-identical masks OR same-family sub-parts >=85% contained in the whole object.
            if inter / small >= .85:
                return True
            union = sizes[i]+sizes[j]-inter
            return bool(union and inter/union >= .85 and inter/max(sizes[i],sizes[j]) >= .90)
        g = next((g for g in groups if same(g[0])), None)
        if g is None: groups.append([i])
        else: g.append(i)
    return [[objects[i] for i in g] for g in groups]

def representative(group):
    # Prefer the largest container mask (already group[0]), then specific category, then confidence.
    return group[0] if len(group) > 1 else max(group, key=lambda o: (normalize_label(o.category) != family(o.category), o.confidence))

def editor_index(scene: RoomScene):
    groups = duplicate_groups(scene.objects,scene.image_width,scene.image_height)
    entries = []
    for group in groups:
        obj = representative(group)
        rings = obj.polygons_px or [obj.polygon_px]
        usable = any(len(r)>=3 for r in rings) and area(raster(obj,scene.image_width,scene.image_height))>0
        statuses = {editor_status(o) for o in group}
        status = "protected" if not usable or "protected" in statuses else "confirm" if "confirm" in statuses else "removable"
        entries.append({
            "id":obj.id,"category":obj.category,"confidence":obj.confidence,
            "status":status,"source_ids":[o.id for o in group],
            "polygons_px":[[p.model_dump() for p in r] for r in rings if len(r)>=3],
            "bbox":obj.bbox.model_dump(),"area_px":area(raster(obj,scene.image_width,scene.image_height)),
        })
    # Surfaces deliberately excluded from the selectable object index.
    return {"objects":entries,"source_object_count":len(scene.objects),
            "duplicate_count":len(scene.objects)-len(entries),
            "protected_surface_ids":[s.id for s in scene.surfaces],
            "external_requests":0}
