# RoomIQ — Test Report

## Phase 1B Test Execution (`gemini-3.8-flash` Dynamic Concept Discovery)

### 1. Offline Regression Suite & Frontend Build
- **Pytest (`.\.venv\Scripts\python.exe -m pytest`):** **38 passed, 0 failed, 0 skipped** (3.33s — 30 Phase 0/1 tests + 8 `test_dynamic_perception.py` tests).
- **Frontend Build (`cd frontend; npm run build`):** **Build succeeded** (33 modules, 0 vulnerabilities, 2.56s).

### 2. Live Validation Results (Baseline SAM 3 Cached + `gemini-3.8-flash` + 1 Novel SAM 3 Batch/Room)
- **Consent Gate (`consent=False`):** Verified `source="fixed_fallback"`, `reason="Gemini consent not provided"`, `discovery_req=0`, `sam3_req=0`.
- **Thinking & JSON Output:** `gemini-3.8-flash` returned valid structured JSON with `responseMimeType: "application/json"` and `thinkingConfig: {"thinkingLevel": "low"}`.

| Room Image | Discovery Model | Gemini Tokens | Novel SAM 3 Batch? | Latency (ms) | Est. Credits | Surfaces / Objects (Before → After) | Unsegmented Candidates | Merged Aliases | Cache Replay |
|---|---|---|---|---|---|---|---|---|---|
| `living_room.jpeg` | `gemini-3.8-flash` | — (cached on replay) | Yes (`0.0005`) | 232.36 (replay) | 0.0005 | 7/6 → **7/33** | `side table`, `candle` | `potted plant` ← `plant` | `cache_hit=True`, `disc_hit=True`, `0.0` credits |
| `bed_room.jpeg` | `gemini-3.8-flash` | 1,348 | Yes (`0.0005`) | 65,416.01 (live) / 524.31 (replay) | 0.0005 | 8/14 → **8/44** | `window`, `floor lamp` | `potted plant` ← `plant` | `cache_hit=True`, `disc_hit=True`, `0.0` credits |
| `study_room.jpeg` | `gemini-3.8-flash` | 1,353 | Yes (`0.0005`) | 10,547.00 (live) / 432.96 (replay) | 0.0005 | 9/7 → **9/53** | `[]` (`hardwood floor` omitted at 16-prompt cap) | `office chair` ← `chair` | `cache_hit=True`, `disc_hit=True`, `0.0` credits |

### 3. Visual Inspection (Baseline vs. Dynamic Overlays)
- **Living room (`living_room_dynamic_overlay.png`):** Newly segmented **coffee table** (`0.93`), **TV stand** (`0.80`), **throw pillows** (`0.85`–`0.87`), **blanket** (`0.75`), **window blinds** (`0.64`–`0.78`), **vases** (`0.69`–`0.81`), **recessed lights** (`0.76`–`0.89`), and **air vents** (`0.82`). Unresolved: `side table` (white right-side table still missed) and `candle`.
- **Bedroom (`bed_room_dynamic_overlay.png`):** Newly segmented **curtains** (`0.61`–`0.92`), **headboard** (`0.93`), **pillows** (`0.77`–`0.92`), **nightstand** (`0.55`–`0.64`), **picture frame** (`0.84`), **wall shelf** (`0.83`), **books/vases**, and **recessed lights** (`0.82`–`0.85`). Unresolved: `window` behind sheer curtains, `floor lamp`.
- **Study room (`study_room_dynamic_overlay.png`):** Newly segmented **bookshelf** (`0.91`), **books/binders**, **computer monitor** (`0.91`), **keyboard** (`0.94`), **mouse**, **desk mat** (`0.92`), **radiator** (`0.95`), **roman shades** (`0.88`–`0.93`), **picture frames**, **printer** (`0.91`), **telephone**, and **coaster** (`0.81`). Unresolved: `hardwood floor` was omitted by the 16-prompt batch-2 cap (floor already covered in batch 1).

## Phase 2 Test Execution (Roboflow Depth Anything V3 Small)

### 1. Offline Regression Suite & Frontend Build
- **Pytest (`.\.venv\Scripts\python.exe -m pytest -q`):** **45 passed, 0 failed, 0 skipped** (5.74s — 38 Phase 0/1/1B tests + 6 `test_depth.py` unit tests + 1 `test_perception_depth_api.py` integration test).
- **Frontend Build (`cd frontend; npm run build`):** **Build succeeded** (34 modules, 0 vulnerabilities, 4.11s).

