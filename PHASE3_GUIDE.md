# RoomIQ Phase 3 — Local spatial fusion

Apply the ZIP from C:\namithaa\Anti_Amazon, preserving directories. All files are additions except frontend/src/components/DepthTester.jsx, which is based on the supplied Phase 2 version. No changes to existing scene.py, config.py, depth.py, SAM 3, Gemini, .env or caches. If DepthTester was changed locally, integrate only the SpatialTester import and component after the Phase 2 section rather than replacing other changes.

Append two lines to the existing backend/app/api/routes.py, after Phase 2:
```python
from app.api.spatial_routes import router as spatial_router
router.include_router(spatial_router)
```
Endpoint: POST /api/v1/perception/spatial; multipart depth_file (complete Phase 2 JSON), file (optional exact original photo).

## Dependencies and tests
NumPy and Pillow already installed in Phase 2. This implementation intentionally uses NumPy/Pillow instead of adding OpenCV: they provide the required polygon rasterization and morphology without another native dependency. Largest rectangle selection uses a bounded histogram/monotonic-stack algorithm. No new models. No new API calls.
```powershell
.\.venv\Scripts\python.exe -m pytest -q
cd frontend
npm run build
cd ..
```

## Run locally
The original room_test_images folder is NOT required. Reuse the complete existing Phase 2 depth result JSONs, which embed the exact 16-bit numeric depth maps. Do not use the uploaded WebP preview or heatmap for measurements. Start with:
```powershell
.\.venv\Scripts\python.exe scripts\validate_phase3.py --room living_room
```
Inspect test_results/phase_3/living_room_overlay.png and living_room_classification.png, and living_room_spatial_result.json. Default overlay is depth grayscale. Optionally supply the actual original JPEG path on disk (not a chat-exported WebP); SHA-256 and dimensions must match the Phase 2 scene:
```powershell
.\.venv\Scripts\python.exe scripts\validate_phase3.py --room living_room --photo "C:\actual\path\living_room.jpeg"
```
If you do not know the path, use the default grayscale overlay. If your Phase 2 JSON filenames differ, provide --depth-result "actual_path.json" with --room. After inspecting living room, run:
```powershell
.\.venv\Scripts\python.exe scripts\validate_phase3.py --room bed_room
.\.venv\Scripts\python.exe scripts\validate_phase3.py --room study_room
```
No new inference requests, no cache deletion or quota changes. Frontend SpatialTester also accepts a saved Phase 2 JSON without clicking Phase 1 or 2 live buttons. Test both saved artifact mode and current Phase 2 result mode (use cached result only).

## Meaning of colors
- Red: blocked/non-target, including every detected object (even unknown occupancy/rugs), windows/doors, ceiling, and low-confidence surfaces.
- Gray: unknown, not empty.
- Amber: visible surface excluded by clearance, depth jump or competing support constraints.
- Teal: eligible surface pixels not selected by rectangle proposals.
- Green: selected candidate rectangles; numbers correspond to region_details in descending heuristic-score order.
- Selected candidate pixels are a subset of eligible pixels, not an extra class.

## Algorithm and constraints
1. Validate RoomScene and PNG16 depth metadata, exact raster shape, matching stored depth statistics. This catches common mixed-artifact cases; it does not authenticate an untrusted JSON. Only use trusted Phase 2 output.
2. Rasterize all polygons, union all obstacle pixels; if an object has no usable polygon, block its bounding box. Do not make bounding-box guesses of usable support.
3. Only sufficiently confident, unambiguous wall and floor pixels are support; subtract objects, non-target surfaces, unknown pixels, mask boundaries, and locally abrupt depth transitions.
4. Search fully contained axis-aligned rectangles without filling holes or bridging disconnected polygons. Reject small rectangles, keep a pixel buffer, and rank by a heuristic combining area, detector confidence and depth variation. Return at most 12 total, 3 per support surface.
5. Populate existing RoomScene.candidate_regions and return region_details (surface type, bounding box, pixel sizes, depth stats, ranking score); preserve existing objects, surfaces, IDs, depth stats and unsegmented policy. Existing placements are rejected to avoid invalidating anchors.
6. Physical dimensions, hidden/occluded space, navigability, installation safety, and actual 3D collision or item fit remain unverified. No new placement objects or physical dimensions are generated. Clearance is pixels, confidence is source surface detector confidence, ranking score is not probability. Conservative detection can produce few or zero candidates; never force a candidate.

## Validation report
Assistant tested the actual supplied living-room Phase 2 JSON: 6 candidates (5 wall, 1 floor), 248832 pixels, 186987 blocked/non-target, 17700 unknown, 17407 excluded visible surface, 26738 eligible, 14191 selected. All 40 entities preserved. No original photo hash was verified; grayscale overlay used. 11 new automated tests and 15 previous Phase 1B/2 tests passed in reconstructed environment. Full Windows regression and frontend build, and bedroom/study data inspection still required. Do not report synthetic tests as accuracy benchmarks.

Antigravity must report candidate count/type, nonoverlap checks, exact coverage partition, preservation of entities, offline latency, visually plausible masks, errors, and zero cloud calls. Update PROGRESS.md, TEST_REPORT.md, API_USAGE.md; stop before Phase 4.
