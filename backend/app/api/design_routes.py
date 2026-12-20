"""Phase 4 endpoint: no sourcing, only structured design intentions."""
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from app.reasoning.design_intent import DesignUnavailable, DesignProviderError, MAX_SPATIAL_BYTES
from app.schemas.design_intent import DesignRequest, DesignResponse
from app.reasoning.router import DesignReasoningRouter

router=APIRouter(tags=["design"])

@router.post("/design/reason",response_model=DesignResponse)
async def reason(request:Request,spatial_file:UploadFile=File(...),
                 request_json:str=Form(...),file:UploadFile|None=File(None)):
    try:
        if len(request_json)>256_000:raise ValueError("Design request too large.")
        req=DesignRequest.model_validate_json(request_json)
        raw=await spatial_file.read(MAX_SPATIAL_BYTES+1)
        photo=await file.read(10*1024*1024+1) if file is not None else None
        state=request.app.state
        return await DesignReasoningRouter(state.settings,state.cache,state.quota_ledger).plan(raw,req,photo)
    except DesignUnavailable as exc:
        raise HTTPException({"quota":429,"unavailable":503,"invalid":409}.get(exc.kind,409),str(exc)) from exc
    except DesignProviderError as exc:
        raise HTTPException({"quota":429,"unavailable":503}.get(exc.kind,502),{"message":str(exc),"requests":exc.requests,"tokens":exc.tokens,"attempted_providers":exc.attempted_providers}) from exc
    except ValueError as exc:
        # Do not echo user request JSON, image content or arbitrary validation data.
        raise HTTPException(400,"Invalid Phase 3 artifact, photo, request, prior plan or locks.") from exc
