"""RoomIQ natural conversation API. Execution is never delegated to the LLM."""
import base64
import hashlib
import io
import json
import math
import re
import time
import secrets
import numpy as np
from PIL import Image, ImageFilter, ImageChops
from fastapi import APIRouter, Request, Form, File, UploadFile, HTTPException
from starlette.concurrency import run_in_threadpool
from app.api.voice_routes import owner
from app.api.voice_edit_routes import source, quality_gate
from app.api.shopping_routes import catalog
from app.shopping.catalog import CatalogError
from app.shopping.preview import product_image, decode_image
from app.editor.flux import prepare, render_flux, live_guard, fit, png, FluxFailure, FluxUnavailable
from app.editor.removal import RemovalSelection, encode_png
from app.voice.design_agent import Decision, Edit, evidence, session, decide, check_edits, req_for, product_ok, pending_approval, explicit_approval, approval_changes_plan
from app.voice.dialogue_archive import configured, partition
from app.voice.service import VoiceError, aws_client, reserve
from app.reasoning.design_intent import LOCK, DesignUnavailable, digest
from app.schemas.languages import LANGUAGE_NAMES
from app.core.quota import QuotaExhaustedError

router=APIRouter(prefix="/voice/designer",tags=["conversational-designer"])

def apply_decision(st,d,scene,entries):
    st.suggestions=[s[:180] for s in d.suggestions if s.strip()]
    known={e["id"]:e for e in entries}
    st.keep_ids.update(x for x in d.keep_ids if x in known)
    if d.memory:st.memory=d.memory
    st.candidates=[x for x in dict.fromkeys(d.candidates) if x in known and known[x]["status"]!="protected" and known[x]["confidence"]>=.45]
    if d.action in {"choose","compare"} and any(e.target_id in st.keep_ids for e in st.edits):
        raise ValueError("A selected object is now locked; revise the plan before choosing products.")
    if d.action=="choose":
        select(st,d.choose_target,d.choose_asin)
        p=next(p for p in st.products[d.choose_target] if p["asin"]==d.choose_asin)
        st.tell("assistant",f"Selected {p['title']} — ₹{p['price_inr']:,.0f}. "+("Review all selected products and confirm rendering." if st.stage=="product_review" else "Choose the remaining product."))
        return
    if d.action=="compare":
        if st.stage not in {"products","product_review"} or not st.products:
            raise ValueError("Search and review actual listings before comparing.")
        st.chosen={};st.stage="products"
        st.tell("assistant",d.reply)
        return
    # Discussion/clarification blocks old approvals; no stale plan can be executed.
    if d.action=="discuss":
        st.invalidate()
        st.tell("assistant",d.reply)
        return
    st.invalidate()
    groups=check_edits(scene,entries,d.edits,d.total_budget,d.ready and not st.candidates)
    if any(st.keep_ids.intersection(g[1].selected_ids) for g in groups):
        raise ValueError("The proposed change touches an object you asked me to keep. I will preserve it.")
    st.edits=d.edits;st.total_budget=d.total_budget;st.render_attempts=0
    st.ready=d.ready and bool(d.edits) and not st.candidates
    st.stage="review" if st.ready else "discuss"
    suffix=""
    if st.ready:
        suffix="\n\nReview the highlighted plan. "+("Shall I search Amazon for these products?" if any(e.action=="replace" for e in st.edits) else "Shall I remove these selected objects and render the room?")
    st.tell("assistant",d.reply+suffix)

def select(st,target,asin):
    if st.stage not in {"products","product_review"} or not st.ready:
        raise ValueError("Approve the plan and search before selecting a product.")
    if asin not in {p["asin"] for p in st.products.get(target,[])}:
        raise ValueError("Choose a listing from the current results for that object.")
    st.chosen[target]=asin
    needed={e.target_id for e in st.edits if e.action=="replace"}
    st.stage="product_review" if needed<=st.chosen.keys() else "products"