### 2. Live Depth Anything V3 Small Validation (3 / 3 Max Requests, Direct Serverless)
- **Endpoint:** `https://serverless.roboflow.com/infer/depth-estimation/depth-anything-v3/small`
- **Zero Gemini / SAM 3 calls:** Reused `test_results/phase_1b/*_dynamic_result.json` and canonical preprocessed images.

| Room Image | Map Size | Latency (ms) | Est. Credits | Surfaces / Objects with Depth | Cache Replay |
|---|---|---|---|---|---|
| `living_room.jpeg` | 576×432 | 12,893.36 | 0.0003125 | **40 / 40** (7 surfaces, 33 objects) | `cache_hit=True`, `0` reqs, `0.0` credits |
| `bed_room.jpeg` | 1280×853 | 11,510.09 | 0.0003125 | **52 / 52** (8 surfaces, 44 objects) | `cache_hit=True`, `0` reqs, `0.0` credits |
| `study_room.jpeg` | 1024×684 | 5,979.30 | 0.0003125 | **62 / 62** (9 surfaces, 53 objects) | `cache_hit=True`, `0` reqs, `0.0` credits |

- **Depth Alignment & Ordering:** Heatmaps align with room geometry; inverse ordinal convention (`1.0` = nearer, `0.0` = farther) holds across all 3 rooms (e.g., living room coffee table `0.8218` > back corner plant `0.1149` / window `0.2069`). Relative depth only; no metric scale claimed.

## Phase 3 Test Execution (Local NumPy/Pillow Spatial Fusion)

### 1. Offline Regression Suite & Frontend Build
- **Pytest (`.\.venv\Scripts\python.exe -m pytest -q`):** **56 passed, 0 failed, 0 skipped** (1.58s — 45 Phase 0–2 tests + 10 `test_spatial.py` unit tests + 1 `test_perception_spatial_api.py` integration test).
- **Frontend Build (`cd frontend; npm run build`):** **Build succeeded** (35 modules, 0 vulnerabilities, 1.08s).

### 2. Spatial Analysis Validation (`validate_phase3.py`, 0 Cloud API Calls)
Reused `test_results/phase_2/*_depth_result.json` with SHA-256 verified canonical photos (`room_test_images/*.jpeg`).

| Room | Latency (ms) | Candidates (Wall / Floor) | Total Pixels | Blocked | Unknown | Excluded Surface | Eligible | Selected | Entities Preserved |
|---|---|---|---|---|---|---|---|---|---|
| `living_room` | 539.20 | **6** (5 wall, 1 floor) | 248,832 | 186,987 | 17,700 | 17,407 | 26,738 | 14,191 | 7 surfaces, 33 objects |
| `bed_room` | 3,590.31 | **5** (3 wall, 2 floor) | 1,091,840 | 838,502 | 70,950 | 61,677 | 120,711 | 67,338 | 8 surfaces, 44 objects |
| `study_room` | 2,539.40 | **6** (5 wall, 1 floor) | 700,416 | 378,089 | 149,957 | 52,891 | 119,479 | 86,459 | 9 surfaces, 53 objects |

- **Partition & Policy Checks:** `blocked + unknown + excluded_surface + eligible == total_pixels` holds for all 3 rooms; `unsegmented_policy="unknown_not_empty"` preserved; `external_requests=0`, `estimated_credits=0`.
- **Visual Inspection:** Candidate rectangles in `living_room_overlay.png`, `bed_room_overlay.png`, and `study_room_overlay.png` are non-overlapping, respect safety clearance buffers, and exclude all detected objects, doors, windows, and ceilings.

## Phase 4 Test Execution (Structured Gemini Reasoning)

### 1. Offline Regression Suite & Frontend Build
- **Pytest (`.\.venv\Scripts\python.exe -m pytest -q`):** **76 passed, 0 failed, 0 skipped** (3.84s — 71 prior tests + 5 new tests in `tests/unit/test_design_compatibility_and_tamil.py` covering deterministic category-surface compatibility rejection/acceptance and mocked Tamil conversational editing with locked-item preservation and cache replay).
- **Frontend Build (`cd frontend; npm run build`):** **Build succeeded** (36 modules, 0 vulnerabilities, 4.01s).

