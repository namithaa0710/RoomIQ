"""Voice studio: resolve, preview, confirm, search, render. No arbitrary fallback."""
import base64,io
import numpy as np
from PIL import Image
from fastapi import APIRouter,Request,Form,File,UploadFile,HTTPException
from pydantic import BaseModel,ConfigDict
from starlette.concurrency import run_in_threadpool
from app.api.voice_routes import owner
from app.api.editor_routes import ROOT,SAMPLES,MAX_SCENE,require_scene
from app.api.shopping_routes import catalog
from app.shopping.replacement import scene_from
from app.shopping.catalog import CatalogError
from app.shopping.preview import product_image
from app.perception.image_utils import validate_and_preprocess_image
from app.perception.depth import check_alignment
from app.perception.editor import editor_index
from app.editor.removal import encode_png
from app.editor.flux import prepare,render_flux,live_guard,FluxUnavailable,FluxFailure
from app.voice.grounding import Intent,candidates,validated_selection,requirement,eligible_product
from app.voice.intent_service import resolve_intent
from app.reasoning.design_intent import DesignUnavailable
from app.schemas.languages import LANGUAGE_NAMES

router=APIRouter(prefix="/voice/edit",tags=["voice-grounding"])
class Plan(BaseModel):
    model_config=ConfigDict(extra="forbid")
    intent:Intent
    anchor:str
    image_sha256:str
    confirmed:bool=False

async def source(example_id,scene_file,file,request=None):
    if example_id:
        if example_id not in SAMPLES or scene_file or file:raise ValueError("Invalid or mixed room sources.")
        raw=(ROOT/"test_results"/"phase_1b"/f"{example_id}_dynamic_result.json").read_bytes()
        photo=(ROOT/"room_test_images"/f"{example_id}.jpeg").read_bytes()
    else:
        if not scene_file or not file:raise ValueError("Original room photo and matching scene required.")
        raw=await scene_file.read(MAX_SCENE+1);photo=await file.read(10*1024*1024+1)
    if len(raw)>MAX_SCENE:raise ValueError("Scene too large.")
    scene=scene_from(raw)
    if not example_id:await run_in_threadpool(require_scene,request,scene)
    image=await run_in_threadpool(validate_and_preprocess_image,photo)
    check_alignment(image,scene)
    if example_id:
        path=ROOT/"test_results"/"phase_3"/f"{example_id}_spatial_result.json"
        if path.is_file():
            try:
                spatial=scene_from(path.read_bytes())
                if (scene.image_sha256,scene.image_width,scene.image_height)==(spatial.image_sha256,spatial.image_width,spatial.image_height):
                    by_id={o.id:o for o in spatial.objects}
                    for o in scene.objects:
                        other=by_id.get(o.id)
                        if other and o.bbox==other.bbox and o.category==other.category:
                            o.depth_relative=other.depth_relative
            except (ValueError,OSError,TypeError):
                pass  # no depth claims if matching evidence unavailable
    return scene,photo

def checked(scene,plan_json,confirm=False):
    if len(plan_json)>16000:raise ValueError("Plan too large.")
    plan=Plan.model_validate_json(plan_json)
    if plan.image_sha256!=scene.image_sha256:raise ValueError("Plan belongs to a different room.")
    if confirm and not plan.confirmed:raise ValueError("Confirm the exact highlighted selection first.")
    option,selection,mask,meta=validated_selection(scene,plan.intent,plan.anchor)
    req=requirement(scene,plan.intent,option) if plan.intent.action=="replace" else None
    return plan,option,selection,mask,meta,req

@router.post("/resolve")
async def resolve(request:Request,instruction:str=Form(...),language:str=Form("en"),consent:bool=Form(False),allow_live:bool=Form(False),example_id:str|None=Form(None),scene_file:UploadFile|None=File(None),file:UploadFile|None=File(None)):
    owner(request)
    try:
        if not 1<=len(instruction.strip())<=2000 or language not in LANGUAGE_NAMES:raise ValueError("Invalid instruction or language.")
        scene,_=await source(example_id,scene_file,file)
        entries=await run_in_threadpool(editor_index,scene)
        s=request.app.state
        intent,provider,requests=await resolve_intent(s.settings,s.cache,s.quota_ledger,instruction,language,entries["objects"],consent,allow_live)
        options,message=await run_in_threadpool(candidates,scene,intent)
        return {"intent":intent.model_dump(),"options":options,"message":message,"source":provider,"requests":requests,"image_sha256":scene.image_sha256}
    except (DesignUnavailable,ValueError,OSError,TypeError) as exc:raise HTTPException(409,str(exc)[:300]) from exc

