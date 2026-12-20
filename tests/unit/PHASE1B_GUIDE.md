# RoomIQ Phase 1B: dynamic discovery patch
This patch uses your uploaded config, routes, scene, JSX, cache and quota interfaces and the Phase 1 corrected sam3.py and image_utils.py whose sizes were confirmed. It does not replace the latter two files or change the quota ledger.

## Copy to C:\namithaa\Anti_Amazon
REPLACE:
- backend/app/config.py
- backend/app/schemas/scene.py
- backend/app/api/routes.py
- frontend/src/components/SegmentationTester.jsx

ADD:
- backend/app/perception/concept_discovery.py
- backend/app/perception/concept_planner.py
- backend/app/perception/pipeline.py
- tests/unit/test_dynamic_perception.py
- PHASE1B_GUIDE.md (root)

Back up first. Keep your current .env, legacy caches, Phase 1 results, and tests. No new package needed; Gemini REST uses httpx.

## Free-tier configuration
Verify your Google AI Studio project's actual free-tier status, configured model availability, image support / generateContent JSON support and quota. Only then add to your local .env:
ROOMIQ_GEMINI_FREE_TIER_VERIFIED=true
GEMINI_DISCOVERY_MODEL=
An empty discovery model uses GEMINI_REASONING_MODEL. Do not invent or upgrade a model if unavailable. Never paste credentials into chat. Consent is required on each auto-discovery request, even for cached Gemini-derived results. The manual operator flag does not check billing automatically. No paid fallback or automatic retry. Existing local ledger counts estimated usage, not external account capacity; its hardcoded limits and non-atomic persistence still require verification before deployment.

## Design
One Gemini request per newly discovered canonical image/model/prompt version; cache only validated discoveries; on errors/absence of consent or local quota, use the original fixed SAM 3 path. The original 16 concepts stay in the first batch (exact order, same cache key); a second batch prompts at most 16 novel normalized concepts, with omitted concepts explicitly reported. This is deliberately bounded to two segmentation batches. No automatic third batch. Reuse existing canonical image bytes and baseline raw response cache. Similar related labels across batches may merge if mask IoU >= .85; larger incompatible or ambiguous overlaps stay separate. This heuristic can still miss/duplicate objects, and must not be treated as a measured detection accuracy. Record unsegmented candidates separately; none imply free space. Per-request discovery token counts are reported only if provided by Gemini. If later SAM 3 batch fails, API fails visibly rather than reporting incomplete results as complete. Ledger tracks attempts. Do not repeat failed calls beyond test budget.

## Local validation
Run all existing pytest tests and npm build; verify the new checkbox/consent behavior and all polygon components display. The uploaded JSX used legacy single-component rendering; this patch updates it. Browser rendering has not been tested in the authoring sandbox. Reuse three existing test images. First use one image; verify real Gemini result and segmentation before proceeding. Maximum 3 Gemini attempts and 6 new SAM3 attempts including failures for this test; typically only 3 new SAM3 calls if baseline hits and each room has novel concepts. Use API /api/v1/perception/segment with multipart file, auto_discover=true and gemini_consent=true. Save returned JSON, original, masks and annotated overlays; compare baseline with new detections. Cache replay should add no requests when discovery succeeded. If Gemini fails, report fallback, not dynamic detection success. No AWS or depth calls.

## Offline evidence
8 new tests and 9 previous correction tests passed using real supplied app schemas/cache/ledger, injected HTTP mocks, and minimal FastAPI test app (actual app.main not provided). No real provider calls or frontend build were made. No accuracy percentage can be inferred. Continue testing full Windows repository.