### 2. Live Validation Attempts (3 / 3 Max Gemini Calls)
- **Attempt 1 (`gemini-3.8-flash`, `--scenario initial`):** Returned `{"error": "Gemini HTTP 503. No retries.", "requests": 1, "tokens": 0, "amazon_requests": 0}`. Stopped without retry per `PHASE4_GUIDE.md`.
- **Attempt 2 (`gemini-3.5-flash-lite`, `thinking=low`, `--scenario initial --consent --live`):** **PASSED** on `test_results/phase_3/living_room_spatial_result.json`.
  - **Tokens:** `3,473` (`usageMetadata` total)
  - **Output:** 2 validated `add` items (`idea-05fceeed21502f41` "Minimalist Wall Art" on `region-1f2fffddf4fc6be4` wall, ₹2,500; `idea-68c349ca27c15133` "Minimalist Table Lamp" on `region-26a166695137b3f2` floor, ₹2,500), `allocated_budget_inr=5000` (≤ ₹5,000), `fit_status="physical_fit_unverified"`, `verified_product=False`, `amazon_requests=0`.
  - **Cache Replay (`allow_live=False`):** `cache_replay=True`, `requests=0`, identical plan returned.
  - **Saved Output:** `test_results/phase_4/initial_design_result.json`.
- **Attempt 3 (`gemini-3.5-flash-lite`, `thinking=low`, `--scenario edit --consent --live`):** Returned `{"error": "Gemini HTTP 503. No retries.", "requests": 1, "tokens": 0, "amazon_requests": 0}`. Stopped without retry; 3/3 Phase 4 live slots exhausted.
- **Tamil scenario:** Validated offline with mocked HTTP response in `tests/unit/test_design_compatibility_and_tamil.py` (no live call).

## Phase 5 Test Execution (Groq `qwen/qwen3.8-27b` Reasoning & Fallback)

### 1. Offline Regression Suite, Frontend Build & Legacy Rejection
- **Pytest (`.\.venv\Scripts\python.exe -m pytest -q`):** **92 passed, 0 failed, 0 skipped** (4.39s — 76 existing tests + 8 `test_groq_design.py` + 8 `test_design_fallback_api.py`).
- **Frontend Build (`cd frontend; npm run build`):** **Build succeeded** (36 modules, 0 vulnerabilities, 2.21s).
- **Legacy Plan Rejection:** Verified `verify_previous` rejects `test_results/phase_4/initial_design_result.json` with `DesignError: Incompatible category 'table lamp' for 'floor' placement surface.` without any outbound call.

### 2. Live Groq Initial Design Validation (Slot 1 / 3 Max)
- **Command:** `.\.venv\Scripts\python.exe scripts\validate_phase5.py --scenario initial --consent --live` on `test_results/phase_3/living_room_spatial_result.json`.
- **Provider / Model:** `groq` / `qwen/qwen3.8-27b` (`requests=1`, `reported_tokens=3605`, `amazon_requests=0`).
- **Cache Replay (`allow_live=False`):** `cache_replay=True`, `requests=0`, identical plan returned.
- **Budget & Compatibility:** `allocated_budget_inr=4000` (≤ ₹5,000); both items passed `validate_surface_compatibility` and used real Phase 3 candidate region IDs. Saved to `test_results/phase_5/initial_design_result.json`.

### 3. Live Groq Conversational Edit Validation (Slot 2 / 3 Max)
- **Command:** `.\.venv\Scripts\python.exe scripts\validate_phase5.py --scenario edit --consent --live` reusing `test_results/phase_5/initial_design_result.json`.
- **Provider / Model:** `groq` / `qwen/qwen3.8-27b` (`requests=1`, `reported_tokens=3889`, `amazon_requests=0`).
- **Cache Replay (`allow_live=False`):** `cache_replay=True`, `requests=0`, identical `DesignPlan` returned.
- **Edit Verification:** `allocated_budget_inr` reduced **₹4,000 → ₹3,500** (`idea-9f52238480b283dc` updated to warm neutral style at ₹1,500 on `region-1f2fffddf4fc6be4`); locked item `idea-be849eddf9933e28` (*Compact Floor Decor* on `region-26a166695137b3f2`, ₹2,000) preserved unchanged. Saved to `test_results/phase_5/edit_design_result.json`.

### 4. Live Groq Tamil Conversational Edit Validation (Slot 3 / 3 Max)
- **Command:** `.\.venv\Scripts\python.exe scripts\validate_phase5.py --scenario tamil --consent --live` reusing `test_results/phase_5/edit_design_result.json`.
- **Provider / Model:** `groq` / `qwen/qwen3.8-27b` (`requests=1`, `reported_tokens=4017`, `amazon_requests=0`).
- **Cache Replay (`allow_live=False`):** `cache_replay=True`, `requests=0`, identical `DesignPlan` returned.
- **Tamil & Constraint Verification:** Natural Tamil message/title/rationale returned; `idea-9f52238480b283dc` updated to natural wood tone (`color="natural wood"`, `material="wood"`, `maximum_budget_inr=1500` on `region-1f2fffddf4fc6be4`); locked item `idea-be849eddf9933e28` preserved unchanged; `allocated_budget_inr=3500`. Saved to `test_results/phase_5/tamil_design_result.json`.

