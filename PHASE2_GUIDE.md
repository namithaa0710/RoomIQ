# RoomIQ — Phase 2 relative depth

## Apply from C:\namithaa\Anti_Amazon
Back up changed files. Copy the ZIP paths into the repository root, preserving directories. It does not contain API keys, .env, cache files, or room photos. The config, scene and segmentation tester replacements are based on your latest uploaded versions. Keep all other Phase 1/1B modules and caches unchanged.

**One manual route integration:** append these lines at the END of your existing `backend/app/api/routes.py` (do not replace that file, because its latest version was not supplied):
```python
from app.api.depth_routes import router as depth_router
router.include_router(depth_router)
```
The existing router is prefixed with /api/v1; the resulting URL is POST /api/v1/perception/depth. It accepts multipart file (original photo), scene_file (saved Phase 1B JSON or bare RoomScene), allow_live (false by default). Scene is a file so a large polygon JSON is not constrained by the default text form-field size.

Install only the missing dependency in the current venv; NumPy is already listed in requirements.txt. No OpenCV, local Torch or GPU is needed here:
```powershell
.\.venv\Scripts\python.exe -m pip install "numpy>=2.0.0,<3.0.0"
.\.venv\Scripts\python.exe -m pytest -q
```
Run the existing frontend build from frontend. The depth tester is already imported into the updated SegmentationTester.jsx. It can use the saved JSON without clicking Run Segmentation.

## Live validation — do not run before offline tests pass
Verify the Roboflow dashboard is on the free plan, actual remaining credits, and the pricing of Depth Anything V3 Small. Set these in the existing local .env only after verification (do not replace other settings):
```dotenv
ROOMIQ_DEPTH_FREE_TIER_VERIFIED=true
ROOMIQ_DEPTH_LIVE_ATTEMPT_LIMIT=3
```
Default endpoint: https://serverless.roboflow.com/infer/depth-estimation/depth-anything-v3/small
Direct inference is documented by Roboflow; the exact REST call still needs one authorized live verification on your account. Existing ROBOFLOW_API_KEY is reused. The previously configured Workflow URL is preserved but deliberately unused; if the direct request fails, report status and stop for approval rather than making another call or switching providers. No automatic retries, not even on 503 or timeouts.

Use the same original room photo and matching Phase 1B JSON. If names differ, fix the paths in the runner only. Hash or dimension mismatch stops before spending credits. Stop the API backend before running the CLI; the existing file-based quota ledger is meant for a single process.
```powershell
.\.venv\Scripts\python.exe scripts\validate_phase2_live.py --room living_room --live
```
This runs at most one provider request and then verifies cache replay without a second request. Inspect test_results/phase_2/living_room_heatmap.png, the saved 16-bit grayscale depth raster and JSON. Verify near objects have higher values than visually farther background, mask depth values make sense, and 7 surfaces/33 objects and IDs remain intact. Relative depth is not a physical distance. A successful simulated test does not demonstrate live model accuracy.

Only after the living room passes, do the same for bedroom, then study. Stop at the first failure:
```powershell
.\.venv\Scripts\python.exe scripts\validate_phase2_live.py --room bed_room --live
.\.venv\Scripts\python.exe scripts\validate_phase2_live.py --room study_room --live
```
Cache-only replay: omit --live. Each live attempt reserves 0.0003125 estimated Roboflow credits even if the result times out/fails, because provider charging is unknown. Three attempts reserve at most 0.0009375 estimated credits; reconcile with dashboard. Persistent cap markers in .roomiq_cache/phase2_live_attempts are not to be deleted. No new Gemini, SAM 3, AWS, or paid requests. Do not clear caches. The cap is intended for this phase's validation, not unlimited production operation; the next phase should use the cached artifact.

## Contract for Phase 3
- RoomScene.depth stores numeric raster identity, dimensions, model, timestamp, inverse ordinal convention. The depth result JSON also carries a base64 16-bit grayscale PNG (normalized_depth_png16). A separate heatmap_png is only for display.
- Numeric values 0 farther, 1 nearer; do not invert, renormalize, compare across photos, or derive metres.
- Native map geometry must match the canonical image aspect ratio within rounding tolerance. No unverified crop/pad is accepted.
- Each entity gets depth_relative (median), depth_stats (median/min/max/P10/P90/count) over the union of its visible polygon components on the native raster; missing/tiny masks remain null. No bounding-box fallback. Polygon boundaries and depth alignment are approximate.
- Original IDs, existing geometry, confidence and unknown-not-empty policy are preserved. No placement, candidate-region, or scale calibration is claimed.
- Cache is keyed by canonical image SHA, preprocessing version, model, endpoint and format. Cached data is stored as losslessly encoded 16-bit quantized relative depths. All statistics use that same persisted representation.
- Existing quota ledger is single-process and estimates credits; it is not a provider-side hard spending limit. The persistent three-attempt slots protect this Phase 2 validation.

## Results in assistant's offline check
6 new unit tests, 1 new route integration test, 8 existing Phase 1B tests passed against reconstructed backend (15 total). The supplied living-room JSON parsed in the actual schema and all 40 entities received synthetic depth statistics, preserving IDs. Synthetic values were not saved as real model outputs. No live calls. Full Windows repo tests and frontend build still required. The previous route module needs the two-line integration above.
