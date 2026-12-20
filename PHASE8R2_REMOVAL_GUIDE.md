HISTORICAL ONLY — superseded by PHASE8R2B_POWERPAINT_GUIDE.md. Do not install or use the old engine.

# Phase 8R.2 — local AI object removal

Based on the supplied RoomIQ_Handover_Latest.zip, preserving its updated
editor and detection grouping. This phase adds local LaMa inpainting, not
Amazon product insertion.

## Setup on Windows
1. Back up original project. Merge this source without overwriting the newest
   private .env, .roomiq_cache, quota ledgers, model weights or test outputs.
   The supplied handover does not include .roomiq_cache or real keys.
2. Reuse your Python 3.12 .venv and frontend node_modules if already installed.
   For a new checkout follow README.md's install steps.
3. Double-click SETUP_LAMA.cmd. It installs CPU ONNX Runtime and downloads
   roughly 208 MB of public model weights from Hugging Face. SHA-256 is checked
   before installation and again before the first model load.
4. Start START_ROOMIQ.cmd, open http://127.0.0.1:5173.
5. Choose a saved room, select one object, click Preview removal mask. White
   indicates the exact permitted edit pixels; overlapping unselected detections
   and protected fixtures remain outside the mask. Click Remove selected locally.
6. Wait for inference, compare original and reconstructed room, and save PNG.
   Close preview to undo (the original photo is never edited).
7. For multiple objects select all desired objects and run from the original
   canonical photo. Result is a preview, not a re-segmented editable scene.
   Actual hidden room areas cannot be known from one photo.

## Model and implementation
- LaMa (Suvorov et al., WACV 2022), https://github.com/advimman/lama
  (Apache 2.0).
- Published ONNX export (Apache 2.0 model card):
  https://huggingface.co/sapienkit/LaMa-ONNX
  based on https://huggingface.co/Carve/LaMa-ONNX.
- Fixed 512x512 RGB float32 image /255, float32 binary mask (1 erase),
  output RGB float32 [0,255]. Model digest pinned as published by exporter.
- CPU ONNX Runtime, lazy singleton session, serialized inference; no automatic
  download or cloud fallback. Memory and runtime depend on hardware.
- `backend/app/editor/lama.py`: validated local model loader and tensor contract.
- `backend/app/editor/removal.py`: canonical scene-derived mask, selected ID and
  confirmation validation, multi-mask union, edge expansion, protected overlap
  subtraction, context crop and square pad, masked composite and disk cache.
- `backend/app/api/editor_routes.py`: mask-only and removal endpoints.
- `RoomEditor.jsx`: model status, mask preview, local removal, compare, save/undo.
- Exact preservation outside final edit mask relative to the canonical JPEG.
  Generated areas are estimates; a 512-pixel model may blur large regions or
  produce incorrect perspective. Unselected objects can be left floating if
  their supporting furniture is removed; select them too when appropriate.
- Optional overlap override lets the selected mask edit a much larger
  overlapping non-fixed object mask (e.g. pillow on bed), only if explicitly
  chosen; no fixed objects are overridden.
- Masks occupying >70% of the image are rejected. Results computed from exact
  photo hash, final mask and model digest; no quota mutation, no fresh API calls.

## Validation
Run from project root:
```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\validate_phase8r2.py
# After installing model, one actual local inference first:
.\.venv\Scripts\python.exe scripts\validate_phase8r2.py --infer --room living_room
cd frontend
npm.cmd run test:editor
npm.cmd run build
```
Mask-only audit is completely offline. The inference command writes before,
mask, after, and measured latency into test_results/phase_8r2.
Inspect output visually before running additional rooms.
- 134 available unittest tests passed (7 new removal tests including API).
- 7 frontend geometry tests passed; changed JSX parsed successfully.
- All three provided scenes passed mask-only audit. Rug, curtain, bookshelf
  masks are real existing detections, not hardcoded IDs. Bookshelf mask
  preserves overlapping unselected book/binder detections.
- Mock inference verifies tensor shape, cache replay and exact preservation
  outside mask. **No actual LaMa inference, visual quality judgment, production
  frontend build, or full pytest suite was performed in this workspace**:
  model weights/runtime and pytest/respx/node_modules unavailable here.
- No AI API calls, CDN calls, AWS calls, or model-weight download occurred during
  implementation. Model download happens locally only on operator setup.
