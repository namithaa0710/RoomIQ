# RoomIQ Phase 7 + Phase 8: Amazon India sourcing and photographic preview

This additive overlay is for C:\namithaa\Anti_Amazon after Phase 6. It adds SerpApi sourcing, budget-constrained shortlist/bundle and deterministic photo placement, a before/after preview and horizontal panoramic viewing of a supplied genuine 2:1 image. No existing source files should be overwritten. No LLM calls, AWS, new perception calls, or automatic paid switch. No credentials included.

## Installation
Extract into project root. Append these two lines once at end of backend/app/api/routes.py:
```python
from app.api.shopping_routes import router as shopping_router
router.include_router(shopping_router)
```
In frontend/src/App.jsx add:
```jsx
import ShoppingPreviewTester from "./components/ShoppingPreviewTester";
```
Render <ShoppingPreviewTester /> alongside existing components. Do not replace App.jsx. No new dependencies for the implemented MVP: Pillow, NumPy, FastAPI, Pydantic Settings and HTTPX are already present. Keep localhost only; production auth not implemented for these new routes.

## Free source
Official docs checked: https://serpapi.com/pricing (free 250 searches/month at time of research), https://serpapi.com/amazon-search-api, https://serpapi.com/amazon-product-api, https://serpapi.com/amazon-domains. Register at https://serpapi.com/users/sign_up and verify account plan/remaining searches first. Account dashboard is authoritative; local cap cannot observe external consumption. Amazon results are third-party snapshots; do not claim Amazon partnership or guaranteed metadata. Respect provider and marketplace terms and image rights before deployment.

Add to .env (not .env.example with real key):
```dotenv
SERPAPI_API_KEY=
ROOMIQ_SERPAPI_FREE_VERIFIED=false
ROOMIQ_SERPAPI_MONTHLY_LIMIT=0
ROOMIQ_SERPAPI_LIVE_TEST_LIMIT=0
ROOMIQ_CATALOG_IMAGE_FETCH=false
```
Only after confirming actual free account and authorizing live validation, set VERIFIED=true, MONTHLY_LIMIT to conservative available quota <=250, LIVE_TEST_LIMIT=3 (persistent maximum 3 total initial outbound calls), API key privately, and IMAGE_FETCH=true if allowed. Never delete .roomiq_cache/serpapi_attempts.sqlite3 or bypass caps. Every outbound attempt is counted before dispatch, even failures; local UTC counters conservative. Cached searches and details replay for one hour without provider requests. No auto retries or fallback paid services. Thumbnail CDN transfers are separate HTTP downloads not SerpApi search requests. Rendering only fetches from whitelisted Amazon image CDN hosts with explicit permission, no redirects, limited size, no credentials. Browser displaying listing thumbnails also downloads those images from Amazon CDN.

## Workflow
1. Run backend tests and frontend build as below.
2. Start backend and frontend as before.
3. In new tester select test_results/phase_3/living_room_spatial_result.json, same original living_room.jpeg, and Phase 5 (or compatible Phase 6) initial design JSON. Do NOT use the old Phase 4 initial plan containing a table lamp on floor. Invalid plan hash, incompatible regions and mismatched photo SHA are rejected.
4. Select a design item, authorize one search if allowed; results contain Amazon India ASIN, canonical dp link, INR price snapshot, thumbnail and rating when present. No fake live data. Currency missing/foreign, missing prices, over-budget results discarded. Search relevance is provider order; no guaranteed correct category.
5. Optional: click Listing dimensions for one detail lookup (may consume one slot). Raw dimensions if available, not guaranteed product vs package dimensions. No metric fit from uncalibrated scene.
6. Search another item if quota allows. Auto-select cached products under existing per-item budgets, or choose manually. Maximum 3 selected objects; total automatically bounded by plan allocation. Greedy selection, not CP-SAT; no shipping or discounts assumed. Craft supplies have a separate manual query and max budget.
7. Explicitly allow image downloads; click render. Photo SHA checked, selected product must be in fresh search cache and within item allocation. Place within selected Phase 3 green rectangle using aspect-preserving thumbnail and floor bottom/wall center anchors. Preserve original image and show before/after, save PNG. Foreground white-background cutout is a simple border-connected near-white threshold; transparent images supported. Complex backgrounds, tiny anchors, overlap, or unverified regions may be skipped. No generative inpainting; existing-location replacements only if known movable, no other object overlaps, and new opaque pixels completely cover original visible mask; otherwise skip, never pretend old furniture vanished. Region-move replacement and removal/reposition not rendered.
8. Optional horizontal 360 viewer: supply authentic full 2:1 equirectangular panoramic photo; 2:1 ratio alone cannot establish 360 capture. Viewer is horizontal wrapped photo, not spherical perspective/VR. You can load a preview PNG if produced from a genuine compatible panorama. Normal single-lens photos cannot reconstruct unseen room. Automatic multi-shot stitching, panorama-aware perception, spherical 3D viewer, true physical fit, advanced background removal and unrestricted replacements remain future work. Do not feed a panorama into ordinary photo perception and assume reliable geometry.

## Commands
```powershell
cd C:\namithaa\Anti_Amazon
.\.venv\Scripts\python.exe -m pytest -q
cd frontend
npm run build
```
Expected original corrected repo: 121 + 9 new = 130 tests if unchanged. Reconstructed older repository: 102 passed (93 + 9 new). Frontend build must be verified in full Windows project. No live credits consumed. Verify /api/v1/shopping/search, /shopping/details, /shopping/craft, /shopping/bundle, /visualization/render in OpenAPI. For live budget: max 2 searches + 1 details, or one search+details+craft. Stop on provider refusal; no automatic retries. Cache-only bundle/render never call SerpApi. CDN image transfer separate. User approval before live test. All original DIY fixes preserved.
