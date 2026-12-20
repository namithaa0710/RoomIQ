# RoomIQ Phase 1 corrective patch

Scope: three replacement backend files and one new regression test file. No API keys, no paid calls, no deployment. This is a patch for the submitted source, not an entire application.

## Apply in the user's existing project
Extract into a temporary folder, back up/commit current project, then copy the files preserving paths:
- backend/app/perception/sam3.py
- backend/app/perception/image_utils.py
- backend/app/schemas/scene.py
- tests/unit/test_phase1_corrected.py (new test)

Do not overwrite your .env. Existing legacy parsed caches remain on disk; the new namespace intentionally ignores those incomplete results.

## Required application integration (Antigravity)
1. Update SegmentationTester.jsx, overlay generation and validate_phase1_live.py to render/rasterize ALL polygons_px / polygons_norm per object or surface, with one ID and combined box. Legacy polygon_px / polygon_norm contain ONLY the largest component for compatibility; never use them alone for occupancy. The polygon format represents provided components; exact hole topology is not inferred. Verify masks against fresh raw responses. Use the canonical JPEG for both models and rendering, or transform coordinates to the EXIF-oriented original with the stored scale factors. For an un-oriented raw image, also apply EXIF orientation. Do not fake metric dimensions.
2. Update old test_sam3.py multi-ring assertion to one object with two components and a combined box; verify two predictions still yield two objects. Update any old assumptions about decoration obstacle flags, unknown depth, movable status or mask_ref (now None because inline components are authoritative). Make the ledger tests independent of real .env. Existing live-test script may assume obsolete cache namespace. Run the entire repository suite, then frontend build and a cached UI test.
3. Prefer canonical polygons; explicitly handle null depth and unknown movable. Windows/doors remain surfaces and will need exclusion logic in Phase 3. No free-space guarantee is implied by a surface mask.
4. Cache retains a geometry-only provider response with full concept list, endpoint, format and canonical image fingerprint in its key. Local thresholds and parser revisions reparse raw geometry without a request. Legacy cache is not reused. If the provider changes the model behind the same endpoint, explicitly version the raw cache namespace. Raw response cache omits unrelated metadata and does not store the image itself. Re-parsing generates a new scene provenance timestamp, not the original inference timestamp; persist actual inference time separately for audit. Store the canonical JPEG privately for Phase 2, not re-encode it. Implement access-scoped storage and atomic quota reservation/deduplication before concurrent or multi-user deployment.
5. Existing ledger API only supports usage estimates. This patch conservatively counts one estimated 0.0005 credit per attempted outbound request even if it fails. Actual billing must be reconciled against Roboflow dashboard and current plan. No automatic retries. This does not guarantee external provider plan status. The existing project ledger implementation was not available for review.
6. After full mocked tests/build, run the approved maximum three additional live SAM 3 requests, no other providers, original three images and unchanged concepts. Save raw geometry, original/after overlays, latency and usage. Check sofa and bed coverage; no guarantee the model detected their complete shapes. Stop for approval.

## Test evidence
Nine new offline tests passed in the authoring environment using real Pydantic, Pillow and HTTPX MockTransport. Only unavailable app.config and app.core imports were shimmed and the client was exercised using injected cache/ledger doubles. The full Windows project, real cache/ledger, frontend, old suite, and live Roboflow were not available and were not tested. Run all tests locally after integration:
  .\.venv\Scripts\python.exe -m pytest
  cd frontend
  npm run build

No new dependency is required by this patch.