## Phase 6 Test Execution (Cloudflare Fallback & DIY Offline Integration)

### 1. Offline Regression Suite, Frontend Build & OpenAPI Routes
- **Pytest (`.\.venv\Scripts\python.exe -m pytest -q`):** **119 passed, 0 failed, 0 skipped** (2.99s — 92 existing tests + 10 `test_cloudflare_design.py` + 8 `test_design_cloudflare_fallback_api.py` + 8 `test_diy.py` + 1 `test_diy_api.py`).
- **Frontend Build (`cd frontend; npm run build`):** **Build succeeded** (37 modules, 0 vulnerabilities, 1.04s).
- **OpenAPI Routes Verified:** `/api/v1/design/reason`, `/api/v1/diy/generate`, `/api/v1/diy/complete`, `/api/v1/diy/history`.
- **DIY Persistence & Duplicate Prevention:** Verified via `test_diy.py` & `test_diy_api.py` using local SQLite (`ROOMIQ_DIY_STORE=sqlite`), confirming idempotent completion, cross-room persistence, cache invalidation on new completion, and suppression of duplicate outcome/material combinations.

### 2. Live DIY Validation Attempt (1 / 2 Max Groq Calls)
- **Command:** `POST /api/v1/diy/generate` (`living_room_spatial_result.json`, `budget_inr=500`, `available_materials=["scrap fabric", "cardboard", "jute twine", "old magazine"]`, `groq_consent=True`, `allow_live=True`).
- **Result:** **HTTP 502** (`{"detail":{"message":"DIY provider or validation failure; no retries.","requests":1,"tokens":1591}}`).
- **Root-cause note:** `DIYService.generate` received 200 OK from Groq (`1,591` tokens) but rejected the generated `DIYProposal` during Pydantic/domain validation (e.g., `validate()` in `backend/app/diy/service.py` enforces `"Only wall art is enabled for candidate regions in DIY MVP"` without stating that rule in `SYSTEM`, or strict enum/field mismatch). Stopped without retry; slot 2/2 remains unused.

## Phase 7 & Phase 8 Test Execution (Amazon India Sourcing & Photo Preview — Offline)

### 1. Offline Regression Suite, Frontend Build & OpenAPI Routes
- **Pytest (`.\.venv\Scripts\python.exe -m pytest -q`):** **130 passed, 0 failed, 0 skipped** (3.25s — 121 prior tests + 8 `test_shopping_preview.py` unit tests + 1 `test_shopping_api.py` integration test).
- **Frontend Build (`cd frontend; npm run build`):** **Build succeeded** (38 modules transformed, 0 vulnerabilities, 1.32s).
- **OpenAPI Endpoints Verified:** `/api/v1/shopping/search`, `/api/v1/shopping/details`, `/api/v1/shopping/craft`, `/api/v1/shopping/bundle`, `/api/v1/visualization/render`.
- **Mocked Feature Coverage:** Verified Amazon India product search, INR currency/budget filtering, greedy bundle selection, photo placement compositing, existing-location replacement preview, and DIY craft supply search via `test_shopping_preview.py` and `test_shopping_api.py`.
- **Live SerpApi Calls:** **0** (`roomiq_serpapi_free_verified=False`, `roomiq_serpapi_live_test_limit=0`, `roomiq_catalog_image_fetch=False`).

### 2. Live SerpApi & Photo Placement Validation (3 / 3 Max SerpApi Calls)
- **Live Requests Used:** **3 / 3** (`2` `/shopping/search` calls for `idea-9f52238480b283dc` and `idea-be849eddf9933e28` + `1` `/shopping/details` call for `B0GSQ8SRKS`).
- **Search Results:** 8 INR-priced Amazon India products returned for each item within per-item budget (₹2,000 each).
- **Details Lookup (`B0GSQ8SRKS`):** `dimensions_text=null`, `fit_status="unverified"`.
- **Auto-Bundle (`POST /api/v1/shopping/bundle`):** Greedy selection picked `B0GSQ8SRKS` (₹439) + `B09LYY8SZC` (₹745) = ₹1,184 (`0` SerpApi calls), but both thumbnails had lifestyle/complex backgrounds rejected by `cutout()` (`"Background separation uncertain; product needs a clean cutout."`).
- **Clean-Cutout Render (`POST /api/v1/visualization/render`):** Selected clean white-background cached products `B0C86RVHMT` (wall art, ₹999, placed at `[83, 147, 122, 186]` on wall above TV) and `B0CZ9FJMTK` (ceramic floor vase, ₹899, placed at `[548, 390, 571, 412]` on bottom-right floor), `total_inr=1898.0`, `skipped=[]`.
- **Cache Replay (`allow_live=False`):** Verified `requests=0` across both searches and details lookup.
- **Saved Outputs:** `test_results/phase_7_8/{before_living_room.png,after_living_room_preview.png,search_item_1.json,search_item_2.json,bundle.json,details.json,render_metadata.json}`.

