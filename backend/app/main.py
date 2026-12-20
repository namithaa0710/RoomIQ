"""FastAPI application factory and lifespan initialization for RoomIQ."""

from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit
import re
import asyncio

from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.types import ASGIApp, Scope, Receive, Send

from app import __version__
from app.api.routes import router as system_router
from app.api.studio_routes import router as studio_router, authenticate
from starlette.concurrency import run_in_threadpool
from app.config import Settings, get_settings
from app.core.cache import LocalArtifactCache, cache_owner
from app.core.logging import configure_logging
from app.core.quota import QuotaExhaustedError, QuotaLedger



class UploadLimitMiddleware:
    def __init__(self,app: ASGIApp):
        self.app=app

    async def __call__(self,scope:Scope,receive:Receive,send:Send):
        if scope["type"]!="http":
            await self.app(scope,receive,send)
            return
        size=0
        async def bounded_receive():
            nonlocal size
            message=await receive()
            if message["type"]=="http.request":
                size+=len(message.get("body",b""))
                if size>48*1024*1024:
                    raise HTTPException(413,"The upload is too large.")
            return message
        await self.app(scope,bounded_receive,send)

def create_app(settings_override: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = settings_override or get_settings()
    if settings.roomiq_env != "test":
        settings = settings.model_copy(update={"roomiq_unlimited_usage": True})
    logger = configure_logging(settings.roomiq_log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async def clean_cache():
            while True:
                await run_in_threadpool(app.state.cache.purge_expired_private)
                await asyncio.sleep(3600)
        cleanup=asyncio.create_task(clean_cache())
        logger.info("Starting RoomIQ backend (env=%s)", settings.roomiq_env)
        try:
            yield
        finally:
            cleanup.cancel()
            await asyncio.gather(cleanup,return_exceptions=True)
        logger.info("Shutting down RoomIQ backend")

    app = FastAPI(
        title="RoomIQ API",
        description="Sustainable, Multilingual Agentic AI Interior Designer (Cloud-First)",
        version=__version__,
        lifespan=lifespan,
        docs_url=None if settings.roomiq_env in {"production", "staging"} else "/docs",
        redoc_url=None if settings.roomiq_env in {"production", "staging"} else "/redoc",
        openapi_url=None if settings.roomiq_env in {"production", "staging"} else "/openapi.json",
    )

    app.state.settings = settings
    app.state.logger = logger
    app.state.cache = LocalArtifactCache(settings.roomiq_cache_dir)
    app.state.quota_ledger = QuotaLedger(
        ledger_path=settings.roomiq_quota_ledger_path,
        strict_free_tier_only=settings.roomiq_strict_free_tier_only,
        unlimited_usage=settings.roomiq_unlimited_usage,
    )

    app.add_middleware(UploadLimitMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.roomiq_cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        if request.url.path.startswith("/api/v1/studio/auth/"):
            # Validation responses must never echo a submitted password or OTP.
            return JSONResponse(status_code=400,content={"detail":"Check your account information and try again."})
        return await request_validation_exception_handler(request,exc)

    @app.exception_handler(QuotaExhaustedError)
    async def quota_exhausted_handler(_request: Request, exc: QuotaExhaustedError) -> JSONResponse:
        if settings.roomiq_env in {"production","staging"}:
            return JSONResponse(status_code=429,content={"detail":"The service is busy. Please try again later."})
        return JSONResponse(
            status_code=429,
            content={
                "error": "free_quota_exhausted",
                "provider": exc.provider,
                "message": (
                    f"Free-tier quota for {exc.provider} is exhausted ({exc.reason}). "
                    "RoomIQ will not automatically switch to a paid tier."
                ),
            },
        )

    production=settings.roomiq_env in {"production","staging"}
    public_paths={"/api/v1/health","/api/v1/ready","/api/v1/studio/config","/api/v1/studio/auth/login",
                  "/api/v1/studio/auth/register","/api/v1/studio/auth/verify_otp","/api/v1/studio/auth/resend_otp",
                  "/api/v1/studio/auth/forgot_password","/api/v1/studio/auth/verify_reset","/api/v1/studio/auth/reset_password"}
    studio_paths={"/api/v1/studio/logout","/api/v1/studio/designs","/api/v1/perception/segment",
                  "/api/v1/editor/prepare","/api/v1/editor/examples",
                  "/api/v1/voice/status","/api/v1/voice/transcribe","/api/v1/voice/synthesize",
                  "/api/v1/voice/designer/chat","/api/v1/voice/designer/continue"}

    @app.middleware("http")
    async def studio_identity(request: Request, call_next):
        path=request.url.path
        identity=None
        def error(status,detail):
            return JSONResponse(status_code=status,content={"detail":detail})
        if production and path.startswith("/api/") and request.method!="OPTIONS":
            known=path in public_paths|studio_paths or bool(re.fullmatch(
                r"/api/v1/(?:editor/examples/(?:bed_room|living_room|study_room)|studio/designs/[a-f0-9]{32}(?:/resume)?)",path))
            if not known:
                return error(404,"Not found.")
        if path.startswith("/api/v1/") and request.method!="OPTIONS":
            origin=request.headers.get("origin")
            if production and request.method in {"POST","DELETE","PATCH","PUT"} and origin and origin not in settings.roomiq_cors_origins and urlsplit(origin).netloc!=request.headers.get("host"):
                return error(403,"Untrusted request origin.")
            length=request.headers.get("content-length")
            if length and (not length.isdecimal() or int(length)>48*1024*1024):
                return error(413,"The upload is too large. Choose a smaller image.")
            if path not in public_paths:
                header=request.headers.get("authorization","")
                if header.lower().startswith("bearer "):
                    try:
                        identity=await run_in_threadpool(authenticate,settings,header[7:])
                    except HTTPException as exc:
                        return error(exc.status_code,exc.detail)
                    except Exception:
                        return error(503,"Account service is temporarily unavailable.")
                    if not identity:
                        return error(401,"Session expired. Sign in again.")
                    request.state.authenticated_user_id=identity
                elif production or settings.roomiq_studio_auth=="cognito":
                    return error(401,"Sign in to continue.")
        # Authenticated requests never share private inference or audio caches.
        scoped=cache_owner.set(identity if settings.roomiq_env!="test" else None)
        try:
            response=await call_next(request)
        except Exception as exc:
            logger.error("Unexpected request failure for %s (%s)",path,type(exc).__name__)
            response=error(500,"Something went wrong. Please try again.")
        finally:
            cache_owner.reset(scoped)
        if production:
            response.headers["X-Content-Type-Options"]="nosniff"
            response.headers["X-Frame-Options"]="DENY"
            response.headers["Referrer-Policy"]="strict-origin-when-cross-origin"
            response.headers["Permissions-Policy"]="camera=(self), microphone=(self), geolocation=()"
            response.headers["Content-Security-Policy"]="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https://m.media-amazon.com https://images-na.ssl-images-amazon.com https://images-eu.ssl-images-amazon.com; media-src 'self' data: blob:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
            if path.startswith("/api/"):response.headers["Cache-Control"]="no-store"
        return response

    @app.get("/api/v1/ready",include_in_schema=False)
    def readiness():
        from app.api.studio_routes import mode,email_ready
        if production:
            try:
                mode(settings)
                if not email_ready(settings):raise HTTPException(503,"Email delivery unavailable.")
            except HTTPException:
                return JSONResponse(status_code=503,content={"status":"unavailable"})
            if not (Path(__file__).resolve().parents[2]/"frontend"/"dist"/"index.html").is_file():
                return JSONResponse(status_code=503,content={"status":"unavailable"})
            from app.shopping.catalog import CatalogSettings
            catalog=CatalogSettings()
            providers=settings.configured_providers()
            if not (providers["roboflow"] and (providers["groq"] or providers["gemini"] or providers["cloudflare"]) and providers["cloudflare"] and settings.roomiq_flux_free_tier_verified and catalog.serpapi_api_key and catalog.roomiq_serpapi_free_verified and catalog.roomiq_catalog_image_fetch):
                return JSONResponse(status_code=503,content={"status":"unavailable"})
        return {"status":"ready"}

    app.include_router(studio_router, prefix="/api/v1")
    app.include_router(system_router)
    if settings.roomiq_env in {"production", "staging"}:
        frontend = Path(__file__).resolve().parents[2] / "frontend" / "dist"
        if (frontend / "index.html").is_file():
            app.mount("/", StaticFiles(directory=frontend, html=True), name="studio-ui")
    return app


app = create_app()
