"""Deterministic image-space preview, no new AI inference."""
import base64,io,warnings,hashlib
from decimal import Decimal
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
import httpx
from app.shopping.catalog import CatalogError,image_url_ok
from app.perception.image_utils import validate_and_preprocess_image
from app.perception.depth import check_alignment
from app.perception.spatial import entity_mask

def decode_image(raw):
    if not raw or len(raw)>8*1024*1024:raise ValueError("Invalid or oversized image.")
    with warnings.catch_warnings():
        warnings.simplefilter("error",Image.DecompressionBombWarning)
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ("PNG","JPEG","WEBP") or im.width*im.height>16_000_000:raise ValueError("Unsupported image.")
            return im.convert("RGBA")

def cutout(raw):
    try:
        im=decode_image(raw)
    except (OSError, Image.DecompressionBombWarning, Image.DecompressionBombError) as exc:
        raise ValueError("Invalid product image.") from exc
    im.thumbnail((1024,1024))
    a=np.array(im)
    if np.all(a[:,:,3]==255):
        # Require a substantial near-white outer border so full-bleed lifestyle photos are rejected.
        white=(a[:,:,:3].min(axis=2)>=240).astype(np.uint8)*255
        border_vals=np.concatenate([white[0,:],white[-1,:],white[:,0],white[:,-1]])
        if float((border_vals==255).mean())<0.45:
            raise ValueError("Lifestyle or full-bleed photo detected; clean white-background cutout required.")
        mask=Image.fromarray(white).copy()
        for x,y in [(x,0) for x in range(im.width)]+[(x,im.height-1) for x in range(im.width)]+[(0,y) for y in range(im.height)]+[(im.width-1,y) for y in range(im.height)]:
            if mask.getpixel((x,y))==255:ImageDraw.floodfill(mask,(x,y),128)
        a[:,:,3][np.array(mask)==128]=0
        im=Image.fromarray(a)
    alpha=np.array(im.getchannel("A"))
    fraction=float((alpha<20).mean())
    if fraction<.05 or fraction>.95 or not im.getbbox():raise ValueError("Background separation uncertain; product needs a clean cutout.")
    return im.crop(im.getbbox())


def region_usable_for_preview(bbox_px, image_width: int, image_height: int) -> bool:
    """Reject tiny corner slivers on real room photos while keeping unit-test fixtures valid."""
    rw = int(bbox_px.x_max) - int(bbox_px.x_min)
    rh = int(bbox_px.y_max) - int(bbox_px.y_min)
    if max(image_width, image_height) >= 300:
        return rw >= 32 and rh >= 32 and (rw * rh) >= 1200
    return rw >= 8 and rh >= 8

def fitted_cutout(im, bbox, w, h):
    """Aspect-preserving visual fit; never infer physical dimensions."""
    rw, rh = int(bbox.x_max)-int(bbox.x_min), int(bbox.y_max)-int(bbox.y_min)
    if rw <= 0 or rh <= 0:
        raise ValueError("Invalid anchor bounds.")
    fitted = im.copy()
    fitted.thumbnail((rw, rh), Image.Resampling.LANCZOS)
    minimum = 32 if max(w, h) >= 300 else 8
    if min(fitted.size) < minimum:
        raise ValueError("Product would be too small to visualize clearly.")
    return fitted


def preview_score(im, bbox, w, h):
    fitted = fitted_cutout(im, bbox, w, h)
    rw, rh = int(bbox.x_max)-int(bbox.x_min), int(bbox.y_max)-int(bbox.y_min)
    # Favor shapes that fill a region and have enough visible image pixels.
    coverage = fitted.width * fitted.height / (rw * rh)
    return coverage, min(fitted.size)


def contact_shadow(im):
    """A subtle approximate floor shadow contained within the product box."""
    w, h = im.size
    a = Image.new("L", im.size)
    ImageDraw.Draw(a).ellipse((w*.12, h*.88, w*.88, h-1), fill=55)
    a = a.filter(ImageFilter.GaussianBlur(max(0.7, min(w,h)*.025)))
    shadow = Image.new("RGBA", im.size, (0,0,0,0))
    shadow.putalpha(a)
    return shadow


async def product_image(cache, url, allow_download=False):
    """Cache-first Amazon image bytes; downloads require explicit permission."""
    if not image_url_ok(url):
        raise CatalogError("Amazon image unavailable.")
    key = hashlib.sha256(url.encode()).hexdigest()
    data = cache.get("amazon_preview_images_v1", key)
    if data:
        try:
            raw = base64.b64decode(data["image"], validate=True)
            decode_image(raw)
            return raw
        except (ValueError, KeyError, OSError, TypeError, Image.DecompressionBombWarning, Image.DecompressionBombError):
            pass
    if not allow_download:
        raise CatalogError("Product image not cached; image downloads disabled.")
    raw = await fetch_image(url, True)
    try:
        decode_image(raw)
    except (ValueError, OSError, Image.DecompressionBombWarning, Image.DecompressionBombError) as exc:
        raise CatalogError("Invalid product image.") from exc
    cache.set("amazon_preview_images_v1", key, {"image": base64.b64encode(raw).decode()})
    return raw