def payload(st,scene,entries,requests=0,checkpoint=None,archive_available=False):
    mask=None; summaries=[]
    try:
        groups=check_edits(scene,entries,st.edits,st.total_budget,False)
        if groups:
            mask=encode_png(Image.fromarray(np.logical_or.reduce([g[2] for g in groups]).astype(np.uint8)*255))
        for e,(a,g,_,m) in zip(st.edits,groups):
            summaries.append({**e.model_dump(),"label":a["category"],"bbox":a["bbox"],"selected_ids":g.selected_ids,"coverage":m["coverage"]})
    except ValueError:pass
    options=[{k:e[k] for k in ("id","category","bbox")} for e in entries if e["id"] in st.candidates]
    return {"session_id":st.id,"revision":st.revision,"stage":st.stage,"messages":st.messages,
            "message":st.messages[-1]["text"] if st.messages else "",
            "edits":summaries,"total_budget":st.total_budget,"keep_ids":sorted(st.keep_ids),"mask_png":mask,"options":options,
            "suggestions":st.suggestions,"products":st.products,"chosen":st.chosen,"result":st.result,
            "requests":requests,"checkpoint_id":checkpoint,"archive_available":archive_available}

async def search_plan(request,st,scene,entries,live):
    if st.stage!="review" or not st.ready:raise ValueError("Agree on the proposed edit plan before searching.")
    groups=check_edits(scene,entries,st.edits,st.total_budget,True)
    if any(st.keep_ids.intersection(g[1].selected_ids) for g in groups):raise ValueError("The plan touches an object you asked to keep.")
    needed=[e for e in st.edits if e.action=="replace"]
    if not needed:raise ValueError("Removal does not require Amazon search.")
    found={}; requests=0;cat=catalog(request)
    for e in needed:
        d=await cat.search(req_for(e),live)
        found[e.target_id]=[p for p in d["products"] if product_ok(e,p)][:5]
        requests+=d.get("requests",0)
    st.products=found;st.chosen={};st.stage="products"
    count=sum(len(v) for v in found.values())
    st.tell("assistant",f"I found {count} eligible Amazon listings across {len(needed)} requested products. Compare them below. Choose one for each object, or tell me how to refine the search. If a group is empty, we can revise its requirements. Prices are snapshots and fit is unverified.")
    return requests

def prepare_batch(scene,photo,groups,edits,products):
    """Up to four reference images: original, union mask, two catalog photos."""
    ids=[i for _,g,_,_ in groups for i in g.selected_ids]
    selection=RemovalSelection(image_sha256=scene.image_sha256,selected_ids=ids,confirmed_ids=ids)
    if len(edits)==1:
        a,g,_,_=groups[0]
        b=a["bbox"]
        return prepare(scene,photo,g,products.get(edits[0].target_id),replacement_group=True,
                       target_location=f"{a['category']} at {b} in {scene.image_width}x{scene.image_height} photograph"),selection
    base,mask,refs,_,_,_,meta=prepare(scene,photo,selection)
    instructions=[]
    for e,(a,g,_,_) in zip(edits,groups):
        b=a["bbox"]; loc=f"{a['category']} at normalized box "+str([round(b[k]/(scene.image_width if k.startswith("x") else scene.image_height),3) for k in ("x_min","y_min","x_max","y_max")])
        if e.action=="remove":instructions.append(f"Remove only {loc} and reconstruct revealed surroundings.")
        else:
            raw=decode_image(products[e.target_id]);prod=Image.new("RGB",raw.size,"white");prod.paste(raw,mask=raw.getchannel("A"))
            n=len(refs);refs.append(png(fit(prod,Image.Resampling.LANCZOS)))
            instructions.append(f"Replace only {loc} with exact product shown in reference image {n}, matching design, material and color. Preserve perspective.")
    prompt="Edit image 0, the entire room. Image 1 marks all permitted edit areas in white. Black areas must remain unchanged. "+" ".join(instructions)+" Preserve every unselected object, architecture, camera, framing, dimensions, exposure and color. Output only the entire edited room, no annotations."
    if len(refs)>4:raise ValueError("Too many references.")
    key=digest(["designer-batch-v1",scene.image_sha256,prompt,[hashlib.sha256(x).hexdigest() for x in refs]])
    estimate=math.ceil(len(refs)*5.37+math.ceil(base.width/512)*math.ceil(base.height/512)*26.05)
    return (base,mask,refs,prompt,key,estimate,meta),selection

