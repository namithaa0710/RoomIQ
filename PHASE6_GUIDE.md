# RoomIQ Phase 6 — Cloudflare Workers AI tertiary reasoning fallback

**Revised package:** Read DIY_PHASE6_ADDENDUM.md too. Its additional file changes (including the Groq rolling-minute guard), tests and instructions supersede conflicting original package instructions. The original Cloudflare procedure below remains unchanged.

## Status
Phase 5 is preserved (the user's actual 92 tests and three successful Groq live calls are the baseline). Phase 6 has been implemented and mocked locally. No live provider call has been made from this package. Cloudflare live compatibility must still be demonstrated on the actual account.

## Apply to C:\namithaa\Anti_Amazon

Back up the four replaced files, extract this archive directly into the project root, preserving folders. Do not overwrite .env, caches, quota ledger, documents, attempt markers or previous test artifacts.

| Path | Action |
|---|---|
| backend/app/config.py | Replace |
| backend/app/schemas/design_intent.py | Replace |
| backend/app/reasoning/router.py | Replace |
| frontend/src/components/DesignTester.jsx | Replace |
| backend/app/reasoning/cloudflare_design.py | Add |
| tests/unit/test_cloudflare_design.py | Add |
| tests/integration/test_design_cloudflare_fallback_api.py | Add |
| scripts/validate_phase6.py | Add |
| PHASE6_GUIDE.md, ANTIGRAVITY_PHASE6_PROMPT.txt | Add |

No new dependencies. Do not alter GeminiDesignClient, GroqDesignClient, shared design validators, core/quota.py, core/cache.py, or api/design_routes.py. Existing endpoint POST /api/v1/design/reason is unchanged.

## Behavior
- In auto mode, initial request prefers Gemini, edits prefer Groq; Cloudflare is third preference. Eligible caches are checked first. Only consented providers are considered. A provider whose local cap is already exhausted can be skipped without spending an outbound-call slot.
- Existing default maximum is one outbound call, two only with allow_live_fallback=true. A third requires explicit allow_third_live_call=true AND allow_live_fallback=true in auto mode, with separate consent for the chosen provider. Direct selection always calls only that provider. Availability/quota failures are eligible for fallback; malformed JSON, invalid plans, auth/other client errors do not trigger further provider calls.
- Cloudflare gets compact scene text, not the uploaded photograph. Optional photo alignment is checked locally. Shared plan validation rejects invalid object IDs/regions, locked edits, excess budgets, and known incompatible product/surface pairs. No sourcing, prices, or physical fit claims.
- New provider/consent fields are backward-compatible defaults. UI exposes Cloudflare consent, provider selector and explicit third-call opt-in. Cache keys for older providers and existing plan hashes are not modified. Cloudflare namespace cloudflare_design_v1 stores proposal, not raw provider response; replay is revalidated and has zero token/Neuron charge.
- Cloudflare uses @cf/qwen/qwen3.8-27b only, /client/v4/accounts/{account_id}/ai/v1/chat/completions, Bearer auth, low reasoning_effort, nonstreaming JSON object response_format, store=false, max_completion_tokens=2048 default (allows some reasoning overhead; no retries). Documentation: 
  - https://developers.cloudflare.com/workers-ai/models/qwen3.8-27b/
  - https://developers.cloudflare.com/workers-ai/configuration/open-ai-compatibility/
  - https://developers.cloudflare.com/workers-ai/platform/pricing/
  - https://developers.cloudflare.com/workers-ai/features/json-mode/
  The model schema documents response_format and low effort; the general JSON mode list may lag the model schema. Live exact response format on this account is not yet proven. If it rejects the request, stop and inspect rather than changing models or retrying. Pydantic ModelProposal and shared validators remain authoritative.
- Neuron pricing estimate: published $0.45/M input, $3.20/M output; $0.011/1000 Neurons. Round up input and output together. No cached-input discount assumed. Estimate input from UTF-8 bytes + template allowance and maximum completion tokens; not an exact tokenizer or account billing guarantee.
- Reserve the estimate before dispatch in existing local ledger with the new persistent phase6_live_attempts marker. Success or error with known split usage reconciles with actual reported input/output token counts and published rates; missing counts retain estimate, total-only usage never refunds and may increase local charge. Provider failure/timeout consumes the one marker and retains the estimate. Ledger events can contain a signed Neuron delta to reconcile the earlier reservation. On UTC rollover charge conservatively rather than refund across days. No automatic retries. Cloudflare dashboard (all apps in account) is authoritative, not the local ledger. Use one process only; the preexisting file ledger is not a distributed or tamper-proof billing mechanism.
- Account must be confirmed Workers Free (not paid), strictly free-tier mode on, and verify model, privacy/data retention and actual remaining daily Neurons. Separate operator headroom flag defaults to zero. Its value is an explicit snapshot limit; local day usage is subtracted conservatively even if already in the dashboard figure. Don't use the entire nominal free quota if other apps share the account. Disable live attempts if unsure. One slot maximum, independent of Phase 4/5 markers.

## Offline before live
From project root:
```powershell
.\.venv\Scripts\python.exe -m pytest -q
cd frontend
npm run build
cd ..
```
Expected count if baseline remains unchanged: 92 existing + 18 new = 110. Reconstructed backend: 84 unittest tests passed (66 available earlier + 18 new). Full actual Windows tests and frontend build must be run by Antigravity. Also tested the actual Phase 3 living room JSON from the user (33 objects, 6 candidate regions) with a mocked provider: two compatible wall art requirements at INR 2500, reserve 953 local Neurons and reconcile to 277 using synthetic 3200 input + 500 output tokens, zero-call cache replay. These are simulated figures, not live Cloudflare usage or real prices.

## Live only after approval
Do not run real requests to verify model/access first. Inspect Cloudflare dashboard Workers plan, AI usage, model pricing, privacy/data retention and credentials. Keep existing account ID/token private. Only after confirming Workers Free and available headroom, add/update the following settings (do not overwrite .env):
```dotenv
CLOUDFLARE_REASONING_MODEL=@cf/qwen/qwen3.8-27b
ROOMIQ_CLOUDFLARE_FREE_TIER_VERIFIED=true
ROOMIQ_CLOUDFLARE_LIVE_ATTEMPT_LIMIT=1
CLOUDFLARE_DAILY_NEURON_LIMIT=10000
CLOUDFLARE_DESIGN_MAX_TOKENS=2048
# Set the following to actual conservative remaining DAILY headroom (integer):
ROOMIQ_CLOUDFLARE_VERIFIED_REMAINING_NEURONS=0
```
Replace 0 only with actual verified remaining account headroom, up to 10000. Leave false/zero if uncertain. Do not paste API token in chat. The cap is intentionally one, and the setting rejects larger values. Do not raise token caps to force a request.

Stop the local backend server first to avoid multiple ledger writers. Use existing Phase 3 JSON (no image upload to provider):
```powershell
.\.venv\Scripts\python.exe scripts\validate_phase6.py --scenario initial --consent --live
```
Direct Cloudflare only, no Gemini/Groq/Roboflow/AWS/Amazon. At most one real request (including failed response), save test_results/phase_6/initial_design_result.json. Inspect two valid region-bound ideas, allocation <= INR 5000, physical fit unverified, no listings, token usage and local Neuron estimate. Runner replays exactly once from cache without a provider call. Omit --live for later cache-only replay, no automatic retries. If preflight fails no outbound attempt is spent; report and stop. If actual request fails, cap is consumed: report error and ledger, stop for approval. Do not delete markers, edit caches or fabricate results.

Update PROGRESS.md, TEST_REPORT.md and API_USAGE.md. Phase 6 complete only when actual regression/build and successful live Cloudflare validation are demonstrated. Otherwise record the exact outstanding validation. Stop before Phase 7.