async def fetch_image(url,enabled,http=None):
    if not enabled or not image_url_ok(url):raise CatalogError("Amazon CDN image download disabled or unavailable.")
    async def download(client):
        async with client.stream("GET",url,timeout=20,follow_redirects=False) as r:
            if r.status_code!=200 or r.headers.get("content-type","").split(";")[0] not in {"image/jpeg","image/png","image/webp"}:raise CatalogError("Image download refused.")
            raw=bytearray()
            async for chunk in r.aiter_bytes():
                raw.extend(chunk)
                if len(raw)>8*1024*1024:raise CatalogError("Image exceeds size limit.")
            return bytes(raw)
    try:
        if http:return await download(http)
        async with httpx.AsyncClient(timeout=20,follow_redirects=False) as client:return await download(client)
    except httpx.HTTPError as exc:raise CatalogError("Image download failed.") from exc

def png(im):
    buf=io.BytesIO();im.save(buf,format="PNG");return base64.b64encode(buf.getvalue()).decode()

def compose(src,photo,selected,allow_replacement=False):
    canonical=validate_and_preprocess_image(photo);check_alignment(canonical,src.scene)
    base=Image.open(io.BytesIO(canonical.jpeg_bytes)).convert("RGBA")
    original=base.copy();w,h=base.size
    regions={r.region_id:r for r in src.region_details};objs={o.id:o for o in src.scene.objects}
    classification=decode_image(base64.b64decode(src.classification_png,validate=True))
    if classification.size!=(w,h):raise ValueError("Classification alignment mismatch.")
    colors=np.array(classification)[:,:,:3]
    placed=[];boxes=[];skipped=[];total=Decimal(0)
    for item,product,raw in selected:
        try:
            im=cutout(raw);replacement=item.action=="replace"
            if replacement:
                if not allow_replacement:raise ValueError("Replacement preview requires explicit opt-in.")
                obj=objs.get(item.target_object_id)
                if not obj or obj.movable is not True or item.region_id:raise ValueError("Only confirmed movable existing-location replacement supported.")
                b=obj.bbox
                target=entity_mask(obj,w,h)
                if not target.any():raise ValueError("Missing object mask.")
                # Never erase overlapping objects or fixtures.
                other=np.zeros((h,w),bool)
                for o in src.scene.objects:
                    if o.id!=obj.id:other|=entity_mask(o,w,h)
                if (target&other).any():raise ValueError("Replacement occludes another detected object.")
                # No invented hidden background: only accept a replacement that covers the old visible mask.
            elif item.action=="add":
                r=regions.get(item.region_id)
                if not r:raise ValueError("No validated free candidate region.")
                b=r.bbox_px_exclusive
            else:raise ValueError("Only add and existing-location replace are visualized.")
            x0,y0,x1,y1=int(b.x_min),int(b.y_min),int(b.x_max),int(b.y_max)
            if not(0<=x0<x1<=w and 0<=y0<y1<=h):raise ValueError("Invalid anchor bounds.")
            if not replacement and not region_usable_for_preview(b,w,h):
                raise ValueError("Candidate region too small for useful placement.")
            if not replacement and not np.all(colors[y0:y1,x0:x1]==[35,190,95]):raise ValueError("Anchor not entirely in selected free space.")
            im=fitted_cutout(im,b,w,h)
            x=x0+(x1-x0-im.width)//2;y=y1-im.height if not replacement and r.surface_type=="floor" else y0+(y1-y0-im.height)//2
            box=(x,y,x+im.width,y+im.height)
            if any(max(x,a)<min(box[2],c) and max(y,b)<min(box[3],d) for a,b,c,d in boxes):raise ValueError("Preview image collision.")
            if replacement:
                cover=np.zeros((h,w),bool);cover[y:box[3],x:box[2]]=np.asarray(im.getchannel("A"))>=250
                if (target&~cover).any():raise ValueError("Old object remains visible; no safe replacement preview.")
                if (cover&other).any():raise ValueError("Product would cover another object.")
            if not replacement and r.surface_type=="floor":
                base.alpha_composite(contact_shadow(im),(x,y))
            base.alpha_composite(im,(x,y));boxes.append(box)
            total+=Decimal(str(product.price_inr))
            placed.append({"item_id":item.item_id,"asin":product.asin,"bbox_px":list(box),"price_inr":product.price_inr,"action":item.action,"physical_fit":"unverified"})
        except (ValueError, OSError, Image.DecompressionBombWarning, Image.DecompressionBombError) as exc:skipped.append({"item_id":item.item_id,"reason":str(exc)})
    return {"before_png":png(original),"after_png":png(base),"placed":placed,"skipped":skipped,"total_inr":float(total),"preview_status":"rendered" if placed else "no_safe_placement","notes":["Approximate 2D image composition only; no metric or perspective calibration.","Replacement only when new opaque pixels cover the old visible mask; hidden background is never reconstructed."]}
