"""Phase 9 endpoints; local cache by default, no hidden live calls."""
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from app.schemas.voice import SpeechSynthesisRequest, SpeechSynthesisResponse, TranscriptionResult
from app.voice.service import VoiceService, VoiceError, MAX_AUDIO, status

router = APIRouter(prefix="/voice", tags=["voice"])


def owner(request):
    # Never trust a user-provided identity header. Public deployment requires authenticated middleware.
    s = request.app.state.settings
    identity = getattr(request.state, "authenticated_user_id", None)
    if isinstance(identity, str) and 0 < len(identity) <= 256 and identity.strip():
        return identity
    origin = request.headers.get("origin")
    if origin and origin not in s.roomiq_cors_origins and origin != str(request.base_url).rstrip("/"):
        raise HTTPException(403, "Untrusted request origin.")
    if s.roomiq_env in {"development", "test"} and request.client and request.client.host in {"127.0.0.1", "::1", "testclient"}:
        return "local-single-user"
    raise HTTPException(401, "Authenticated user required.")


def service(request):
    s = request.app.state
    return VoiceService(s.settings, s.cache, s.quota_ledger)


@router.get("/status")
def voice_status(request: Request):
    return status(request.app.state.settings)


@router.post("/transcribe", response_model=TranscriptionResult)
async def transcribe(request: Request, file: UploadFile = File(...), language: str = Form("auto"),
                     consent: bool = Form(False), allow_live: bool = Form(False)):
    owner(request)
    try:
        return await service(request).transcribe(await file.read(MAX_AUDIO+1), language, consent, allow_live)
    except VoiceError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@router.post("/synthesize", response_model=SpeechSynthesisResponse)
async def synthesize(request: Request, body: SpeechSynthesisRequest):
    owner(request)
    try:
        return await service(request).synthesize(body)
    except VoiceError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@router.post("/archive")
async def archive_entry(request: Request, text: str = Form(...), language: str = Form(...),
                        kind: str = Form("instruction"), consent: bool = Form(False),
                        file: UploadFile | None = File(None)):
    from app.voice.archive import archive
    uid = owner(request)
    try:
        audio = await file.read(MAX_AUDIO+1) if file is not None else None
        return await archive(request.app.state.settings, text, language, kind, audio, consent, owner=uid)
    except VoiceError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@router.post("/history")
async def read_history(request: Request, consent: bool = Form(False)):
    from app.voice.archive import history
    uid = owner(request)
    try:
        return await history(request.app.state.settings, consent, uid)
    except VoiceError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
