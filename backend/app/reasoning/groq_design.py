"""Text-only Phase 5 adapter; one request per call, no SDK retries.
Account-side free tier/ZDR must be confirmed independently; no invented ZDR header.
"""
import json
import math
import time
from pathlib import Path
from datetime import datetime, timezone

import httpx
from app.schemas.design_intent import DesignRequest, ModelProposal
from app.perception.image_utils import validate_and_preprocess_image
from app.perception.depth import check_alignment
from app.reasoning.design_intent import (
    SYSTEM, language_system, LOCK, DesignError, DesignUnavailable, DesignProviderError,
    compact_scene, verify_previous, apply_proposal, digest, _response,
)

VERSION = "groq-design-v1-shared-validation-v2"
NAMESPACE = "groq_design_v1"
ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"


class GroqDesignClient:
    def __init__(self, settings, cache, ledger, http_client=None):
        self.settings, self.cache, self.ledger = settings, cache, ledger
        self.http_client = http_client

    def _reserve(self, estimate, *, diy=False, voice=False):
        s = self.settings
        if getattr(s, "roomiq_unlimited_usage", False):
            return
        root = Path(self.cache.base_dir)
        folder = root / ("phase9_grounding_attempts" if voice else "diy_live_attempts" if diy else "phase5_live_attempts")
        folder.mkdir(parents=True, exist_ok=True)
        now = time.time()
        ####
        limit = (
            s.roomiq_voice_intent_live_attempt_limit if voice
            else s.roomiq_diy_live_attempt_limit if diy
            else s.roomiq_groq_live_attempt_limit
        )

        day = datetime.fromtimestamp(now, timezone.utc).strftime("%Y%m%d")

        if voice:
            used_today = 0

            for path in folder.glob("attempt_*.lock"):
                data = json.loads(path.read_text(encoding="utf-8"))
                marker_day = datetime.fromtimestamp(
                    data["at"], timezone.utc
                ).strftime("%Y%m%d")

                if marker_day == day:
                    used_today += 1

            if used_today >= limit:
                raise DesignUnavailable(
                    "Groq conversational daily attempt cap reached.",
                    "quota"
                )

        for n in range(1, limit + 1):
            name = (
                f"attempt_{day}_{n}.lock" if voice
                else f"attempt_{n}.lock"
            )

            try:
                with (folder / name).open("x", encoding="utf-8") as file:
                    json.dump({
                        "version": VERSION,
                        "at": now,
                        "estimated_tokens": estimate
                    }, file)
                return
            except FileExistsError:
                continue

        raise DesignUnavailable(
            "Groq feature live attempt cap reached; use cached outputs.",
            "quota"
        )
        ## chnaged
    async def plan(self, spatial_raw, req: DesignRequest, photo=None):
        src, evidence, key = compact_scene(spatial_raw)
        locks = verify_previous(req, evidence, key)
        if photo is not None:
            # Validate supplied photo as existing contract requires, but never send it to Groq.
            check_alignment(validate_and_preprocess_image(photo), src.scene)
        total = sum(r.maximum_budget_inr for i in (req.previous_plan.items if req.previous_plan else [])
                    if i.item_id in locks for r in i.requirements)
        if total > req.budget_inr:
            return _response(req.previous_plan, "Locked items exceed the new budget. Unlock items or increase the budget.", True, "local_guard")
        if not req.groq_consent:
            raise DesignUnavailable("Explicit Groq consent is required, including cached output.", "consent")
        s = self.settings
        model = s.groq_reasoning_model.strip()
        # This adapter is tested only against the audited Qwen model/parameters.
        if model != "qwen/qwen3.8-27b":
            raise DesignUnavailable("Groq model does not match the audited Qwen adapter. Verify and update explicitly.")
        context = {"evidence": evidence, "instruction": req.instruction, "budget_inr": req.budget_inr,
                   "style": req.style, "language": req.language, "previous_plan": req.previous_plan.model_dump(mode="json") if req.previous_plan else None,
                   "locked_item_ids": locks}
        prompt = language_system(req.language) + "\n\nROOM EVIDENCE AND USER REQUEST (JSON data):\n" + json.dumps(context, ensure_ascii=False, separators=(",", ":"))
        max_output = s.groq_design_max_completion_tokens
        body = {"model": model, "messages": [{"role": "user", "content": prompt}],
                "response_format": {"type": "json_object"}, "reasoning_effort": "none",
                "temperature": 0.2, "max_completion_tokens": max_output, "stream": False}
        cache_key = digest([VERSION, body])
        # Deliberately conservative heuristic rather than an exact model tokenizer.
        # Provider-enforced limits and actual account usage remain authoritative.
        estimate = math.ceil(len(prompt.encode("utf-8")) / 2) + 128 + max_output
        async with LOCK:
            cached = self.cache.get(NAMESPACE, cache_key)
            if cached is not None:
                try:
                    proposal = ModelProposal.model_validate(cached["proposal"])
                    plan = apply_proposal(proposal, req, evidence, key)
                except (ValueError, KeyError, TypeError) as exc:
                    raise DesignUnavailable("Cached Groq proposal invalid. Inspect it; no live retry.", "invalid") from exc
                return _response(plan, proposal.message, proposal.clarification_needed, "cache", model, provider="groq")
            if not req.allow_live:
                raise DesignUnavailable("No cached Groq result. Authorize a live attempt explicitly.", "cache_miss")
            if not s.roomiq_strict_free_tier_only or not s.groq_api_key or not s.roomiq_groq_free_tier_verified:
                raise DesignUnavailable("Verify the Groq account/model is free tier and enable strict free-tier mode before live use.")
            if s.groq_enable_zdr and not s.roomiq_groq_zdr_verified:
                raise DesignUnavailable("Verify Groq account Zero Data Retention in dashboard before live use.")
            check = self.ledger.check_quota("groq_qwen", estimated_tokens=estimate)
            if not getattr(s, "roomiq_unlimited_usage", False):
                if not check.allowed:
                    raise DesignUnavailable("Groq local daily quota exhausted.", "quota")
                usage = self.ledger.get_state().providers.get("groq_qwen")
                if usage and (usage.requests_today + 1 > s.roomiq_groq_rpd_limit or usage.tokens_today + estimate > s.roomiq_groq_tpd_limit):
                    raise DesignUnavailable("Groq configured local daily limit exhausted.", "quota")
            self._reserve(estimate)
            self.ledger.record_usage("groq_qwen", requests=1)
            tokens = 0
            known = False
            try:
                headers = {"Authorization": f"Bearer {s.groq_api_key}"}
                if self.http_client is not None:
                    response = await self.http_client.post(ENDPOINT, json=body, headers=headers, timeout=90, follow_redirects=False)
                else:
                    async with httpx.AsyncClient(timeout=90, follow_redirects=False) as client:
                        response = await client.post(ENDPOINT, json=body, headers=headers)
                if response.status_code != 200:
                    kind = "quota" if response.status_code == 429 else "unavailable" if response.status_code in (500, 502, 503, 504) else "invalid"
                    raise DesignProviderError(f"Groq HTTP {response.status_code}. No retries.", kind=kind)
                data = response.json()
                count = data.get("usage", {}).get("total_tokens")
                if type(count) is int and count >= 0:
                    tokens, known = count, True
                choice = data["choices"][0]
                if choice.get("finish_reason") != "stop":
                    raise DesignProviderError("Groq output incomplete or blocked; no retry.", tokens=tokens)
                proposal = ModelProposal.model_validate_json(choice["message"]["content"])
                plan = apply_proposal(proposal, req, evidence, key)
            except DesignProviderError:
                raise
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                raise DesignProviderError("Groq transport unavailable. No retries.", tokens=tokens, kind="unavailable") from exc
            except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
                raise DesignProviderError("Groq request or plan validation failed. Existing plan unchanged; no retry.", tokens=tokens) from exc
            finally:
                # On missing usage, reserve the estimate conservatively rather than pretending no tokens were used.
                self.ledger.record_usage("groq_qwen", requests=0, tokens=tokens if known else estimate)
            self.cache.set(NAMESPACE, cache_key, {"proposal": proposal.model_dump(mode="json")})
        return _response(plan, proposal.message, proposal.clarification_needed, "groq", model, 1, tokens, provider="groq")
