"""Mock-only FLUX validation; test payloads are synthetic."""
import base64
import io
import json
import httpx
import pytest
from PIL import Image
from app.config import Settings
from app.core.cache import LocalArtifactCache
from app.core.quota import QuotaLedger, QuotaExhaustedError
from app.editor.flux import MODEL,prepare,render_flux,FluxUnavailable,FluxFailure
from app.editor.removal import RemovalSelection
from app.perception.image_utils import validate_and_preprocess_image
from app.perception.sam3 import parse_sam3_response


def image(size=(800,600),color="white",fmt="PNG"):
    out=io.BytesIO();Image.new("RGB",size,color).save(out,format=fmt)
    return out.getvalue()


def sample():
    photo=image()
    scene=parse_sam3_response({"prompt_results":[{"echo":{"text":"blanket"},"predictions":[
        {"confidence":.95,"masks":[[[100,100],[400,100],[400,300],[100,300]]]}]}]},
        validate_and_preprocess_image(photo),["blanket"])
    sel=RemovalSelection(image_sha256=scene.image_sha256,selected_ids=[scene.objects[0].id])
    return photo,scene,sel


def setup(tmp_path,**kwargs):
    settings=Settings(_env_file=None,roomiq_unlimited_usage=False,cloudflare_account_id="a"*32,cloudflare_api_token="mock-token",
        roomiq_flux_free_tier_verified=True,roomiq_flux_live_attempt_limit=1,
        roomiq_cloudflare_verified_remaining_neurons=10000,**kwargs)
    return settings,LocalArtifactCache(tmp_path/"cache"),QuotaLedger(tmp_path/"ledger.json")


def test_aligned_full_frame_and_reference_key():
    photo,scene,sel=sample()
    a=prepare(scene,photo,sel)
    b=prepare(scene,photo,sel,image((700,400),"green"))
    assert len(a[2])==2 and len(b[2])==3 and a[4]!=b[4]
    refs=[Image.open(io.BytesIO(x)) for x in b[2]]
    assert refs[0].size==refs[1].size==(510,382)
    assert max(refs[2].size)==510
    assert set(refs[1].convert("L").getdata())=={0,255}
    assert b[0].size==(800,600)
    assert "image 2" in b[3]


@pytest.mark.asyncio
async def test_native_bytes_mismatch_cache_and_shared_quota(tmp_path):
    s,c,l=setup(tmp_path)
    photo,scene,sel=sample()
    p=prepare(scene,photo,sel,image((400,400),"red"))
    raw=image((800,592),"blue","JPEG")
    calls=[]
    def handler(req):
        calls.append(req)
        assert req.url.path.endswith(MODEL)
        assert b'name="input_image_0"' in req.content
        assert b'name="input_image_1"' in req.content
        assert b'name="input_image_2"' in req.content
        assert b'800' in req.content and b'600' in req.content
        return httpx.Response(200,content=raw,headers={"content-type":"image/jpeg"})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(FluxUnavailable): await render_flux(s,c,l,p,42,True,False,http)
        first=await render_flux(s,c,l,p,42,True,True,http)
        replay=await render_flux(s,c,l,p,42,False,False,http)
        assert base64.b64decode(first["output_base64"])==raw
        assert first["output_dimensions"]==[800,592] and not first["dimensions_match_original"]
        assert first["outside_mask_changed_fraction"] is None
        assert replay["cache_hit"] and replay["external_requests"]==0 and len(calls)==1
        assert l.get_state().providers["cloudflare_qwen"].neurons_today==p[5]
        different=prepare(scene,photo,sel,image((400,400),"green"))
        with pytest.raises(QuotaExhaustedError): await render_flux(s,c,l,different,42,True,True,http)
        assert len(calls)==1


@pytest.mark.asyncio
async def test_http_failure_reserves_attempt_without_retry(tmp_path):
    s,c,l=setup(tmp_path);photo,scene,sel=sample();p=prepare(scene,photo,sel)
    requests=[]
    def handler(req):
        requests.append(req);return httpx.Response(503)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(FluxFailure,match="503"): await render_flux(s,c,l,p,42,True,True,http)
        with pytest.raises(QuotaExhaustedError): await render_flux(s,c,l,p,42,True,True,http)
    assert len(requests)==1
    assert l.get_state().providers["cloudflare_qwen"].requests_today==1


@pytest.mark.asyncio
async def test_shared_neuron_headroom_and_disabled(tmp_path):
    s,c,l=setup(tmp_path);photo,scene,sel=sample();p=prepare(scene,photo,sel)
    l.record_usage("cloudflare_qwen",neurons=9999)
    with pytest.raises(QuotaExhaustedError):await render_flux(s,c,l,p,42,True,True)
    with pytest.raises(FluxUnavailable):await render_flux(s.model_copy(update={"roomiq_flux_free_tier_verified":False}),c,l,p,42,True,True)
    assert not (c.base_dir/"flux_live_attempts").exists()
