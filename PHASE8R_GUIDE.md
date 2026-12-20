# Phase 8R — Existing-object Amazon replacement

## New scope
Replace a detected object at its original location, not add new decoration. The
default replacement panel is under segmentation. The old depth/spatial/design,
DIY, shopping and decoration tools remain available under expandable advanced
sections. No new ML model, cloud infrastructure or dependency was introduced.

## Flow
1. Use existing SAM 3 / optional Gemini concept discovery to analyze a new room
   photo, or load a saved Phase 1, 1B, 2 or 3 scene JSON and its exact original photo.
2. List detected targets. Only supported categories with a sufficiently large
   valid polygon, confidence >= 0.5, no fixed status, and <=15% overlap with
   protected detections are offered. Confirm the item can be replaced.
3. Set maximum budget in INR and optional style. The query is derived from the
   selected object category, e.g. "modern sofa". No hardcoded room IDs, ASINs,
   prices or LLM call. One target per preview deliberately limits credit use.
4. Existing SerpApi catalog searches Amazon India (cache first, one outbound
   search only if permitted and local caps allow). Filter mismatched categories,
   related accessories and above-budget listings. The title filter is heuristic.
5. Select an actual listing or auto-test up to three results; use cached images,
   optionally explicitly authorize Amazon CDN fetches. Rendering makes no search.
6. Retain the exact canonical photo outside the target's visible mask. Protect
   other detected objects, windows, doors and ceiling. Fit the product cutout
   without stretching; reject major silhouette mismatches and excessive upscaling.
   Narrow residual holes (<=20% of visible mask and <=4096 pixels, within eight
   propagation steps of known visible background) may be estimated using local
   neighbour interpolation. No generated product pixels or full-room repaint.
   Reject unrecoverable holes. Return original unchanged if no candidate passes.
7. Display before/after, real listing URL, estimated background pixels, price
   snapshot and physical-fit-unverified metadata.

This is a conservative 2D MVP, not complete 3D furniture replacement. A different
camera angle, rug pattern, occlusion, texture, lighting or chair/bed/sofa shape
can prevent a realistic preview. It does not promise every detected item can be
rendered. No deep inpainting model or perspective warp was added. Future work
may evaluate stronger reference-conditioned replacement or calibrated 3D assets,
only with operator approval and measured visual/identity quality.

## Files
- backend/app/shopping/replacement.py — target classification, query, image fit,
  protected masks, bounded background estimation.
- backend/app/api/replacement_routes.py — targets/search/render.
- backend/app/api/routes.py — router included.
- frontend/src/components/ReplacementTester.jsx — new default replacement UI.
- frontend/src/components/SegmentationTester.jsx and frontend/src/App.jsx — wiring.
- tests/unit/test_replacement.py, tests/integration/test_replacement_api.py.
- scripts/validate_phase8r_offline.py — real saved mask/target audit.

## Install safely on existing Windows checkout
Extract the archive into a separate temporary folder. Copy/merge source,
frontend and tests and documentation. **Preserve your newest local .env,
.roomiq_cache (including all SQLite attempt DBs, locks, quota ledger and cached
images), test_results and local validation scripts.** Do not overwrite newer
artifacts with the extracted historical snapshot. The archive includes the
previous available cache snapshot, not the latest bedroom validation cache
from your laptop. No credentials, virtual environment, model weight files or
node_modules are shipped. Use the existing working .venv and node_modules or
reinstall dependencies for a fresh checkout.

From existing project root:
```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\validate_phase8r_offline.py
cd frontend
npm.cmd run build
```

Start backend and frontend using README.md. Upload a new photo and segment,
then use "Replace an existing item". To save vision usage, directly load a saved
scene JSON and the matching original photo. Target listing is local.

## Credit guardrails
Existing SerpApi attempt database and its cap are unchanged. Prior runs may have
exhausted the cap and old search snapshots expire after an hour. A fresh category
search may therefore be blocked. Do not delete/reset attempt markers or switch
to a parallel DB to evade the cap. Before any additional live validation, reconcile
all recorded SerpApi attempts (including the earlier bedroom audit) and verify
provider headroom; request explicit approval for a small extension to the shared
append-only attempt accounting. Keep the strict free-tier settings enabled.
No live calls, paid fallbacks or AWS deployment are authorized by this package.

## Validation
Local available unittest suite: 119 passed, including 7 new unit tests and 1 new
integration test. The full pytest suite could not run here because pytest/respx
are unavailable. JSX parser accepted all three modified frontend components;
production npm build requires local installed dependencies.
The real saved photographs passed exact canonical hash checks. Target audit:
bedroom 3/44, living room 3/33, study 7/53 eligible (not guarantees of render).
No actual Amazon replacement was generated in this environment. The synthetic
test verifies only masked composition and cache/API wiring.