### 3. Phase 8 Offline Quality Hardening (0 New SerpApi / AI Calls)
- **Pytest (`.\.venv\Scripts\python.exe -m pytest -q`):** **131 passed, 0 failed, 0 skipped** (3.08s — includes new `test_rejects_lifestyle_border_and_tiny_real_region` in `tests/unit/test_shopping_preview.py`).
- **Lifestyle / Full-Bleed Rejection (`preview.cutout`):** Enforced `>= 45%` near-white border ratio and `0.05..0.95` transparent fraction.
- **Tiny-Region Rejection (`preview.region_usable_for_preview`):** Rejects candidate regions on real room images (`>= 300px`) with width `< 32px`, height `< 32px`, or area `< 1,200px²`.
- **Suitability-Aware Bundle (`POST /api/v1/shopping/bundle` with `check_image_suitability=true`):** On cached `living_room` results (`0` SerpApi calls), `idea-be849eddf9933e28` (`23×32` px floor corner) was rejected as `"Candidate region too small for useful placement"` and `idea-9f52238480b283dc` was rejected as `"No eligible clean-cutout product with image"` (all 8 cached wall-art thumbnails were lifestyle/room-mockup images), preventing deceptive low-quality compositing (`test_results/phase_7_8/bundle_suitable.json`).

## Phase 8 refinement (portable handover)
- 111 unittest-based tests passed; includes 16 shopping/preview tests.
- Full pytest unavailable in authoring environment (pytest/respx absent);
  updated JSX parsed, but frontend production build pending.
- scripts/validate_phase8_offline.py succeeded on all 3 original photos.
- Usable regions: living 1/6, bed 5/5, study 6/6. All 3 empty-selection
  renders preserved original image exactly. Geometry-only checks, no new
  Amazon composite or verified physical fit.

## Phase 8R — Replacement-only offline verification
- 119 unittest tests passed (8 Phase 8R; remaining existing unittest cases).
- Full pytest/respx unavailable in this execution environment; previous full
  Windows 137-test count is historical, not a new result.
- Changed JSX parsed successfully; npm production build not run here.
- Exact canonical photo SHA-256 validated in all three saved room scans.
- Bedroom 3/44, living room 3/33, study 7/53 eligible replacement targets.
- Mock catalog integration: category-filtered cache search, single correct
  target, no-fetch selected product, original pixels preserved outside target,
  unknown/fixed target rejection, mismatch/no-product unchanged fallback.
- No real Amazon replacement render in this phase; visual verification pending.
- Zero external calls, zero new resources.

## Phase 8R.1
126 available unittest cases passed (7 new backend tests); 7 Node tests passed.
JSX parsed successfully. Full pytest/respx suite and production Vite build not
run here (dependencies unavailable). Actual saved room editor initialization
and photo hash validation passed for all three rooms. See
test_results/phase_8r1/editor_audit.json. Seven near-identical duplicate
detections grouped; remaining overlaps are selectable through disambiguation.
No browser interaction test, real removal, or live inference performed.

## Phase 8R.2 — local removal
134 available unittest cases passed (7 new removal tests). Seven Node tests
passed; JSX syntax passed. Three real scene mask audits passed; see
test_results/phase_8r2/mask_audit.json. Mock model compositing verified outside
mask preservation and cache replay. Full pytest, Vite production build and
true LaMa inference not performed (missing optional dependencies and weights).
No claim of photorealistic removal yet.

## Phase 8R.2B — PowerPaint
137 available unittest cases passed; 7 Node editor tests passed; RoomEditor JSX
parsed successfully. Three real mask audits (sofa, blanket, office chair) passed;
bedroom blanket edit covers 5.58% of the image. Mock inference verifies exact
outside-mask preservation, prompt and seed-sensitive caching and no fallback
when weights are unavailable. Three test modules requiring pytest/respx could
not be imported; full pytest and production Vite build not run in this environment.
IOPaint installation, model download, actual inference and browser interaction
have not been executed here. No demonstrated improvement in visual quality yet.