def finalize_preview(prepared,result):
    """Keep source pixels outside the selection and reject unusable generations."""
    base,mask,*_=prepared
    raw=base64.b64decode(result["output_base64"],validate=True)
    with Image.open(io.BytesIO(raw)) as image:
        if abs((image.width/image.height)/(base.width/base.height)-1)>.04:
            raise FluxFailure("The preview changed the room framing. Try again.")
        generated=image.convert("RGB").resize(base.size,Image.Resampling.LANCZOS)
    selected=np.asarray(mask)>0
    difference=np.abs(np.asarray(generated,dtype=np.int16)-np.asarray(base,dtype=np.int16))
    if not selected.any() or float((difference[selected].max(axis=1)>25).mean())<.08:
        raise FluxFailure("The preview did not change the selected object enough. Try again.")
    outside=difference[~selected]
    outside_mae=float(outside.mean())
    outside_drift=float((outside.max(axis=1)>25).mean())
    # A full-frame removal is often more natural because reconstructed background
    # must extend continuously behind a removed object. Accept a coherent preview
    # with bounded differences and disclose those differences to the user.
    seamless_removal=len(prepared[2])==2 and outside_mae<=25 and outside_drift<=.40
    if seamless_removal:
        output=generated
    else:
        alpha=ImageChops.multiply(mask,mask.filter(ImageFilter.GaussianBlur(2.5)))
        output=Image.composite(generated,base,alpha)
    output_diff=np.abs(np.asarray(output,dtype=np.int16)-np.asarray(base,dtype=np.int16))
    outside_result=output_diff[~selected]
    changed=float(np.any(outside_result>0,axis=1).mean())
    return {**result,"output_base64":base64.b64encode(png(output)).decode(),
            "output_mime":"image/png","output_dimensions":list(base.size),
            "original_dimensions":list(base.size),"dimensions_match_original":True,
            "strict_preservation_pass":changed==0,
            "outside_mask_changed_fraction":changed,
            "outside_mask_mean_absolute_rgb_error":float(outside_result.mean()),
            "notes":["AI-generated room preview. Nearby background and details may vary; review appearance and physical fit."]}



async def render_plan(request,st,scene,photo,entries,live,consent):
    if not st.ready or st.stage not in {"review","product_review"}:raise ValueError("Confirm the current plan and choose all replacement products first.")
    groups=check_edits(scene,entries,st.edits,st.total_budget,True)
    if any(st.keep_ids.intersection(g[1].selected_ids) for g in groups):raise ValueError("The plan touches an object you asked to keep.")
    needed=[e for e in st.edits if e.action=="replace"]
    if needed and (st.stage!="product_review" or any(e.target_id not in st.chosen for e in needed)):
        raise ValueError("Choose one actual listing for every replacement.")
    s=request.app.state;images={};listings=[]
    if needed:
        cat=catalog(request)
        for e in needed:
            asin=st.chosen[e.target_id]
            old=next((x for x in st.products.get(e.target_id,[]) if x["asin"]==asin),None)
            try:
                p=cat.select(req_for(e),asin)
            except CatalogError:
                st.products={};st.chosen={};st.stage="review"
                raise ValueError("The listing has expired. Find matching products again.")
            if old is None or p.price_inr!=old["price_inr"] or p.title!=old["title"] or p.image_url!=old["image_url"] or not product_ok(e,p.model_dump()):
                st.products={};st.chosen={};st.stage="review"
                raise ValueError("A listing changed. Find matching products again.")
            images[e.target_id]=await product_image(cat.cache,p.image_url,live and consent and cat.s.roomiq_catalog_image_fetch and live_guard(s.settings))
            listings.append({"target_id":e.target_id,"asin":p.asin,"title":p.title,"price_inr":p.price_inr,"url":p.url})
    if st.total_budget is not None and sum(p["price_inr"] for p in listings)>st.total_budget:raise ValueError("Selected products exceed total budget.")
    prepared,selection=await run_in_threadpool(prepare_batch,scene,photo,groups,st.edits,images)
    seed=selection.seed
    if st.render_attempts:
        seed=secrets.randbelow(2**31-1)
        prepared=(*prepared[:4],digest([prepared[4],seed]),*prepared[5:])
    st.render_attempts+=1
    result=await render_flux(s.settings,s.cache,s.quota_ledger,prepared,seed,live,consent)
    result=await run_in_threadpool(finalize_preview,prepared,result)
    result["products"]=listings;st.result=result;st.stage="done";st.ready=False
    st.tell("assistant","Your redesigned room is ready for visual review. Review the selected area and product appearance. Physical fit is unverified. Would you like to continue changing objects in this edited image, or start a new chat?")

