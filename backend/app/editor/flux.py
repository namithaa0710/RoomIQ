"""Full-frame FLUX.2 Klein reference-guided edits; no output compositing."""
import base64
import hashlib
import io
import json
import math
import re
import time
from pathlib import Path

import httpx
import numpy as np
from PIL import Image, ImageChops, ImageStat
from app.editor.removal import build_mask, reconstruction_prompt
from app.perception.depth import check_alignment
from app.perception.image_utils import validate_and_preprocess_image
from app.core.quota import QuotaExhaustedError
from app.reasoning.design_intent import LOCK
from app.shopping.preview import decode_image

MODEL = "@cf/black-forest-labs/flux-2-klein-4b"
VERSION = "flux-full-frame-1"
NAMESPACE = "editor_flux_v1"
# Historical provider key is shared with Cloudflare reasoning, NOT a second allowance.
PROVIDER = "cloudflare_qwen"


class FluxUnavailable(Exception):
    pass


class FluxFailure(Exception):
    pass


def png(im):
    out = io.BytesIO()
    im.save(out, format="PNG")
    return out.getvalue()


def fit(im, resample):
    scale = min(1, 510 / max(im.size))
    return im.resize(tuple(max(1, round(n * scale)) for n in im.size), resample)


def prepare(scene, photo, selection, product=None, *, replacement_group=False, target_location=""):
    canonical = validate_and_preprocess_image(photo)
    check_alignment(canonical, scene)
    base = Image.open(io.BytesIO(canonical.jpeg_bytes)).convert("RGB")
    if not all(256 <= n <= 1920 for n in base.size):
        raise ValueError("Canonical room dimensions must be 256–1920 pixels per side.")
    edit, meta = build_mask(scene, selection)
    mask = Image.fromarray(edit.astype(np.uint8)*255)
    room_ref = fit(base, Image.Resampling.LANCZOS)
    mask_ref = mask.resize(room_ref.size, Image.Resampling.NEAREST)
    if not mask_ref.getbbox() or not mask_ref.histogram()[0]:
        raise ValueError("Mask lost its selected or unselected area at reference resolution.")
    background, _, categories = reconstruction_prompt(scene, selection)
    labels = ", ".join(categories)
    prompt = ("Edit the complete photograph in image 0. Image 1 is its aligned binary selection map: "
              f"white marks the selected {labels}; black marks everything to preserve. ")
    refs = [room_ref, mask_ref.convert("RGB")]
    if product is None:
        prompt += f"Remove ONLY the selected {labels}. Reconstruct the revealed background: {background}. "
    else:
        if len(selection.selected_ids) != 1 and not replacement_group:
            raise ValueError("Select exactly one object to replace.")
        # White background for transparent reference; no changes to room/output.
        raw = decode_image(product)
        prod = Image.new("RGB", raw.size, "white")
        prod.paste(raw, mask=raw.getchannel("A"))
        refs.append(fit(prod, Image.Resampling.LANCZOS))
        prompt += ("Image 2 shows the exact replacement product. Replace ONLY the selected object with the "
                   "product in image 2 in the same location, matching its design, material, pattern, color "
                   "and texture. Match the room perspective and natural lighting. Do not invent another product. ")
    if target_location:
        prompt += f"Target location in the photograph: {target_location}. Treat the entire white selection as one edit; retain all other instances of the same category. " 
    prompt += ("Preserve all unselected objects, architecture, colors, exposure, shadows, room geometry, camera "
               "position, framing and aspect ratio as faithfully as possible. Do not zoom, crop, rotate or "
               "reframe. Output only the entire edited room photograph, no mask, outlines, annotations or text.")
    payload = [png(x) for x in refs]
    key = hashlib.sha256(json.dumps([VERSION, MODEL, canonical.sha256, base.size, selection.seed,
                                     prompt, [hashlib.sha256(x).hexdigest() for x in payload]],
                                    sort_keys=True).encode()).hexdigest()
    # Prior benchmark formula, conservatively rounded up; dashboard is authoritative.
    def tiles(size):
        return math.ceil(size[0]/512)*math.ceil(size[1]/512)
    estimate = math.ceil(sum(tiles(x.size)*5.37 for x in refs) + tiles(base.size)*26.05)
    return base, mask, payload, prompt, key, estimate, meta


def output_info(raw, base, mask):
    if not raw or len(raw) > 24*1024*1024:
        raise FluxFailure("Missing or oversized model output; no retry.")
    with Image.open(io.BytesIO(raw)) as im:
        if im.format not in {"JPEG","PNG","WEBP"} or max(im.size)>1920:
            raise FluxFailure("Unexpected model output format or dimensions; no retry.")
        mime = Image.MIME[im.format]
        size = im.size
        im.load()
        result = {"output_base64":base64.b64encode(raw).decode(), "output_mime":mime,
                  "output_dimensions":list(size), "original_dimensions":list(base.size),
                  "dimensions_match_original":size==base.size,
                  "outside_mask_changed_fraction":None,"outside_mask_mean_absolute_rgb_error":None,
                  "strict_preservation_pass":False}
        if size == base.size:
            diff = ImageChops.difference(base,im.convert("RGB"))
            outside = mask.point(lambda v:255-v)
            changed = np.any(np.asarray(diff)!=0,axis=2)
            frac = float(changed[np.asarray(outside)>0].mean())
            result.update(outside_mask_changed_fraction=frac,
                          outside_mask_mean_absolute_rgb_error=sum(ImageStat.Stat(diff,mask=outside).mean)/3,
                          strict_preservation_pass=frac==0)
    return result


