# RoomIQ Phase 5 — Groq reasoning and fallback

Status: implemented in this update, offline checks passed in a reconstructed app. Live Groq inference and real React build are not validated. No previous-stage provider calls were made.

## Apply to C:\namithaa\Anti_Amazon

Back up the five replaced files and keep the existing environment, caches, ledger, and all historical attempt markers. Extract RoomIQ_Phase5_Code.zip **into the project root**, preserving paths. It contains only these additions/replacements.

| Path | Action |
|---|---|
| backend/app/config.py | Replace (based on config(6).py) |
| backend/app/schemas/design_intent.py | Replace (based on design_intent(3).py) |
| backend/app/reasoning/design_intent.py | Replace (based on design_intent(2).py, retains Antigravity compatibility rules) |
| backend/app/api/design_routes.py | Replace |
| frontend/src/components/DesignTester.jsx | Replace |
| backend/app/reasoning/groq_design.py | New |
| backend/app/reasoning/router.py | New |
| tests/unit/test_groq_design.py | New |
| tests/integration/test_design_fallback_api.py | New |
| scripts/validate_phase5.py | New |
| PHASE5_GUIDE.md, ANTIGRAVITY_PHASE5_PROMPT.txt | New |

Do not replace core/cache.py, core/quota.py, schemas/quota.py, routes.py, previous tests, images, existing .env or saved artifacts. No new pip/npm dependencies. The existing main router already includes design_router. Endpoint remains POST /api/v1/design/reason.

## What changed
- Gemini initial / Groq conversational edits in auto mode. Explicit Gemini or Groq selectable. Cache-first across consented providers before any live request. Fallback only for availability, quota or missing eligible configuration, not invalid model replies or invalid scene/plan. A second outbound request needs explicit allow_live_fallback plus both consents. Direct Groq mode does not require Gemini consent and never calls Gemini.
- Groq uses the audited qwen/qwen3.8-27b only, OpenAI-compatible chat/completions, JSON object mode, non-thinking reasoning_effort=none, max_completion_tokens=1536 default. Local Pydantic and shared validation enforce the proposal structure. JSON object mode does not guarantee schema correctness. Read official model/reasoning docs and verify provider availability/account-specific free tier before enabling.
- Groq sees compact text scene evidence, not the original photo. Optional photo still hash/alignment checked using existing helper. Separate Groq consent required even for cache replay. Verify ZDR in Groq dashboard if groq_enable_zdr=true; no fictional ZDR request header.
- All prior/final plan items checked for known category/surface conflicts; unknown categories are not a positive proof of suitability. Existing_location and craft_supply retain prior semantics. Cached responses are reconstructed from stored patches and revalidated. The old Phase 4 table lamp on the floor is rejected: preserve that JSON for audit, use a new plan, do not feed it to sourcing. Clarifications/local budget guards produce no sourcing requirements.
- Gemini cache namespace/version advanced to v2; old v1 proposal files remain on disk but are not read or silently regenerated. Existing Gemini attempt markers are unchanged, so spent Phase 4 live cap remains spent. Plan identity contract remains unchanged; valid legacy plans can still be loaded and checked.
- The existing disk ledger is a single-process prototype. Groq uses existing groq_qwen daily counters plus configurable tighter caps and persistent phase5_live_attempts markers; rolling-minute estimate uses marker timestamps and estimated token count. The estimate is a conservative heuristic (UTF-8 bytes/2 + overhead + max output), not an exact tokenizer or provider spending guarantee. Failed requests with unknown usage charge local estimated tokens; response reports only known provider tokens. Provider quotas are organization-wide; confirm real account usage and limits. Do not erase markers or ledger, do not run concurrent CLI/server writers.
- HTTP 429 for exhausted quota, 503 unavailable, 502 invalid/incomplete provider output, 409 cache/consent issues, 400 bad input. API returns provider, model, fallback_used, attempted_providers, requests (max 2), tokens, cache_hit. No Amazon requests.

## Offline verification (before setting live flags)

From repository root:
```powershell
.\.venv\Scripts\python.exe -m pytest -q
cd frontend
npm run build
cd ..
```
Expected full Windows suite: 76 existing + 16 new = 92 collected tests if the reported baseline is unchanged. In the assistant's reconstructed backend, **66 unittest tests passed** (50 available earlier tests + 16 new). The separate pytest-only tests and actual Windows project/frontend build were not run here. Test report also confirmed the actual supplied living room JSON (33 objects, 6 regions) supports a synthetic mocked wall art + floor lamp plan allocated INR 2500, cache replay at zero calls, and the actual legacy table lamp plan is rejected without any outbound call. Synthetic model output is NOT real Groq output.

## Live validation — only after approval, one slot at a time

Do not reset Phase 4 or Phase 5 attempt caps. Verify Groq dashboard current free-plan/model eligibility, rate limits, ZDR, and configured key. Add only these newly verified settings to your existing root .env, without replacing other settings. Never send keys in chat:
```dotenv
GROQ_REASONING_MODEL=qwen/qwen3.8-27b
ROOMIQ_GROQ_FREE_TIER_VERIFIED=true
ROOMIQ_GROQ_ZDR_VERIFIED=true
ROOMIQ_GROQ_LIVE_ATTEMPT_LIMIT=3
ROOMIQ_GROQ_RPM_LIMIT=10
ROOMIQ_GROQ_TPM_LIMIT=8000
ROOMIQ_GROQ_RPD_LIMIT=100
ROOMIQ_GROQ_TPD_LIMIT=200000
GROQ_DESIGN_MAX_COMPLETION_TOKENS=1536
```
Only set the verification flags true if actually verified; lower local quotas when the dashboard is lower. Keep ROOMIQ_STRICT_FREE_TIER_ONLY=true and existing Groq ZDR policy enabled. Check provider docs: https://console.groq.com/docs/model/qwen/qwen3.8-27b ; https://console.groq.com/docs/reasoning ; https://console.groq.com/docs/rate-limits. Do not switch model or increase cap just to force a success.

Stop FastAPI server first to avoid competing ledger writes. Use the existing Phase 3 JSON (no photo or Roboflow/Gemini calls). Direct Groq, not auto:
```powershell
.\.venv\Scripts\python.exe scripts\validate_phase5.py --scenario initial --consent --live
```
Inspect Phase 5 initial result, real region IDs, known compatibility, budget and zero-call replay. The runner writes all returned results before acceptance checks; stop on any failure/clarification. Do not pass older Phase 4 initial plan. Do not spend second slot before approval. Wait for actual account and local rolling-minute quota reset before another live call (two estimates may exceed 8K TPM). A quota preflight rejection is not a live attempt. For subsequent approved steps:
```powershell
.\.venv\Scripts\python.exe scripts\validate_phase5.py --scenario edit --consent --live
.\.venv\Scripts\python.exe scripts\validate_phase5.py --scenario tamil --consent --live
```
Each scenario consumes at most one live request and replays from cache. Edit must reduce budget and preserve locked item and updated item's region/ID; Tamil must change the requested item and preserve other items. Inspect actual Tamil quality; mocked output is not language accuracy proof. Saved outputs: test_results/phase_5/{initial,edit,tamil}_design_result.json. Omit --live to replay identical inputs only. If first slot fails, STOP; do not automatically consume later slots.

Report results, attempted counts, known provider tokens versus local estimates, real provider, latency if measured, budgets, locked items, cache reuse and errors. Update PROGRESS.md, TEST_REPORT.md and API_USAGE.md. Do not proceed to Phase 6 without approval.
