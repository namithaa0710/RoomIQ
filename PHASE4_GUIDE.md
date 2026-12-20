# RoomIQ Phase 4 — Structured Gemini reasoning & conversational edits

## Scope
This phase turns trusted Phase 3 candidate regions and existing object IDs into design intentions: add, remove, replace, reposition, retain, reuse, upcycle. It generates generic product requirements (English search query, category, style, material, colour, qualitative size hint, maximum budget allocation, support type), restricted to Amazon.in as the future source. **No Amazon listings, real prices, ASINs, physical dimensions, purchases or product rendering are implemented here.** Budget allocations are user-specified caps, not market prices. Reuse and upcycling are preferred where appropriate. The later sourcing phase will consume sourcing_requirements.

Gemini receives only compact scene evidence: object IDs/categories/bounding boxes/movability/confidence and candidate region IDs/type/size in pixels. It does not receive large masks, image heatmaps or quota data. Optional exact source photo is supported via the existing canonical image SHA/dimension check and separate consent. Default text-only reasoning from the already-analyzed scene is cheaper; optional multimodal photo path has not been live-tested. The model must use structured patches; server validates real IDs, target/region uniqueness, support type, cumulative budget, fixed-object restrictions, and prior plan consistency. Unknown movability is flagged for confirmation; no inferred real-world fit. This is a local prototype, not authenticated server-side plan storage.

## Apply
Project root: C:\namithaa\Anti_Amazon. Back up changed files. Extract ZIP with folders preserved. Replace only config.py and SpatialTester.jsx (based on uploaded config and supplied Phase 3 frontend; merge only the new fields/component if changed locally). All other included files are new. Create reasoning folder if absent. Do not replace scene.py, concept_discovery.py, routes.py, prior provider config, .env secrets or caches.

Append to backend/app/api/routes.py:
```python
from app.api.design_routes import router as design_router
router.include_router(design_router)
```
POST /api/v1/design/reason multipart: spatial_file (complete Phase 3 JSON), request_json (DesignRequest JSON), file (optional matching original JPEG).
The updated SpatialTester mounts DesignTester. Use a saved Phase 3 JSON without rerunning the earlier stages. For edits use existing plan, optionally lock approved ideas; lock toggles explicitly authorize which previously locked IDs may change. Unmentioned items remain unchanged unless the model emits a valid patch; inspect the result before approving. For budget/theme changes set the corresponding fields and describe the edit. For Tamil/Tanglish/Hindi/Hinglish choose response language and type the instruction naturally. A clarification leaves the plan unchanged. Failed/invalid model result is never applied and not retried.

## Test offline
```powershell
.\.venv\Scripts\python.exe -m pytest -q
cd frontend
npm run build
cd ..
```
No new dependencies. 14 new unit tests + 1 integrated API test, 26 earlier available Phase 1B–3 tests passed in the reconstructed assistant environment. Actual living_room spatial JSON validated (33 objects, 6 candidate regions), and synthetic three-idea plan/edit preserved two locked items, changed illustrative allocated budget from ₹2000 to ₹1800. These are simulated examples, NOT actual Gemini results. Full Windows suite/build and live model reasoning remain pending.

## Live validation only after approval
Use already successful discovery model gemini-3.8-flash **only if it is accessible and free-tier verified for your Google project and API key**. Do not rely on prior failed Hydrogen. No model fallback or new key. Before authorizing the live call, verify Google AI Studio API project/model availability and free-tier quota/billing; if uncertain stop. Keep existing GEMINI_REASONING_MODEL and GEMINI_DISCOVERY_MODEL unchanged. Add to local .env:
```dotenv
GEMINI_DESIGN_MODEL=gemini-3.8-flash
ROOMIQ_DESIGN_FREE_TIER_VERIFIED=true
ROOMIQ_DESIGN_LIVE_ATTEMPT_LIMIT=3
```
Existing ROOMIQ_GEMINI_FREE_TIER_VERIFIED must also be true. Thinking level defaults to low (same as successful discovery); don't change provider configuration or retry silently. Persistent marker files under the existing cache directory phase4_live_attempts reserve each attempted request, including timeout / failure. Do not delete them. The quota ledger shares gemini_reasoning usage with Phase 1B. Stop the API server while running CLI to avoid competing writers to the file-based quota ledger. A free tier flag is operator verification, not a provider billing guarantee.

Use the saved actual test_results/phase_3/living_room_spatial_result.json. The following command makes at most one live call, then verifies zero-call cached replay. Use --photo "actual original path" only if desired and exact original hash matches; the default sends no photo. For the first three tests use the same modality and never rerun segmentation/depth.
```powershell
.\.venv\Scripts\python.exe scripts\validate_phase4.py --scenario initial --consent --live
```
Inspect test_results/phase_4/initial_design_result.json: actual design intentions, valid IDs, budget cap, useful recommendations, no fabricated listings, cached replay. If incomplete, 503, timeout, invalid, or inappropriate, STOP and report. Do not retry or consume next slot until approval.

Only after initial success:
```powershell
.\.venv\Scripts\python.exe scripts\validate_phase4.py --scenario edit --consent --live
```
Check locked item equality, selected item ID maintained, unchanged unrelated items, budget, and cache. Only if successful, use third slot:
```powershell
.\.venv\Scripts\python.exe scripts\validate_phase4.py --scenario tamil --consent --live
```
Verify Tamil response quality, targeted edit and preserved locked items. Stop early if clarification needed or no suitable editable item. No retries on failure. Omit --live for identical cache-only replay. Each scenario persists the full JSON result, and cache key includes model, prompt version, compact scene, request, previous plan and optional photo identity. Do not rerun Phase 1–3. Frontend can test saved plan and cached requests, but changing any request field can yield cache miss; do not enable a fourth call.

Report actual model name, counts/tokens from Gemini usageMetadata (not guesses), latency, allocated budgets, edit preservation, language accuracy, sourcing requirement counts, cache replay, and errors. Zero Roboflow, AWS, Groq, Cloudflare or Amazon requests. Update PROGRESS.md/TEST_REPORT.md/API_USAGE.md and stop for approval before further phases.