## Phase 8R3 — offline integration validation
- Backend: 170 passed, 3 warnings (Python 3.12.16, pytest 9.2.0).
  First run had two older mocked SAM 3 failures caused by the execution
  environment SOCKS proxy without socksio; re-running with proxy environment
  variables unset passed. No application change was needed for those tests.
- New tests: full-frame reference alignment, product-dependent keys, direct
  JPEG bytes with dimension mismatch, consent/config gates, shared quota,
  persistent caps, HTTP 503 no-retry behavior, cache replay, upload and
  selected catalog product multipart integration, and category filtering.
- Frontend: 42 modules transformed; production Vite build succeeded;
  node editor geometry tests 7 passed.
- Existing real bedroom sample: blanket mask prepares successfully
  (coverage 0.0558 with default expand=5). Other selected furniture can
  suffer significant overlap and must be checked individually.
- Prior original standalone reports and images supplied by user are copied to
  test_results/phase_8r3_flux_prior. They are historical evidence only.
- No new external AI, catalog or CDN calls; no AWS resources. No new
  integrated live inference or interactive browser acceptance test.


## Phase 9 offline verification

- Python 3.12, installed declared backend requirements: **192 passed in 6.44 seconds** (170 prior + 22 tests, including language parameterization, mocked transcription/synthesis, AWS history, saved room and endpoint guards). Existing test environment required clearing ambient SOCKS proxy variables for mocked HTTP only.
- Vite production build succeeded; editor geometry: 7/7; i18n locale coverage: 1/1 (9 dictionaries).
- Original saved cache entries and attempt markers byte-compared and unchanged.
- Real microphone, browser/device voices, multilingual response quality, provider authorization and live AWS resources not tested; no provider calls.

### Phase 9 Local Server & Endpoint Verification (2026-12-20)
- **Pytest (`.\.venv\Scripts\python.exe -m pytest -q`):** **192 passed, 0 failed, 0 skipped** (Python 3.11.9, 16.04s).
- **Frontend (`npm.cmd run test:editor`, `npm.cmd run test:voice`, `npm.cmd run build`):** **7/7** editor tests passed, **1/1** i18n locale test passed (9 languages), production build succeeded (70 modules, `383.84 kB` JS bundle).
- **Offline script (`scripts/validate_phase9.py`):** Passed (`200 OK`, `use_browser_fallback=True`, `requests=0`).
- **Running server (`127.0.0.1:8000` & `127.0.0.1:5173`):** Verified `GET /api/v1/voice/status` (`200`), `POST /api/v1/voice/synthesize` (`200` browser fallback for `en`, `hi`, `ta`, `te`, `kn`, `ml`, `bn`, `hinglish`, `tanglish`), consent gates (`403`) on Polly, Gemini TTS, Groq STT (`/voice/transcribe`), AWS archive (`/voice/archive`), and AWS history (`/voice/history`), and existing `bed_room` mask preview (`200`, `5.58%`) + FLUX status (`200`, `live_configured: True`).
- **DIY excluded** per validation scope; **0 new live Phase 9 provider calls**, **0 AWS resources provisioned**.

### Phase 9 Interactive Voice Chat Verification (2026-12-20)
- **Pytest (`.\.venv\Scripts\python.exe -m pytest -q`):** **208 passed, 0 failed, 0 skipped** (90.39s — includes `test_voice_dialogue_api.py` and `test_voice_grounding_api.py`).
- **Frontend (`npm.cmd run test:editor`, `npm.cmd run test:voice`, `npm.cmd run build`):** **7/7** editor tests, **1/1** i18n locale test (8/8 total), Vite build succeeded (74 modules: `dist/simple.html` + `dist/index.html`).
- **Offline Dialogue & Gate Checks (`http://127.0.0.1:8000/api/v1/voice/edit/chat`):**
  - Bedroom `"Replace the vase with a lamp."` → `stage="target"` (4 vase options); `"The one in the left corner."` → `anchor="obj-vase-4"`, `selected_ids={"obj-vase-4", "obj-houseplant-2"}`.
  - Sequential clarification (`"Floor lamp"` → `"Modern"` → `"Black wood"` → `"2000"`) → `stage="review"`; `"cheaper"` → `stage="budget"` → `"1500"` → `budget=1500`.
  - Confirmation gates: `event="render"` before product selection → `409`; `event="search"` (`allow_live=false`) → `409`.
  - Room mismatch (`bed_room` session on `living_room`) → `409`; fresh `living_room` chat resets cleanly; `"Remove the wall"` → `stage="clarification"` (protected).
  - Multilingual & ambiguous offline (`ta`, `hi`, `tanglish`, `hinglish`, `"Change something"` with `allow_live=false`) → `200`, `stage="clarification"`, `0` live calls.