@router.post("/preview")
async def preview(request:Request,plan_json:str=Form(...),example_id:str|None=Form(None),scene_file:UploadFile|None=File(None),file:UploadFile|None=File(None)):
    owner(request)
    try:
        scene,_=await source(example_id,scene_file,file)
        plan,option,selection,mask,meta,req=await run_in_threadpool(checked,scene,plan_json)
        return {"option":option,"mask_png":encode_png(Image.fromarray(mask.astype(np.uint8)*255)),"meta":meta,"requirement":req.model_dump() if req else None}
    except (ValueError,OSError,TypeError) as exc:raise HTTPException(400,str(exc)[:300]) from exc

@router.post("/search")
async def search(request:Request,plan_json:str=Form(...),allow_live:bool=Form(False),example_id:str|None=Form(None),scene_file:UploadFile|None=File(None),file:UploadFile|None=File(None)):
    owner(request)
    try:
        scene,_=await source(example_id,scene_file,file)
        _,_,_,_,_,req=await run_in_threadpool(checked,scene,plan_json,True)
        if req is None:raise ValueError("No product search needed for removal.")
        result=await catalog(request).search(req,allow_live)
        result["products"]=[p for p in result["products"] if eligible_product(req,p)]
        return result
    except (ValueError,OSError,TypeError,CatalogError) as exc:raise HTTPException(409,str(exc)[:300]) from exc

def quality_gate(prepared,result,raise_on_fail=True):
    """Raw model output only. Measure non-selected drift; not semantic proof."""
    base,mask,*_=prepared
    with Image.open(io.BytesIO(base64.b64decode(result["output_base64"],validate=True))) as im:
        if raise_on_fail and (abs(im.width-base.width)>=16 or abs(im.height-base.height)>=16):
            raise ValueError("Model changed room dimensions. Output rejected; no retry.")
        cmp_im=im.convert("RGB")
        if cmp_im.size!=base.size:
            cmp_im=cmp_im.resize(base.size,Image.Resampling.BILINEAR)
        diff=np.abs(np.asarray(cmp_im,dtype=np.int16)-np.asarray(base,dtype=np.int16))
    selected=np.asarray(mask)>0
    outside=diff[~selected]; inside=diff[selected]
    mae=float(outside.mean());drift=float((outside.max(axis=1)>25).mean());edit=float((inside.max(axis=1)>25).mean())
    if raise_on_fail and (mae>4 or drift>.04 or edit<.08):
        raise ValueError(f"Model output failed preservation/edit check (outside mean error {mae:.1f}, significant drift {drift:.1%}, target change {edit:.1%}). No output accepted or automatic retry.")
    result["voice_quality"]={"outside_mean_error":mae,"outside_significant_drift":drift,"target_change_fraction":edit,"visual_review_required":True}
    return result

@router.post("/render")
async def render(request:Request,plan_json:str=Form(...),asin:str|None=Form(None),allow_live:bool=Form(False),consent:bool=Form(False),example_id:str|None=Form(None),scene_file:UploadFile|None=File(None),file:UploadFile|None=File(None)):
    owner(request)
    try:
        scene,photo=await source(example_id,scene_file,file)
        plan,opt,selection,_,_,req=await run_in_threadpool(checked,scene,plan_json,True)
        product=None;listing=None
        s=request.app.state
        if req:
            if not asin:raise ValueError("Choose an actual eligible Amazon product first.")
            cat=catalog(request);p=cat.select(req,asin)
            if not eligible_product(req,p.model_dump()):raise ValueError("Amazon product does not match the requested replacement.")
            enabled=cat.s.roomiq_catalog_image_fetch and allow_live and consent and live_guard(s.settings)
            product=await product_image(cat.cache,p.image_url,enabled)
            listing={"asin":p.asin,"title":p.title,"price_inr":p.price_inr,"url":p.url}
        elif asin:raise ValueError("Removal cannot include a replacement product.")
        prepared=await run_in_threadpool(lambda:prepare(scene,photo,selection,product,replacement_group=True,target_location=opt["location"]+f"; anchor bounding box {opt['bbox']} in {scene.image_width} by {scene.image_height} pixels"))
        result=await render_flux(s.settings,s.cache,s.quota_ledger,prepared,selection.seed,allow_live,consent)
        result=await run_in_threadpool(quality_gate,prepared,result,False)
        result["product"]=listing
        return result
    except (ValueError,OSError,TypeError,CatalogError,FluxUnavailable) as exc:raise HTTPException(409,str(exc)[:300]) from exc
    except FluxFailure as exc:raise HTTPException(502,str(exc)) from exc

# Conversation endpoints keep state server-side in a bounded, owner- and room-scoped session.
from app.voice.dialogue import get_session, advance, local_turn, quick_replies, has_details, localize_question
from app.voice.intent_service import DialogueIntent
from app.voice import dialogue_archive
from app.voice.service import VoiceError

