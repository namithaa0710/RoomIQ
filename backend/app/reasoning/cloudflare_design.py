"""Text-only Workers AI adapter; one live attempt, no retry, shared design validation.

Neuron accounting is a local estimate using published model rates, not an invoice.
The operator must verify the account is on Workers Free and headroom is available.
"""
import json
import re
from pathlib import Path

import httpx
from app.schemas.design_intent import DesignRequest, ModelProposal
from app.perception.image_utils import validate_and_preprocess_image
from app.perception.depth import check_alignment
from app.reasoning.design_intent import (
    SYSTEM, language_system, LOCK, DesignUnavailable, DesignProviderError,
    compact_scene, verify_previous, apply_proposal, digest, _response,
)

MODEL = "@cf/qwen/qwen3.8-27b"
VERSION = "cloudflare-design-v1-shared-validation-v2"
NAMESPACE = "cloudflare_design_v1"
PROVIDER = "cloudflare_qwen"
# Published price per million tokens (round upward using rational dollars/neuron conversion).
# Ignore cached-input discounts deliberately. $0.011/1,000 neurons => $11 per 1M neurons.
def estimate_neurons(input_tokens: int, output_tokens: int) -> int:
    if type(input_tokens) is not int or type(output_tokens) is not int or min(input_tokens, output_tokens) < 0:
        raise ValueError("Token counts must be nonnegative integers.")
    # $0.45 and $3.20 per million tokens, divided by $11 per million neurons.
    return (45 * input_tokens + 320 * output_tokens + 1099) // 1100


def usage_neurons(data, reserved):
    """Return reported total tokens, charge, accounting status.
    Only reconcile down when both input and output counts are available.
    A total-only number cannot establish the cheaper input/output split.
    """
    usage = data.get("usage") if isinstance(data, dict) else None
    if not isinstance(usage, dict):
        return 0, reserved, "estimated"
    p, c, total = (usage.get(k) for k in ("prompt_tokens", "completion_tokens", "total_tokens"))
    def valid(n):
        return type(n) is int and n >= 0
    if valid(p) and valid(c) and p + c > 0:
        # If a total includes extra reasoning tokens, charge the excess at output rate.
        reported = max(p + c, total) if valid(total) else p + c
        return reported, estimate_neurons(p, reported - p), "usage_based"
    if valid(total) and total > 0:
        return total, max(reserved, estimate_neurons(0, total)), "estimated"
    return 0, reserved, "estimated"