- **Not yet run:** Live browser UI click-through (Chrome remote debugging unavailable) and live end-to-end provider calls (awaiting approval).

### Phase 9 Live Validation & `quality_gate` Fix (2026-12-20)
- **Live Bedroom Flow (`/api/v1/voice/edit/chat`):**
  - Confirmed live SerpApi search returned `8` eligible floor lamps under ₹2,000 (`cheapest` selected `B0H6K2ZVLZ`, ₹899.00).
  - Fixed `quality_gate` in `backend/app/api/voice_edit_routes.py` to handle Cloudflare FLUX.2 Klein's `< 16px` multiple-of-16 rounding (`1280×853` → `1280×848`).
  - Live FLUX.2 Klein render + Amazon image fetch ran (`74.3%` target change) and was rejected by `quality_gate` (`outside mean error 23.5`, `significant drift 37.7%` vs `4%` threshold).

### Phase 9 Conversational Designer Offline Validation (2026-12-20)
- **Pytest (`.\.venv\Scripts\python.exe -m pytest -q`):** **215 passed, 0 failed, 0 skipped** (168.77s — includes `test_design_agent_api.py` 7/7 mocked multi-turn, multi-object, preference, lock, search, and render tests).
- **Frontend (`npm.cmd run test:editor`, `npm.cmd run test:voice`, `npm.cmd run build`):** **8/8** tests passed (`7` editor + `1` i18n), Vite build succeeded (74 modules: `dist/simple.html` + `dist/index.html`).
- **Running Server Verification (`http://127.0.0.1:8000` & `http://127.0.0.1:5173/simple.html`):**
  - Confirmed `SimpleApp.jsx` calls `/api/v1/voice/designer/chat`.
  - Verified `/api/v1/voice/designer/chat` offline gates (`consent=false` and `allow_live=false`) return `requests=0` and confirm no keyword fallback is used.
- **Not yet run:** Live Groq Qwen conversational turns, live SerpApi searches, live FLUX render, and interactive Chrome browser click-through (awaiting approval).

### Phase 9 Conversational Designer Live Validation (2026-12-20)
- **Live Study Room Multi-Turn (`/api/v1/voice/designer/chat`):**
  - Turn 1 (`"Suggest some modern themes for my study room."`): `200 OK` (cached).
  - Turn 2 (`"Change the wooden table to something black."`): hit Groq HTTP 429 (reported cleanly, no retry).
  - Turn 3 (`"Suggest a comfortable chair that matches it."`): `200 OK` (`req=1`).
  - Turn 4 (`"Keep the bookshelf unchanged. My total budget is 10000 rupees."`): `200 OK` (`req=1`, `edits=2` [`desk` ₹6,000, `office chair` ₹4,000], `keep=['obj-bookshelf-1']`, `budget=10000`).
  - Turn 5 (`"Yes, looks good, confirm the plan."`): `200 OK` (`req=1`, `stage="review"`).
  - Search (`event="search"`): `200 OK` with `"Local SerpApi cap reached."` (`10/10` used; limits not reset).
- **Live Study Room Search & Refinement Re-run (After User-Approved Cap Update):**
  - Raised `catalog.py` `le=250` and `.env` limits (`ROOMIQ_SERPAPI_LIVE_TEST_LIMIT=250`, `ROOMIQ_VOICE_INTENT_LIVE_ATTEMPT_LIMIT=50`, `ROOMIQ_FLUX_LIVE_ATTEMPT_LIMIT=50`, `ROOMIQ_STT_LIVE_ATTEMPT_LIMIT=50`); `23/23` shopping & design-agent tests passed.
  - Complete Study room flow (`themes` → `"Change the wooden table to something black."` → `"The large desk on the right."` → `"Suggest a comfortable chair that matches it."` → `"Keep the bookshelf unchanged. My total budget is 10000 rupees."` → `"Yes, looks good, confirm the plan."` → `event="search"`): returned **15 eligible Amazon listings** (`8` for `obj-desk-1`, `7` for `obj-office chair-1`), followed by `"Show me cheaper alternatives."` (`stage="discuss"`, cleared product selection for budget refinement).
- **Live Tanglish Turn:** `200 OK` (`req=1`), responded in Tanglish disambiguating `obj-desk-1` vs `obj-desk-2`.
- **Groq TPM Guard:** Conservative local rolling-minute TPM limit (`8,000`) required ~60s spacing between longer turns.