def chat_payload(state,scene,requests=0,result=None):
    preview=None
    if state.anchor and state.intent and not state.blocked:
        try:
            opt,_,mask,meta=validated_selection(scene,state.intent,state.anchor)
            req=None
            if state.intent.action=="replace" and state.intent.replacement and state.intent.replacement!="lamp" and state.style_known and state.detail_known and state.budget_known:
                try:req=requirement(scene,state.intent,opt)
                except ValueError:pass
            preview={"option":opt,"mask_png":encode_png(Image.fromarray(mask.astype(np.uint8)*255)),"meta":meta,"requirement":req.model_dump() if req else None}
        except ValueError:pass
    return {"session_id":state.id,"revision":state.revision,"stage":"clarification" if state.blocked else state.stage,
            "message":state.question,"messages":state.messages,"options":state.options,"anchor":state.anchor,"preview":preview,
            "intent":state.intent.model_dump() if state.intent else None,"style_known":state.style_known,"detail_known":state.detail_known,
            "budget_known":state.budget_known,"quick_replies":quick_replies(state) if not state.blocked else [],
            "products":state.products,"selected_product":state.selected_product,"requests":requests,"result":result}

@router.post("/chat")
async def chat(request:Request,session_id:str=Form(""),revision:int=Form(0),event:str=Form("message"),text:str=Form(""),
               language:str=Form("en"),allow_live:bool=Form(False),consent:bool=Form(False),archive_consent:bool=Form(False),
               example_id:str|None=Form(None),scene_file:UploadFile|None=File(None),file:UploadFile|None=File(None)):
    from app.voice.dialogue import translated_terms
    import time
    uid=owner(request)
    try:
        if len(text)>2000 or len(session_id)>64 or language not in LANGUAGE_NAMES:raise ValueError("Invalid chat input.")
        if event not in {"start","message","target","search","product","render","save","restore"}:raise ValueError("Invalid chat event.")
        scene,photo=await source(example_id,scene_file,file)
        state=get_session(request.app,uid,scene,session_id,revision)
        async with state.lock:
            if state.revision!=revision:raise ValueError("Stale conversation revision.")
            state.touched=time.monotonic()
            requests=0;result=None;checkpoint_id=None;text=text.strip()
            if event=="start":
                if session_id:raise ValueError("Start a new conversation without a session ID.")
                state.tell(state.question)
            elif event=="save":
                if not session_id:raise ValueError("Start a conversation before saving.")
                checkpoint_id=await dialogue_archive.save(request.app.state.settings,state,archive_consent)
                state.tell("Checkpoint saved to your verified private AWS table. Keep its ID to resume later.")
            elif event=="restore":
                if session_id:raise ValueError("Start a new chat before restoring a checkpoint.")
                saved=await dialogue_archive.load(request.app.state.settings,uid,text,state.room_key,archive_consent)
                state.intent=saved["intent"];state.anchor=saved["anchor"];state.style_known=saved["style_known"]
                state.budget_known=saved["budget_known"];state.detail_known=saved["detail_known"];state.blocked=saved["blocked"]
                state.messages=saved["messages"];state.forget_products()
                msg=await run_in_threadpool(advance,state,scene)
                state.tell("Checkpoint restored. "+("Please clarify the unresolved answer. " if state.blocked else "")+msg)
            elif event=="message":
                if not text:raise ValueError("Type or speak a reply.")
                state.say(text)
                t=translated_terms(text)
                if not state.blocked and state.stage=="review" and t in {"yes","confirm","yes search","confirm search","search","confirm removal","yes remove","remove it"}:
                    event="search" if state.intent.action=="replace" else "render"
                elif not state.blocked and state.stage=="product_review" and t in {"yes","confirm","yes render","confirm render","render","generate","yes replace"}:
                    event="render"
                elif not state.blocked and state.stage in {"products","product_review"} and (t=="cheapest" or t=="cheapest one" or t.isdigit() or (t.startswith("option ") and t[7:].isdigit())):
                    if state.products:
                        idx=min(range(len(state.products)),key=lambda k:state.products[k]["price_inr"]) if t.startswith("cheapest") else int(t.split()[-1])-1
                        if 0<=idx<len(state.products):event="product";text=state.products[idx]["asin"]
                        else:state.tell("That product number is not in the displayed results.");event="noop"
                    else:state.tell("No products are available. Refine the search.");event="noop"
                else:
                    # Any unrecognized correction blocks stale search/render until clarified.
                    state.forget_products()
                    entries=(await run_in_threadpool(editor_index,scene))["objects"]
                    understood=local_turn(state,text,entries)
                    if not understood:
                        prior={"intent":state.intent.model_dump() if state.intent else None,"stage":state.stage,
                               "budget_explicit":state.budget_known,"preferences_explicit":state.style_known,
                               "details_explicit":state.detail_known,"last_question":state.question}
                        s=request.app.state
                        try:
                            parsed,_,requests=await resolve_intent(s.settings,s.cache,s.quota_ledger,text,language,entries,consent,allow_live,dialogue=prior)
                        except (DesignUnavailable,ValueError) as exc:
                            state.blocked=True;state.tell(str(exc)[:250]+" Please rephrase or use the suggested choices.");parsed=None
                        if parsed is not None and parsed.action!="clarify" and isinstance(parsed,DialogueIntent):
                            old=state.intent
                            new=Intent.model_validate(parsed.model_dump(exclude={"budget_explicit","preferences_explicit","details_explicit"}))
                            # A changed target or positioning requires fresh grounding.
                            target_fields=("target","horizontal","vertical","corner","relation","reference","scope")
                            if old is None or any(getattr(old,k)!=getattr(new,k) for k in target_fields):state.anchor=""
                            state.intent=new;state.style_known=parsed.preferences_explicit
                            state.detail_known=parsed.details_explicit or has_details(new.attributes)
                            state.budget_known=parsed.budget_explicit;understood=True
                        elif parsed is not None:
                            state.blocked=True;state.tell(parsed.question or "I didn't understand that answer. Please clarify.")
                    if understood:
                        state.blocked=False;state.tell(localize_question(state,await run_in_threadpool(advance,state,scene),language))
            if event=="target":
                if state.blocked or state.intent is None or text not in {x["id"] for x in state.options}:raise ValueError("Choose a current matching object.")
                state.anchor=text;state.forget_products()
                state.say("Selected the highlighted object.");state.tell(localize_question(state,await run_in_threadpool(advance,state,scene),language))
            elif event=="search":
                if state.blocked or state.stage!="review" or state.intent.action!="replace":raise ValueError("Resolve all questions and confirm the edit plan before searching.")
                plan=Plan(intent=state.intent,anchor=state.anchor,image_sha256=scene.image_sha256,confirmed=True)
                _,_,_,_,_,req=await run_in_threadpool(checked,scene,plan.model_dump_json(),True)
                state.forget_products()
                data=await catalog(request).search(req,allow_live and consent)
                state.products=[p for p in data["products"] if p.get("price_inr",float("inf"))<=req.maximum_budget_inr and eligible_product(req,p)]
                state.approved=True;state.stage="products"
                if state.products:
                    state.tell(f"I found {len(state.products)} matching Amazon listings. Choose one, say its number, or ask for a different style or budget. Prices and dimensions must be verified on Amazon.")
                else:
                    state.tell("No matching listings. Tell me another color, style, type or maximum budget; I won't substitute a different product.")
                requests=data.get("requests",0)
            elif event=="product":
                if state.blocked or not state.approved or state.stage not in {"products","product_review"}:raise ValueError("Confirm the search and choose a displayed product.")
                p=next((p for p in state.products if p["asin"]==text),None)
                if p is None:raise ValueError("That product was not in the current search results.")
                state.selected_product=p["asin"];state.stage="product_review"
                state.tell(f"Selected: {p['title']} — ₹{p['price_inr']:,.0f}. Shall I replace the highlighted object with this exact listing? Confirm to render.")
            elif event=="render":
                if state.blocked or state.intent is None:raise ValueError("Clarify the edit first.")
                if state.intent.action=="replace":
                    if state.stage!="product_review" or not state.approved or not state.selected_product or state.selected_product not in {p["asin"] for p in state.products}:raise ValueError("Choose and confirm an eligible Amazon product first.")
                elif state.stage!="review":raise ValueError("Confirm the removal plan first.")
                plan=Plan(intent=state.intent,anchor=state.anchor,image_sha256=scene.image_sha256,confirmed=True)
                # Reuse the existing checked renderer. The upload streams were already consumed by source().
                if file:await file.seek(0)
                if scene_file:await scene_file.seek(0)
                result=await render(request,plan.model_dump_json(),state.selected_product or None,allow_live and consent,consent,example_id,scene_file,file)
                state.stage="done";state.approved=False
                state.tell("The image passed automated preservation checks. Review the result; you can refine the replacement or start another edit.")
            state.revision+=1
            payload=await run_in_threadpool(chat_payload,state,scene,requests,result)
            payload["checkpoint_id"]=checkpoint_id
            payload["archive_available"]=dialogue_archive.configured(request.app.state.settings)
            return payload
    except VoiceError as exc:raise HTTPException(exc.status,str(exc)) from exc
    except (DesignUnavailable,ValueError,OSError,TypeError,CatalogError,FluxUnavailable) as exc:raise HTTPException(409,str(exc)[:300]) from exc