async def checkpoint(s,st,consent,restore_id=None):
    if not consent or not configured(s):raise VoiceError("Explicit consent and verified private DynamoDB configuration required.",403)
    async with LOCK:
        reserve(s,"history" if restore_id else "archive",s.roomiq_voice_archive_limit)
        try:
            db=aws_client("dynamodb",s)
            if restore_id:
                if not re.fullmatch(r"[a-f0-9]{32}",restore_id):raise VoiceError("Invalid checkpoint ID.",400)
                item=db.get_item(TableName=s.aws_voice_table,Key={"pk":{"S":partition(st.owner)},"sk":{"S":"AGENT#"+restore_id}}).get("Item")
                if not item or int(item["expires_at"]["N"])<=time.time():raise VoiceError("Checkpoint expired or unavailable.",404)
                saved=json.loads(item["snapshot"]["S"])
                if saved["room_key"]!=st.room_key:raise VoiceError("Checkpoint belongs to another room.",409)
                st.edits=[Edit.model_validate(e) for e in saved["edits"]];st.total_budget=saved["total_budget"];st.messages=saved["messages"];st.memory=saved.get("memory","");st.keep_ids=set(saved.get("keep_ids",[]))
                st.invalidate();st.tell("assistant","I've restored your previous conversation. Tell me what to continue or approve a new plan.")
            else:
                raw=json.dumps({"room_key":st.room_key,"edits":[e.model_dump() for e in st.edits],"total_budget":st.total_budget,"memory":st.memory,"keep_ids":sorted(st.keep_ids),"messages":st.messages[-12:]},ensure_ascii=False)
                if len(raw.encode())>64000:raise VoiceError("Checkpoint too large.",400)
                db.put_item(TableName=s.aws_voice_table,Item={"pk":{"S":partition(st.owner)},"sk":{"S":"AGENT#"+st.id},"snapshot":{"S":raw},"expires_at":{"N":str(int(time.time())+7*86400)}})
                return st.id
        except VoiceError:raise
        except Exception as exc:raise VoiceError("Private checkpoint operation failed; no retry.",502) from exc

