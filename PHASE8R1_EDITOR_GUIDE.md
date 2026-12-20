# Phase 8R.1 — Interactive room editor (selection only)

## Run
Follow README.md to install Python 3.12 and Node dependencies. Then launch
START_ROOMIQ.cmd (Windows) or start backend and Vite separately. Open
http://127.0.0.1:5173. No API keys required to use the three saved room buttons.

1. Click Living room, Bedroom or Study room.
2. Hover on an object; click to select it. Where masks overlap, choose the
   object from the list that appears. Object names and IDs identify detections.
3. Use the sidebar to select by keyboard or search, select all removable
   candidates, or clear. Unknown/possibly attached objects need confirmation.
   Architectural surfaces are not selectable, protected objects cannot be
   selected. The policy is visual and heuristic, not proof of physical mobility.
4. Save selection JSON to pass to the later removal phase. It includes
   canonical image hash, original object IDs, group member IDs, original
   representative mask, and confirmation status. It does not modify a photo.
5. For your own photo load the matching original photo and existing scene JSON.
   To detect a new photo, expand Analyze a new photo, confirm live permission
   and Gemini consent if enabled. Existing provider quotas and guards apply.

## Architecture and changes
- `backend/app/perception/object_policy.py`: category aliases, protected,
  likely removable and uncertain classifications. Existing explicit fixed
  status is respected.
- `backend/app/perception/editor.py`: native raster mask comparisons, strict
  category-aware near-identity grouping in both same batch and across batches.
  Require IoU >= 0.85 and coverage of larger mask >= 0.90. All group members
  must match (no chain merge). Distinct or ambiguous nested objects remain
  separate. A generic cabinet vs nightstand or vase vs plant is not silently
  conflated. Existing saved scene is not rewritten.
- `pipeline.py`: improved dedup on new dynamic results, provenance IDs recorded.
  Original raw provider detections remain in existing caches. Prompt batches
  intentionally unchanged to retain existing cache keys. Category aliasing is
  local; no new discovery calls.
- `sam3.py`: more complete mobility classification. Uncertain stays uncertain.
- `editor_routes.py`: examples/prepare endpoints, canonical photo hash check;
  local computation only. Surfaces are excluded from selectable objects.
- RoomEditor.jsx, RoomEditor.css, editorGeometry.js: responsive interactive
  editor, keyboard-accessible list, multi-selection, export. Previous modules
  remain available under advanced sections.

## Artifact and cache handling
The previous ZIP is the baseline. Do not overwrite newer .env, .roomiq_cache
(including quota ledgers, all SQLite attempt DBs, locks, cached images), source
changes, or test_results from your laptop. Merge code from the archive into the
working tree if you have newer local changes. No credentials, virtualenvs,
node_modules or model binaries bundled.

## Offline verification
- 126 available unittest tests passed (7 new backend tests, including integration).
- 7 JS geometry/selection tests passed. JSX syntax checked; no full frontend
  build or visual browser test here (node_modules not present). pytest/respx
  unavailable in this environment; full Windows pytest remains to be run.
- Three real bundled room photo/scene pairs validated by exact canonical SHA.
- Living: 33 detections, 30 groups (18 removable, 0 uncertain, 12 protected).
- Bedroom: 44 detections, 40 groups (23 removable, 14 uncertain, 3 protected).
- Study: 53 detections, 53 groups (38 removable, 5 uncertain, 10 protected).
- No cloud calls, image downloads or AWS provisioning.

These counts are algorithm outputs, not ground-truth accuracy. The editor
does not yet erase objects, reconstruct a background, or render Amazon
replacements. The prior experimental preview remains in the legacy tools.
Next phase: validate actual AI inpainting, with explicit approval.