def live_guard(settings):
    s=settings
    return bool(s.roomiq_strict_free_tier_only and s.roomiq_flux_free_tier_verified
                and (getattr(s,"roomiq_unlimited_usage",False) or (s.roomiq_flux_live_attempt_limit and s.roomiq_cloudflare_verified_remaining_neurons))
                and re.fullmatch(r"[0-9a-fA-F]{32}",s.cloudflare_account_id)
                and s.cloudflare_api_token)


def reserve(s, cache, ledger, estimate):
    if not live_guard(s):
        raise FluxUnavailable("Configure Cloudflare credentials, verify Workers Free and remaining neurons, and enable the FLUX attempt limit.")
    check=ledger.check_quota(PROVIDER,estimated_neurons=estimate)
    if getattr(s,"roomiq_unlimited_usage",False):
        ledger.record_usage(PROVIDER,requests=1,neurons=estimate)
        return
    state=ledger.get_state()
    used=state.providers.get(PROVIDER)
    limit=min(10000,s.cloudflare_daily_neuron_limit,s.roomiq_cloudflare_verified_remaining_neurons)
    if not check.allowed or (used.neurons_today if used else 0)+estimate>limit:
        raise QuotaExhaustedError(PROVIDER,"Shared Cloudflare Neuron allowance insufficient.")
    folder=Path(cache.base_dir)/"flux_live_attempts"
    folder.mkdir(parents=True,exist_ok=True)
    for n in range(1,s.roomiq_flux_live_attempt_limit+1):
        try:
            with (folder/f"attempt_{n}.lock").open("x",encoding="utf-8") as f:
                json.dump({"day_utc":state.day_utc,"estimated_neurons":estimate,"model":MODEL},f)
            break
        except FileExistsError:
            continue
    else:
        raise QuotaExhaustedError(PROVIDER,"FLUX validation attempt cap reached.")
    # Charge conservatively before dispatch, even on failure or cancellation.
    ledger.record_usage(PROVIDER,requests=1,neurons=estimate)


async def render_flux(settings,cache,ledger,prepared,seed,allow_live=False,consent=False,http=None):
    base,mask,refs,prompt,key,estimate,meta=prepared
    async with LOCK:
        cached=cache.get(NAMESPACE,key)
        hit=cached is not None
        elapsed=0
        if hit:
            try:
                raw=base64.b64decode(cached["output_base64"],validate=True)
                output=output_info(raw,base,mask)
            except (ValueError,TypeError,KeyError,OSError) as exc:
                raise FluxFailure("Invalid cached output; no automatic retry.") from exc
        else:
            if not allow_live or not consent:
                raise FluxUnavailable("No cached edit. Explicit live permission and Cloudflare photo consent required.")
            reserve(settings,cache,ledger,estimate)
            endpoint=f"https://api.cloudflare.com/client/v4/accounts/{settings.cloudflare_account_id}/ai/run/{MODEL}"
            fields={"prompt":prompt,"width":str(base.width),"height":str(base.height),"seed":str(seed)}
            files={f"input_image_{i}":(f"reference_{i}.png",raw,"image/png") for i,raw in enumerate(refs)}
            start=time.perf_counter()
            try:
                async def send(c):
                    return await c.post(endpoint,headers={"Authorization":f"Bearer {settings.cloudflare_api_token}"},
                                        data=fields,files=files,timeout=180,follow_redirects=False)
                if http is not None:
                    r=await send(http)
                else:
                    async with httpx.AsyncClient(transport=httpx.AsyncHTTPTransport(retries=0),trust_env=False) as c:
                        r=await send(c)
                if r.status_code!=200:
                    raise FluxFailure(f"Cloudflare HTTP {r.status_code}; no retry.")
                if r.headers.get("content-type","").startswith("image/"):
                    raw=r.content
                else:
                    obj=r.json()
                    if obj.get("success") is False:
                        raise FluxFailure("Unsuccessful Cloudflare response; no retry.")
                    val=obj["result"]["image"]
                    raw=base64.b64decode(val.split(",",1)[-1] if val.startswith("data:") else val,validate=True)
                output=output_info(raw,base,mask)
            except (httpx.HTTPError,ValueError,TypeError,KeyError,AttributeError,OSError) as exc:
                raise FluxFailure("Cloudflare transport or output validation failed; no retry.") from exc
            elapsed=round((time.perf_counter()-start)*1000,1)
            cache.set(NAMESPACE,key,{"output_base64":output["output_base64"]})
    return {**meta,**output,"model":MODEL,"mode":"replace" if len(refs)==3 else "remove",
            "result_id":key,"mask_png":base64.b64encode(png(mask)).decode(),
            "cache_hit":hit,"external_requests":0 if hit else 1,"estimated_neurons":0 if hit else estimate,
            "latency_ms":elapsed,"prompt":prompt,"physical_fit":"unverified",
            "notes":["Direct model bytes, no cropping, pasting, resizing or blending.",
                     "Mask is a visual reference, not native hard inpainting conditioning.",
                     "Product identity, geometry and unchanged background require visual review.",
                     "Neuron charge is an estimate; check Cloudflare dashboard."]}