@router.post("/continue")
async def continue_designer(request:Request,session_id:str=Form(...),revision:int=Form(...),
                            scene_file:UploadFile=File(...),file:UploadFile=File(...),language:str=Form("en")):
    """Bind a completed conversation to its exact rendered photo and fresh detections."""
    uid=owner(request)
    try:
        if language not in LANGUAGE_NAMES:raise ValueError("Invalid language.")
        st=getattr(request.app.state,"design_agent_sessions",{}).get(session_id)
        if not st or st.owner!=uid:
            raise ValueError("Conversation expired or unavailable. Start a new chat.")
        async with st.lock:
            if st.revision!=revision or st.stage!="done" or not st.result or time.monotonic()-st.touched>3600:
                raise ValueError("Continue requires the current completed edit and conversation.")
            scene,photo=await source(None,scene_file,file,request)
            expected=base64.b64decode(st.result["output_base64"],validate=True)
            if hashlib.sha256(photo).digest()!=hashlib.sha256(expected).digest():
                raise ValueError("Use the exact completed room image, not the original or another photo.")
            entries,_=await run_in_threadpool(evidence,scene)
            if not entries:
                raise ValueError("No objects were detected in the edited image. The previous result is preserved.")
            # IDs are specific to the previous segmentation. Never reuse old masks or
            # product approvals on the new image, even if the detector reuses an ID.
            completed=", ".join(f"{e.action} {e.category or e.target_id}" for e in st.edits)
            note="The user accepted the edited image as the new starting point. Preserve its changes unless requested otherwise. Old object IDs and approvals are no longer valid."
            if completed:note+=" Completed changes: "+completed+"."
            if st.keep_ids:note+=" Re-identify earlier keep requests using the fresh inventory; ask if uncertain."
            st.memory=(st.memory+" "+note).strip()[-1200:]
            st.room_key=digest([scene.image_sha256,scene.model_dump(mode="json")])
            st.edits=[];st.total_budget=None;st.keep_ids.clear();st.candidates=[];st.suggestions=[];st.render_attempts=0
            st.invalidate()
            st.touched=time.monotonic();st.revision+=1
            st.tell("assistant","மாற்றியமைக்கப்பட்ட அறையிலிருந்து தொடர்கிறேன். முந்தைய மாற்றங்கள் இந்தப் படத்தில் உள்ளன. அடுத்து எதை மாற்ற விரும்புகிறீர்கள்?" if language=="ta" else "I'm continuing with your edited room. The earlier changes are in this photograph. What would you like to change next?")
            return await run_in_threadpool(payload,st,scene,entries,0,None,configured(request.app.state.settings))
    except (ValueError,OSError,TypeError,KeyError) as exc:
        raise HTTPException(409,str(exc)[:300]) from exc

