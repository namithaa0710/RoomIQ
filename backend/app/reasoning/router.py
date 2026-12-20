"""Cache-first, consent-aware three-provider router. No implicit paid fallback."""
from app.reasoning.design_intent import GeminiDesignClient, DesignUnavailable, DesignProviderError, compact_scene, verify_previous
from app.reasoning.groq_design import GroqDesignClient
from app.reasoning.cloudflare_design import CloudflareDesignClient


class DesignReasoningRouter:
    def __init__(self, settings, cache, ledger, gemini_http=None, groq_http=None, cloudflare_http=None):
        self.clients = {"gemini": GeminiDesignClient(settings, cache, ledger, gemini_http),
                        "groq": GroqDesignClient(settings, cache, ledger, groq_http),
                        "cloudflare": CloudflareDesignClient(settings, cache, ledger, cloudflare_http)}

    async def plan(self, spatial_raw, req, photo=None):
        _, evidence, key = compact_scene(spatial_raw)
        verify_previous(req, evidence, key)
        if req.provider == "auto":
            order = ["groq", "gemini", "cloudflare"] if req.previous_plan else ["gemini", "groq", "cloudflare"]
        else:
            order = [req.provider]
        consents = {"gemini": req.consent, "groq": req.groq_consent, "cloudflare": req.cloudflare_consent}
        eligible = [name for name in order if consents[name]]
        # Preserve old local locked-budget guard behavior in explicit client calls;
        # API rejects absent provider consent before attempting any provider.
        if not eligible:
            raise DesignUnavailable("Consent to at least one selected provider is required.", "consent")
        errors = []
        # Cache on either eligible route before any new network request.
        for name in eligible:
            try:
                result = await self.clients[name].plan(spatial_raw, req.model_copy(update={"allow_live": False}), photo)
                return result.model_copy(update={"fallback_used": name != order[0]})
            except DesignUnavailable as exc:
                if exc.kind == "invalid":
                    raise
                errors.append(exc)
        if not req.allow_live:
            raise DesignUnavailable("No eligible cached plan. Explicitly authorize live inference.", "cache_miss")
        requests = tokens = 0
        attempted = []
        last = None
        kinds = []
        max_calls = (3 if req.allow_third_live_call else 2) if req.provider == "auto" and req.allow_live_fallback else 1
        for name in eligible:
            if requests >= max_calls:
                break
            try:
                result = await self.clients[name].plan(spatial_raw, req, photo)
                return result.model_copy(update={
                    "requests": requests + result.requests,
                    "tokens": tokens + result.tokens,
                    "attempted_providers": attempted + result.attempted_providers,
                    "fallback_used": name != order[0],
                })
            except DesignUnavailable as exc:
                if exc.kind == "invalid":
                    if requests:
                        raise DesignProviderError("Fallback cache or state invalid; no further calls.", requests,tokens,"invalid",attempted) from exc
                    raise
                last = exc
                kinds.append(exc.kind)
            except DesignProviderError as exc:
                requests += exc.requests
                tokens += exc.tokens
                if exc.requests:
                    attempted.append(name)
                last = exc
                kinds.append(exc.kind)
                if exc.kind not in ("quota", "unavailable"):
                    raise DesignProviderError(str(exc),requests,tokens,exc.kind,attempted) from exc
        kind = "quota" if kinds and all(k == "quota" for k in kinds) else "unavailable"
        message = str(last) if len(eligible) == 1 and last else (
            "No eligible free reasoning route succeeded. Inspect provider status and remaining quotas; no automatic retry."
        )
        if requests:
            raise DesignProviderError(message,requests,tokens,kind,attempted)
        raise DesignUnavailable(message,kind)