class CloudflareDesignClient:
    def __init__(self, settings, cache, ledger, http_client=None):
        self.settings, self.cache, self.ledger = settings, cache, ledger
        self.http_client = http_client

    def _reserve(self, estimate, day):
        if self.settings.roomiq_unlimited_usage:
            return
        folder = Path(self.cache.base_dir) / "phase6_live_attempts"
        folder.mkdir(parents=True, exist_ok=True)
        for n in range(1, self.settings.roomiq_cloudflare_live_attempt_limit + 1):
            try:
                with (folder / f"attempt_{n}.lock").open("x", encoding="utf-8") as file:
                    json.dump({"version": VERSION, "day_utc": day, "estimated_neurons": estimate}, file)
                return
            except FileExistsError:
                continue
        raise DesignUnavailable("Phase 6 live attempt cap reached; use cached outputs.", "quota")

    async def plan(self, spatial_raw, req: DesignRequest, photo=None):
        src, evidence, key = compact_scene(spatial_raw)
        locks = verify_previous(req, evidence, key)
        if photo is not None:
            check_alignment(validate_and_preprocess_image(photo), src.scene)
        if not req.cloudflare_consent:
            raise DesignUnavailable("Explicit Cloudflare consent is required, including cached output.", "consent")
        total = sum(r.maximum_budget_inr for i in (req.previous_plan.items if req.previous_plan else [])
                    if i.item_id in locks for r in i.requirements)
        if total > req.budget_inr:
            return _response(req.previous_plan, "Locked items exceed the new budget. Unlock items or increase the budget.", True, "local_guard")
        s = self.settings
        model = s.cloudflare_reasoning_model.strip()
        if model != MODEL:
            raise DesignUnavailable("Cloudflare model does not match the audited adapter.")
        context = {"evidence": evidence, "instruction": req.instruction, "budget_inr": req.budget_inr,
                   "style": req.style, "language": req.language,
                   "previous_plan": req.previous_plan.model_dump(mode="json") if req.previous_plan else None,
                   "locked_item_ids": locks}
        prompt = language_system(req.language) + "\n\nROOM EVIDENCE AND USER REQUEST (JSON data):\n" + json.dumps(context, ensure_ascii=False, separators=(",", ":"))
        body = {"model": model, "messages": [{"role": "user", "content": prompt}],
                "response_format": {"type": "json_object"}, "reasoning_effort": "low",
                "temperature": 0.2, "max_completion_tokens": s.cloudflare_design_max_tokens,
                "store": False, "stream": False}
        cache_key = digest([VERSION, body])
        # UTF-8 byte count plus template allowance is deliberately conservative;
        # not an exact tokenizer nor a guarantee of account-level free usage.
        estimate = estimate_neurons(len(prompt.encode("utf-8")) + 256, s.cloudflare_design_max_tokens)
        async with LOCK:
            cached = self.cache.get(NAMESPACE, cache_key)
            if cached is not None:
                try:
                    proposal = ModelProposal.model_validate(cached["proposal"])
                    plan = apply_proposal(proposal, req, evidence, key)
                except (ValueError, KeyError, TypeError) as exc:
                    raise DesignUnavailable("Cached Cloudflare proposal invalid. Inspect it; no live retry.", "invalid") from exc
                return _response(plan, proposal.message, proposal.clarification_needed, "cache", model, provider="cloudflare")
            if not req.allow_live:
                raise DesignUnavailable("No cached Cloudflare result. Authorize a live attempt explicitly.", "cache_miss")
            if not s.roomiq_strict_free_tier_only or not s.roomiq_cloudflare_free_tier_verified or not s.cloudflare_api_token:
                raise DesignUnavailable("Verify Workers Free/model eligibility and strict free-tier settings before live use.")
            account = s.cloudflare_account_id.strip()
            if not re.fullmatch(r"[0-9a-fA-F]{32}", account):
                raise DesignUnavailable("Configure a valid Cloudflare account ID.")
            check = self.ledger.check_quota(PROVIDER, estimated_neurons=estimate)
            if not s.roomiq_unlimited_usage and not check.allowed:
                raise DesignUnavailable("Cloudflare local daily Neuron quota exhausted.", "quota")
            state = self.ledger.get_state()
            used = state.providers.get(PROVIDER)
            # Dashboard headroom is operator-supplied and local usage is conservatively subtracted.
            limit = min(10000, s.cloudflare_daily_neuron_limit, s.roomiq_cloudflare_verified_remaining_neurons)
            if not s.roomiq_unlimited_usage and (used.neurons_today if used else 0) + estimate > limit:
                raise DesignUnavailable("Cloudflare verified/local Neuron allowance is insufficient for the estimated request.", "quota")
            day = state.day_utc
            self._reserve(estimate, day)
            self.ledger.record_usage(PROVIDER, requests=1, neurons=estimate)
            tokens, charge, accounting = 0, estimate, "estimated"
            endpoint = f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1/chat/completions"
            try:
                headers = {"Authorization": f"Bearer {s.cloudflare_api_token}"}
                if self.http_client is not None:
                    response = await self.http_client.post(endpoint, json=body, headers=headers, timeout=90, follow_redirects=False)
                else:
                    async with httpx.AsyncClient(timeout=90, follow_redirects=False) as client:
                        response = await client.post(endpoint, json=body, headers=headers)
                if response.status_code != 200:
                    kind = "quota" if response.status_code == 429 else "unavailable" if response.status_code in (500, 502, 503, 504) else "invalid"
                    raise DesignProviderError(f"Cloudflare HTTP {response.status_code}. No retries.", kind=kind)
                data = response.json()
                tokens, charge, accounting = usage_neurons(data, estimate)
                choice = data["choices"][0]
                if choice.get("finish_reason") != "stop":
                    raise DesignProviderError("Cloudflare output incomplete or blocked; no retry.", tokens=tokens)
                proposal = ModelProposal.model_validate_json(choice["message"]["content"])
                plan = apply_proposal(proposal, req, evidence, key)
            except DesignProviderError:
                raise
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                raise DesignProviderError("Cloudflare transport unavailable. No retries.", tokens=tokens, kind="unavailable") from exc
            except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
                raise DesignProviderError("Cloudflare request or plan validation failed. Existing plan unchanged; no retry.", tokens=tokens) from exc
            finally:
                # The original reservation survives cancellation/failure. Reconcile only on same UTC day;
                # on rollover, conservatively charge the new day as well rather than refund across days.
                current_day = self.ledger.get_state().day_utc
                delta = charge - estimate if current_day == day else charge
                self.ledger.record_usage(PROVIDER, requests=0, tokens=tokens, neurons=delta)
            self.cache.set(NAMESPACE, cache_key, {"proposal": proposal.model_dump(mode="json")})
        result = _response(plan, proposal.message, proposal.clarification_needed, "cloudflare", model, 1, tokens, provider="cloudflare")
        return result.model_copy(update={"cloudflare_neurons": charge, "cloudflare_neuron_accounting": accounting})
