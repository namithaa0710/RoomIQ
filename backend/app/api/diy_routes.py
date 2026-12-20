"""Optional DIY API. No client-supplied identity accepted."""
from fastapi import APIRouter,Request,UploadFile,File,Form,HTTPException
from starlette.concurrency import run_in_threadpool
from app.diy.models import DIYRequest,CompletedDIY,DIYResponse
from app.diy.history import history_for,HistoryError,idea_key
from app.diy.service import DIYService
from app.reasoning.design_intent import MAX_SPATIAL_BYTES,DesignUnavailable,DesignProviderError

router=APIRouter(tags=["diy"])

def owner(request):
    s=request.app.state.settings
    identity=getattr(request.state,"authenticated_user_id",None)
    if isinstance(identity,str) and identity.strip() and len(identity)<=256:return identity
    if s.roomiq_env in ("development","test") and s.roomiq_diy_store=="sqlite" and request.client and request.client.host in ("127.0.0.1","::1","testclient"):
        return "local-single-user"
    raise HTTPException(401,"Authenticated user required.")

def context(request):
    uid=owner(request)
    try:return uid,history_for(request.app.state.settings)
    except Exception as exc:raise HTTPException(503,"DIY history unavailable.") from exc

@router.get("/diy/history")
def history(request:Request):
    uid,store=context(request)
    try:return {"completed":[{"id":idea_key(r.idea),**r.model_dump(mode="json")} for r in store.list(uid)]}
    except Exception as exc:raise HTTPException(503,"DIY history unavailable.") from exc

@router.post("/diy/complete")
def complete(request:Request,record:CompletedDIY):
    uid,store=context(request)
    try:return {"id":idea_key(record.idea),"created":store.complete(uid,record)}
    except Exception as exc:raise HTTPException(409 if isinstance(exc,HistoryError) else 503,"DIY history write failed.") from exc

@router.post("/diy/generate",response_model=DIYResponse)
async def generate(request:Request,spatial_file:UploadFile=File(...),request_json:str=Form(...)):
    uid,store=await run_in_threadpool(context,request)
    try:
        if len(request_json)>16000:raise ValueError("Request too large.")
        req=DIYRequest.model_validate_json(request_json)
        raw=await spatial_file.read(MAX_SPATIAL_BYTES+1)
        st=request.app.state
        return await DIYService(st.settings,st.cache,st.quota_ledger,store).generate(raw,req,uid)
    except DesignUnavailable as exc:raise HTTPException(429 if exc.kind=="quota" else 409,str(exc)) from exc
    except DesignProviderError as exc:raise HTTPException(429 if exc.kind=="quota" else 502,{"message":str(exc),"requests":exc.requests,"tokens":exc.tokens}) from exc
    except ValueError as exc:raise HTTPException(400,"Invalid DIY request or generated proposal.") from exc
    except Exception as exc:raise HTTPException(503,"DIY history or service unavailable.") from exc