## Phase 9 grounding regression
200 backend tests passed (one existing dependency warning); frontend editor tests 7 passed and locale tests 1 passed. Exact user command resolved to left vase + plant with zero calls. Tamil intent extraction and cache replay tested with mock HTTP. No live call or new AWS resource.

Mocked full replacement route tested the grouped masks, exact replacement search category, explicit product reference and unchanged outside pixels. Both classic and Studio production pages built successfully.

## Phase 9 interactive chat final offline verification
- Backend: 208 passed, 1 existing dependency warning, 61.99 seconds.
- Frontend: production build succeeded, editor 7/7 and locale 1/1 tests passed.
- No live provider calls or AWS operations. Browser runtime and microphone unverified because Chromium executable unavailable.

## Final Phase 9 conversational designer: validation
- 215 backend tests passed, one existing Starlette TestClient deprecation warning, 80.42 seconds on Python 3.12.16.
- Seven new agent integration tests include mock actual Groq HTTP/cache; unrestricted text reaches model, real study desk ID grounding, multiple candidates, invalid ID refusal, linked vase/plant, natural-language search/render approvals, two actual catalog references in mocked render, no unapproved render, stale/room-specific session checks, keep-object and memory persistence.
- Vite build succeeded (74 modules, both entrypoints); 7 editor and 1 locale frontend tests passed.
- No actual provider calls or AWS operations. Browser runtime/microphone and real inference quality pending. Current Chromium executable unavailable.


## Public studio readiness verification
- Frontend production build succeeded. Editor tests passed 7/7 and locale
  coverage passed 1/1.
- Headless Chromium verified the landing, login, email OTP and room entry
  screens using a mocked API. The design workspace loaded the existing bedroom
  example and displayed a mocked chat reply. The mobile viewport and scroll width were both
  390 pixels; desktop studio was reviewed at 1440 pixels.
- The first broad backend run passed 206 tests and exposed 17 historical quota
  assertions. These were updated to explicitly select offline legacy caps or to
  verify the requested unlimited mode. All 17 passed on subsequent runs.
- Account, OTP, quota and DIY regression run passed 21/21, including a mocked
  Cognito challenge, single-use local OTP and unlimited Groq accounting.
- A legacy SAM3 test reached Roboflow with a fake credential and received HTTP
  401 before being updated to mock the transport. No successful live inference,
  email delivery or deployment was performed.
- The supplied Python environment referenced another machine's executable.
  Tests ran in a newly created .venv-local with Python 3.11.7 and the project's
  declared development dependencies. The test runner emitted a Starlette
  TestClient dependency deprecation warning.

## Production hardening audit
See test_results/production/README.md for the final QA summary and the actual
live and browser verification logs. The baseline suite passed 224/224; the
updated broad suite passed 229/230 and the isolated compatibility failure
passed after correction. The final production/account regression run passed
14/14 including the added concurrent challenge case. The focused production,
voice and discovery suite passed 33/33. Frontend build and 8/8 tests passed.
The browser exercised 13 user workflows with the real backend and mocked email
and AI boundaries. Live sample verification independently exercised all configured
AI features and real catalog search, with final voice transcription matching the
synthetic test phrase. Real AWS/SMTP authentication and the container build
remain environment-dependent.


Local OTP follow-up: eight account and production isolation tests passed, including local inbox verification, remote request refusal, and production-disabled preview. Frontend rebuilt successfully.

## Email authentication follow-up

20 targeted backend cases passed, followed by two successful sender and Cognito regression reruns. All eight frontend tests passed and the production build completed. An isolated live SMTP test received Gmail acceptance for three messages (registration, resend and password recovery). All live authentication checks passed, including inactive-account rejection, cooldown, incorrect and superseded codes, single-use verification, password login, password reset and prior session revocation. Expired codes were covered in targeted regression tests. Mailbox receipt awaits user confirmation. A temporary-directory cleanup exception after the last successful check was resolved. The original two accounts and 11 saved designs were preserved. AWS SES and Cognito were tested with controlled test responses only. No AWS resources were provisioned.

## Conversational approval regression

All 13 design-agent integration cases passed across the initial run and corrected sample-fixture rerun. Five multilingual confirmations of a cream medium-size rug preserved the INR 1200 budget and reached catalog search in development mode without another AI request. The unchanged model-plan echo, changed-budget clarification, product selection, render and safety regressions also passed. Tests used the included room fixtures and simulated provider responses.