@router.post("/chat")
async def chat(request:Request,session_id:str=Form(""),revision:int=Form(0),event:str=Form("message"),text:str=Form(""),
               language:str=Form("en"),allow_live:bool=Form(False),consent:bool=Form(False),archive_consent:bool=Form(False),
               example_id:str|None=Form(None),scene_file:UploadFile|None=File(None),file:UploadFile|None=File(None),
               studio_preferences:str=Form("{}"),request_id:str=Form("")):
    uid=owner(request)
    try:
        if len(text)>2000 or len(session_id)>64 or language not in LANGUAGE_NAMES or event not in {"message","object","search","product","render","save","restore"}:raise ValueError("Invalid chat input.")
        if request_id and not re.fullmatch(r"[a-f0-9]{32}",request_id):raise ValueError("Invalid request identifier.")
        if request.app.state.settings.roomiq_env in {"production","staging"} and (not consent or event in {"save","restore"}):
            raise HTTPException(400,"Accept AI processing before designing.")
        if len(studio_preferences)>2000:raise ValueError("Preferences are too large.")
        prefs=json.loads(studio_preferences)
        if not isinstance(prefs,dict):raise ValueError("Invalid design preferences.")
        scene,photo=await source(example_id,scene_file,file,request)
        request_digest=digest([event,text,language,allow_live,consent,prefs,revision])
        st=session(request.app,uid,scene,session_id,revision,request_id,request_digest)
        async with st.lock:
            if request_id and st.last_request_id==request_id and st.last_request_digest==request_digest and st.revision==revision+1:
                entries,_=await run_in_threadpool(evidence,scene)
                return await run_in_threadpool(payload,st,scene,entries)
            if st.revision!=revision:raise ValueError("Stale conversation revision. Open the saved room to continue.")
            st.pending_request_id=request_id;st.pending_request_digest=request_digest
            st.touched=time.monotonic();s=request.app.state;requests=0;cp=None
            entries,inv=await run_in_threadpool(evidence,scene)
            if st.stage=="done" and event in {"message","search","product","render"}:
                # Repeated clicks must not discard a completed result or issue another request.
                return await run_in_threadpool(payload,st,scene,entries,0,None,configured(s.settings))
            phase=event
            try:
                if event in {"message","object"}:
                    phase="message"
                    if not text.strip():raise ValueError("Type or speak a reply.")
                    selected=None
                    if event=="object":
                        selected=next((entry for entry in entries if entry["id"]==text and text in st.candidates),None)
                        if not selected:raise ValueError("Choose one of the highlighted objects.")
                        st.tell("user","I mean the selected "+selected["category"]+".")
                    else:
                        st.tell("user",text.strip())
                    ctx=st.context()
                    if selected:ctx["selected_object_id"]=selected["id"]
                    if prefs:
                        ctx["optional_preferences"]={k:v for k,v in prefs.items() if k in {"mode","theme","budget","palette","goal","scope","comfort"}}
                    pending = pending_approval(st)
                    approved = explicit_approval(text, pending) if event == "message" and consent else None
                    if approved:
                        d = Decision(action=approved, reply="Confirmed.")
                    else:
                        d, requests = await decide(s.settings,s.cache,s.quota_ledger,scene,inv,ctx,language,consent,allow_live)
                    if d.action in {"approve_search","approve_render"}:
                        if approval_changes_plan(st, d):
                            st.invalidate()
                            st.tell("assistant", "I need to clarify the changes to your plan before proceeding. What would you like to adjust?")
                        elif d.action != pending:
                            st.tell("assistant", "Please finish reviewing the plan and selecting any required products before continuing.")
                        elif d.action=="approve_search":
                            phase="search"
                            requests+=await search_plan(request,st,scene,entries,allow_live and consent)
                        else:
                            phase="render"
                            await render_plan(request,st,scene,photo,entries,allow_live and consent,consent)
                    else:
                        await run_in_threadpool(apply_decision,st,d,scene,entries)
                elif event=="search":requests=await search_plan(request,st,scene,entries,allow_live and consent)
                elif event=="product":
                    target,asin=text.rsplit("|",1);select(st,target,asin)
                    p=next(p for p in st.products[target] if p["asin"]==asin)
                    st.tell("assistant",f"Selected {p['title']} — ₹{p['price_inr']:,.0f}. "+("All products selected. Review them and confirm rendering." if st.stage=="product_review" else "Choose the remaining product."))
                elif event=="render":await render_plan(request,st,scene,photo,entries,allow_live and consent,consent)
                elif event=="save":cp=await checkpoint(s.settings,st,archive_consent)
                elif event=="restore":
                    if session_id:raise ValueError("Start a new chat before restoring.")
                    await checkpoint(s.settings,st,archive_consent,text)
            except (ValueError,DesignUnavailable,CatalogError,FluxUnavailable,FluxFailure,VoiceError,QuotaExhaustedError) as exc:
                # Keep the user's chat visible; fail closed, no stale approvals or automatic retries.
                if phase=="message":st.invalidate()
                elif phase=="render" and isinstance(exc,ValueError) and (not st.ready or ("Confirm the current plan" in str(exc) or "Choose one actual listing" in str(exc))):
                    st.invalidate()
                detail = str(exc)[:300]
                if s.settings.roomiq_env in {"production","staging"} and (
                    not isinstance(exc, ValueError) or re.search(r"Groq|Gemini|Cloudflare|Roboflow|HTTP|credential|API key|free.tier|quota|verified|provider|SerpApi", detail, re.I)
                ):
                    detail = "Please try again in a moment."
                st.tell("assistant","I couldn't complete that step. "+detail)
            st.revision+=1
            st.last_request_id=request_id;st.last_request_digest=request_digest
            st.pending_request_id="";st.pending_request_digest=""
            return await run_in_threadpool(payload,st,scene,entries,requests,cp,configured(s.settings))
    except (ValueError,OSError,TypeError) as exc:raise HTTPException(409,str(exc)[:300]) from exc
